"""Local RVC inference service (run with the RVC venv python).

Endpoints:
    GET  /health   -> {"ok": true, "device": "...", "models": [...]}
    POST /convert  -> JSON {audio_wav_b64, model_path, index_path?, speaker_id,
                            pitch, f0_method, index_rate, resample_sr,
                            rms_mix_rate, protect, ...} -> audio/wav bytes

Only stdlib + numpy are imported at module level so this file can run inside the
RVC venv; RVC's Config/VC are imported lazily by RVCEngine.load().
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import tempfile
import threading
import uuid
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def encode_wav_int16(samples, sr: int) -> bytes:
    """Encode a mono float32 (or int16-range) array as a 16-bit PCM WAV."""
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if arr.size and float(np.max(np.abs(arr))) > 1.5:
        arr = arr / 32768.0
    pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def _is_int(value) -> bool:
    return isinstance(value, (int, np.integer)) and not isinstance(value, bool)


def _is_array(value) -> bool:
    return isinstance(value, np.ndarray)


def extract_vc_audio(result) -> tuple[np.ndarray, int]:
    """Pull (audio, sr) out of the many shapes vc_single results come in."""
    if isinstance(result, (tuple, list)):
        for item in result:
            if isinstance(item, (tuple, list)) and len(item) == 2:
                a, b = item
                if _is_int(a) and _is_array(b):
                    return b, int(a)
                if _is_array(a) and _is_int(b):
                    return a, int(b)
        if len(result) == 2:
            a, b = result
            if _is_int(a) and _is_array(b):
                return b, int(a)
            if _is_array(a) and _is_int(b):
                return a, int(b)
        if len(result) == 3:
            _info, b, c = result
            if _is_array(b) and _is_int(c):
                return b, int(c)
    raise RuntimeError("无法解析 RVC 推理结果")


def validate_convert_payload(payload) -> None:
    if not isinstance(payload, dict):
        raise ValueError("请求体必须是 JSON 对象")
    audio = payload.get("audio_wav_b64")
    if not isinstance(audio, str) or not audio:
        raise ValueError("缺少 audio_wav_b64")
    model_path = payload.get("model_path")
    if not isinstance(model_path, str) or not model_path:
        raise ValueError("缺少 model_path")


def resolve_allowed_path(value: str, allowed_roots, suffix: str = "") -> Path | None:
    """Resolve value and ensure it sits inside one of allowed_roots; None when not allowed."""
    try:
        path = Path(str(value)).expanduser().resolve()
    except (OSError, ValueError):
        return None
    if suffix and path.suffix.lower() != suffix:
        return None
    for root in allowed_roots or ():
        try:
            root_path = Path(root).expanduser().resolve()
        except (OSError, ValueError):
            continue
        if path == root_path or path.is_relative_to(root_path):
            return path
    return None


class RVCEngine:
    """Single-process RVC engine that swaps the loaded model on demand."""

    def __init__(
        self,
        rvc_dir: str,
        device: str = "cuda:0",
        tmp_dir: str | None = None,
        allowed_roots=None,
    ) -> None:
        self.rvc_dir = str(Path(rvc_dir).resolve())
        self.device = str(device or "cuda:0")
        self.tmp_dir = Path(tmp_dir) if tmp_dir else Path(tempfile.gettempdir()) / "leaf_rvc_tmp"
        if allowed_roots is None:
            allowed_roots = [
                _PROJECT_ROOT / "characters",
                Path(self.rvc_dir) / "assets",
                Path(self.rvc_dir) / "logs",
            ]
        self.allowed_roots = [Path(p).expanduser().resolve() for p in allowed_roots]
        self._config = None
        self._vc = None
        self._current_model = ""
        self._recent: list[str] = []

    def load(self) -> None:
        rvc_dir = Path(self.rvc_dir)
        if not (rvc_dir / "infer" / "vc" / "modules.py").is_file():
            raise RuntimeError(f"RVC 仓库缺失：{rvc_dir}（先运行 scripts/setup_rvc.py）")
        os.chdir(rvc_dir)
        if self.rvc_dir not in sys.path:
            sys.path.insert(0, self.rvc_dir)
        os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
        os.environ.setdefault("weight_root", str(rvc_dir / "assets" / "weights"))
        os.environ.setdefault("index_root", str(rvc_dir / "logs"))
        os.environ.setdefault("outside_index_root", str(rvc_dir / "assets" / "indices"))
        os.environ.setdefault("rmvpe_root", str(rvc_dir / "assets" / "rmvpe"))
        os.environ["PATH"] = str(rvc_dir) + os.pathsep + os.environ.get("PATH", "")

        from configs.config import Config  # noqa: PLC0415 - only inside the RVC venv
        from infer.vc.modules import VC  # noqa: PLC0415

        # RVC's Config.arg_parse() reads sys.argv itself; hide our own CLI args.
        original_argv = sys.argv[:]
        sys.argv = [sys.argv[0]]
        try:
            config = Config()
        finally:
            sys.argv = original_argv
        if self.device and self.device != str(config.device):
            if self.device == "cpu":
                import torch  # noqa: PLC0415

                config.device = "cpu"
                config.is_half = False
                config.dtype = torch.float32
            else:
                config.device = self.device
        self._config = config
        self._vc = VC(config)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)

    def health(self) -> dict:
        return {
            "ok": True,
            "device": str(getattr(self._config, "device", self.device)),
            "models": list(self._recent),
        }

    def _ensure_model(self, model: Path) -> None:
        if self._current_model == str(model):
            return
        # RVC's VC.get_vc() resolves the model as <weight_root>/<sid>.
        os.environ["weight_root"] = str(model.parent)
        self._vc.get_vc(model.name)
        self._current_model = str(model)
        if self._current_model in self._recent:
            self._recent.remove(self._current_model)
        self._recent.insert(0, self._current_model)
        del self._recent[2:]

    def convert(self, payload: dict) -> bytes:
        validate_convert_payload(payload)
        # Only allow models/indices under the project's character packs (and
        # RVC's own asset dirs) so a request cannot point torch.load elsewhere.
        model = resolve_allowed_path(payload["model_path"], self.allowed_roots, suffix=".pth")
        if model is None:
            raise ValueError("非法的 model_path（必须是角色目录内的 .pth 模型）")
        if not model.is_file():
            raise ValueError(f"模型文件不存在：{model}")
        index_path = ""
        raw_index = payload.get("index_path") or ""
        if raw_index:
            idx = resolve_allowed_path(raw_index, self.allowed_roots, suffix=".index")
            if idx is None:
                raise ValueError("非法的 index_path（必须是角色目录内的 .index 索引）")
            if idx.is_file():
                index_path = str(idx)
        if self._vc is None:
            raise RuntimeError("RVC 引擎未加载")
        self._ensure_model(model)
        raw_audio = base64.b64decode(payload["audio_wav_b64"])
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        in_path = self.tmp_dir / f"in_{uuid.uuid4().hex}.wav"
        try:
            in_path.write_bytes(raw_audio)
            result = self._vc.vc_single(
                int(payload.get("speaker_id", 0) or 0),
                str(in_path),
                int(payload.get("pitch", 0) or 0),
                str(payload.get("f0_method") or "rmvpe"),
                index_path,
                float(payload.get("index_rate", 0.75)),
                int(payload.get("resample_sr", 0) or 0),
                float(payload.get("rms_mix_rate", 0.25)),
                float(payload.get("protect", 0.33)),
            )
        finally:
            try:
                in_path.unlink()
            except OSError:
                pass
        # vc_single returns either (audio, sr) or (status, audio, sr) depending on
        # the RVC version — extract_vc_audio handles both shapes.
        try:
            audio, sr = extract_vc_audio(result)
        except RuntimeError as exc:
            status = result[0] if isinstance(result, (tuple, list)) and result else ""
            raise RuntimeError(f"RVC 推理失败：{status or result}") from exc
        return encode_wav_int16(audio, sr)


def make_server(host: str, port: int, engine, lock: threading.Lock | None = None, log=None) -> ThreadingHTTPServer:
    lock = lock or threading.Lock()

    def _log(msg: str) -> None:
        if log is not None:
            log(msg)
        else:
            print(f"[rvc_server] {msg}", flush=True)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # noqa: D401
            return

        def _send_json(self, code: int, obj: dict) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            if self.path.split("?")[0] != "/health":
                self._send_json(404, {"error": "not found"})
                return
            try:
                self._send_json(200, engine.health())
            except Exception as exc:  # noqa: BLE001
                self._send_json(500, {"error": str(exc)})

        def do_POST(self):  # noqa: N802
            if self.path.split("?")[0] != "/convert":
                self._send_json(404, {"error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > 32 * 1024 * 1024:
                    raise ValueError("请求体过大")
                raw = self.rfile.read(length) if length > 0 else b""
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValueError(f"JSON 解析失败：{exc}") from exc
                validate_convert_payload(payload)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            try:
                with lock:
                    wav = engine.convert(payload)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except Exception as exc:  # noqa: BLE001
                _log(f"convert failed: {exc}")
                self._send_json(500, {"error": str(exc)})
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(wav)))
            self.end_headers()
            self.wfile.write(wav)

    return ThreadingHTTPServer((host, int(port)), Handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local RVC inference service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9890)
    parser.add_argument("--rvc-dir", default=str(_PROJECT_ROOT / "RVC"))
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--tmp-dir", default=str(_PROJECT_ROOT / "runtime" / "rvc_tmp"))
    args = parser.parse_args(argv)
    engine = RVCEngine(args.rvc_dir, device=args.device, tmp_dir=args.tmp_dir)
    engine.load()
    server = make_server(args.host, args.port, engine)
    print(
        f"[rvc_server] listening on http://{args.host}:{args.port} device={engine.health()['device']}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
