"""GPT-SoVITS service lifecycle (on-demand start / idle stop) and voice selection."""

from __future__ import annotations

import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

from src.tts_engine import GPTSoVITSSpeaker
from src.rvc_tts import RVCSpeaker
from src.win_launch import hidden_flags


def _default_port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


def _default_health(url: str) -> bool:
    try:
        resp = requests.get(f"{url.rstrip('/')}/health", timeout=2)
        if resp.status_code != 200:
            return False
        return bool(resp.json().get("ok"))
    except Exception:  # noqa: BLE001
        return False


_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _abs(path: str) -> str:
    """Resolve a project-relative path to an absolute path (GPT-SoVITS server runs in another cwd)."""
    if not path:
        return ""
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = (_PROJECT_ROOT / p).resolve()
    return str(p)


def _vget(voice, key: str, default=None):
    if isinstance(voice, dict):
        return voice.get(key, default)
    return getattr(voice, key, default)


def _proc_dead(proc) -> bool:
    """True when a subprocess has exited (tolerant of fake proc objects in tests)."""
    poll = getattr(proc, "poll", None)
    if not callable(poll):
        return False
    try:
        return poll() is not None
    except Exception:  # noqa: BLE001
        return False


class TTSManager:
    def __init__(self, settings, process_launcher=None, port_checker=None, health_checker=None) -> None:
        self._settings = settings
        self._process_launcher = process_launcher or self._default_launch
        self._port_checker = port_checker or _default_port_open
        self._health_checker = health_checker or _default_health
        self._proc = None
        self._last_loaded: tuple[str, str] | None = None
        self._last_activity = time.monotonic()
        self._lock = threading.RLock()

    # ── service lifecycle ────────────────────────────────────
    def _url(self) -> str:
        return (self._settings.gpt_sovits_url or "").rstrip("/")

    def _host_port(self) -> tuple[str, int]:
        parsed = urlparse(self._url())
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 9880
        return host, port

    def _rvc_url(self) -> str:
        return (getattr(self._settings, "rvc_url", "") or "http://127.0.0.1:9890").rstrip("/")

    def _rvc_port(self) -> int:
        parsed = urlparse(self._rvc_url())
        return parsed.port or 9890

    def _default_launch(self, settings):
        if settings.tts_provider == "rvc":
            cmd = [
                _abs(settings.rvc_runtime_python),
                _abs("src/rvc_server.py"),
                "--port",
                str(self._rvc_port()),
                "--rvc-dir",
                _abs(settings.rvc_dir),
                "--device",
                settings.rvc_device,
            ]
            return subprocess.Popen(
                cmd,
                cwd=str(_PROJECT_ROOT),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=hidden_flags(),
            )
        host, port = self._host_port()
        api_dir = _abs(settings.gpt_sovits_api_dir)
        # Reference audio/text come from each voice's character.json config per request,
        # so the server's default reference is not needed at launch.
        cmd = [
            _abs(settings.gpt_sovits_runtime_python),
            "api.py",
            "-a",
            host,
            "-p",
            str(port),
            "-s",
            _abs(settings.gpt_sovits_model_pth),
            "-g",
            _abs(settings.gpt_sovits_model_ckpt),
        ]
        return subprocess.Popen(
            cmd,
            cwd=api_dir or None,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=hidden_flags(),
        )

    def _spawn_if_needed(self, settings) -> bool:
        """Start the service subprocess unless a live one we launched already exists."""
        if self._proc is not None and not _proc_dead(self._proc):
            return True
        self._proc = None
        try:
            self._proc = self._process_launcher(settings)
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"[TTS] 启动 TTS 服务失败：{exc}")
            self._proc = None
            return False

    def _terminate_proc(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if not _proc_dead(proc):
                proc.terminate()
                wait = getattr(proc, "wait", None)
                if callable(wait):
                    try:
                        wait(timeout=5.0)
                    except Exception:  # noqa: BLE001
                        kill = getattr(proc, "kill", None)
                        if callable(kill):
                            try:
                                kill()
                            except Exception:  # noqa: BLE001
                                pass
        except Exception:  # noqa: BLE001
            pass

    def shutdown(self) -> None:
        """Stop any TTS service process we started (called on app exit)."""
        with self._lock:
            self._terminate_proc()
            self._last_loaded = None

    def ensure_running(self, timeout: float = 90.0) -> bool:
        with self._lock:
            return self._ensure_running_locked(timeout)

    def _ensure_running_locked(self, timeout: float) -> bool:
        s = self._settings
        if self._proc is not None and _proc_dead(self._proc):
            self._proc = None
        if s.tts_provider == "rvc":
            if self._health_checker(self._rvc_url()):
                return True
            if not (getattr(s, "rvc_runtime_python", "") and getattr(s, "rvc_dir", "")):
                return False
            if not self._spawn_if_needed(s):
                return False
            deadline = time.monotonic() + max(0.0, timeout)
            while time.monotonic() < deadline:
                if self._health_checker(self._rvc_url()):
                    return True
                if self._proc is not None and _proc_dead(self._proc):
                    print("[TTS] RVC 服务进程已退出。")
                    self._proc = None
                    return False
                time.sleep(0.5)
            self._terminate_proc()
            return False
        host, port = self._host_port()
        if self._port_checker(host, port):
            return True
        if s.tts_provider != "gpt_sovits":
            return False
        if not (s.gpt_sovits_api_dir and s.gpt_sovits_runtime_python and s.gpt_sovits_model_pth and s.gpt_sovits_model_ckpt):
            return False
        if not self._spawn_if_needed(s):
            return False
        deadline = time.monotonic() + max(0.0, timeout)
        while time.monotonic() < deadline:
            if self._port_checker(host, port):
                return True
            if self._proc is not None and _proc_dead(self._proc):
                print("[TTS] GPT-SoVITS 服务进程已退出。")
                self._proc = None
                return False
            time.sleep(0.1)
        self._terminate_proc()
        return False

    def note_activity(self, now: float | None = None) -> None:
        self._last_activity = time.monotonic() if now is None else now

    def stop_if_idle(self, now: float | None = None) -> bool:
        with self._lock:
            s = self._settings
            if s.tts_keep_alive or s.tts_idle_stop_seconds <= 0:
                return False
            if self._proc is None:
                return False
            if _proc_dead(self._proc):
                self._proc = None
                self._last_loaded = None
                return False
            now = time.monotonic() if now is None else now
            if (now - self._last_activity) < s.tts_idle_stop_seconds:
                return False
            self._terminate_proc()
            self._last_loaded = None
            return True

    # ── model weights ────────────────────────────────────────
    def switch_model(self, gpt_path: str, sovits_path: str) -> bool:
        if not gpt_path or not sovits_path:
            return False
        gpt_path = _abs(gpt_path)
        sovits_path = _abs(sovits_path)
        key = (gpt_path, sovits_path)
        with self._lock:
            if key == self._last_loaded:
                return True
            resp = None
            try:
                resp = requests.post(
                    f"{self._url()}/set_model",
                    json={"gpt_model_path": gpt_path, "sovits_model_path": sovits_path},
                    timeout=60,
                )
                resp.raise_for_status()
            except Exception as exc:  # noqa: BLE001
                detail = ""
                try:
                    detail = f" | {resp.text[:200]}"
                except Exception:  # noqa: BLE001
                    pass
                print(f"[TTS] 切换语音权重失败：{exc}{detail}")
                return False
            self._last_loaded = key
            return True

    # ── voice → speaker ──────────────────────────────────────
    def speaker_for(self, voice, emotion_ref_dir: str | None = None) -> GPTSoVITSSpeaker | RVCSpeaker | None:
        s = self._settings
        if s.tts_provider == "rvc":
            rvc = _vget(voice, "rvc", None)
            if not isinstance(rvc, dict) or not rvc.get("model_path"):
                return None
            return RVCSpeaker(
                rvc=rvc,
                server_url=self._rvc_url(),
                timeout=s.rvc_timeout,
                edge_defaults={
                    "voice": s.edge_tts_voice,
                    "rate": s.edge_tts_rate,
                    "pitch": s.edge_tts_pitch,
                    "volume": s.edge_tts_volume,
                },
            )
        if s.tts_provider != "gpt_sovits":
            return None
        gs = _vget(voice, "gpt_sovits", None)
        if not gs:
            return None
        if gs.get("gpt_model_path") and gs.get("sovits_model_path"):
            if not self.switch_model(gs["gpt_model_path"], gs["sovits_model_path"]):
                return None
        s = self._settings
        speaker = GPTSoVITSSpeaker(
            url=self._url(),
            text_lang=s.gpt_sovits_text_lang,
            prompt_lang=gs.get("prompt_lang") or "",
            prompt_text=gs.get("prompt_text") or "",
            ref_wav=_abs(gs.get("ref_wav") or ""),
            speed=s.gpt_sovits_speed,
            timeout=s.gpt_sovits_timeout,
            split_text=s.gpt_sovits_split_text,
        )
        return speaker
