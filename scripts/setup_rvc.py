"""One-shot, idempotent installer for the local RVC voice-conversion runtime.

Steps (each skipped when its artifact already exists):
  1. git clone the official RVC WebUI repo into ``RVC/``
  2. create ``RVC/.venv`` with Python 3.12 via uv
  3. install torch/torchaudio 2.7.1+cu118
  4. install ``RVC/requirments_cu118_py312.txt``
  5. fetch ffmpeg.exe / ffprobe.exe into ``RVC/``
  6. fetch HuBERT + RMVPE model files into ``RVC/assets/``
  7. self-check (torch CUDA + RVC imports)

Usage:
    .venv\\Scripts\\python.exe scripts\\setup_rvc.py [--check]

Environment overrides: ``HF_ENDPOINT`` (asset mirror base), ``RVC_FFMPEG_URL``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RVC_DIR = PROJECT_ROOT / "RVC"
RVC_REPO = "https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI.git"
TORCH_VERSION = "2.7.1+cu118"
TORCH_INDEX = "https://download.pytorch.org/whl/cu118"
TORCH_INDEX_FALLBACK = "https://mirrors.nju.edu.cn/pytorch/whl/cu118"
FFMPEG_ZIP_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
HF_BASE = "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main"
HF_MIRROR = "https://hf-mirror.com/lj1995/VoiceConversionWebUI/resolve/main"
ASSETS = (
    ("hubert_base/config.json", "assets/hubert_base/config.json"),
    ("hubert_base/preprocessor_config.json", "assets/hubert_base/preprocessor_config.json"),
    ("hubert_base/pytorch_model.bin", "assets/hubert_base/pytorch_model.bin"),
    ("rmvpe.pt", "assets/rmvpe/rmvpe.pt"),
)
FFMPEG_FILES = ("ffmpeg.exe", "ffprobe.exe")
MIN_BINARY = 1024 * 1024
MIN_ASSET = 128  # some HF config JSON files are only a few hundred bytes


def log(msg: str) -> None:
    print(f"[setup_rvc] {msg}", flush=True)


def run(cmd: list[str], cwd: Path | None = None) -> int:
    log("$ " + " ".join(cmd))
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None)
    return proc.returncode


def _uv() -> str:
    found = shutil.which("uv")
    if found:
        return found
    fallback = Path.home() / ".local" / "bin" / "uv.exe"
    return str(fallback) if fallback.is_file() else "uv"


def venv_python(rvc_dir: Path) -> Path:
    return rvc_dir / ".venv" / "Scripts" / "python.exe"


def _venv_py_ok(rvc_dir: Path, code: str) -> bool:
    py = venv_python(rvc_dir)
    if not py.is_file():
        return False
    try:
        proc = subprocess.run([str(py), "-c", code], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def download(url: str, dest: Path, *, min_size: int = MIN_ASSET) -> bool:
    """Download url to dest atomically; skip when dest already looks complete."""
    if dest.is_file() and dest.stat().st_size > min_size:
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    log(f"download {url} -> {dest}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 project-leaf-setup"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp, tmp.open("wb") as fp:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                fp.write(chunk)
        if tmp.stat().st_size <= min_size:
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(dest)
        return True
    except Exception as exc:  # noqa: BLE001
        log(f"download failed: {exc}")
        tmp.unlink(missing_ok=True)
        return False


def _safe_to_remove(path: Path) -> bool:
    """Refuse to delete the drive root, home, project root or any ancestor of it."""
    try:
        p = Path(path).resolve()
        home = Path.home().resolve()
        project = PROJECT_ROOT.resolve()
    except OSError:
        return False
    if p == p.parent or p == home or p == project:
        return False
    if project.is_relative_to(p):
        return False
    return True


def step_clone(rvc_dir: Path) -> None:
    if (rvc_dir / "infer" / "vc" / "modules.py").is_file():
        log("RVC repo already present")
        return
    if rvc_dir.exists() and any(rvc_dir.iterdir()):
        if not _safe_to_remove(rvc_dir):
            raise RuntimeError(f"拒绝删除不安全的目录：{rvc_dir}")
        log("RVC directory exists but is incomplete; removing before clone")
        shutil.rmtree(rvc_dir, ignore_errors=True)
    run(["git", "-c", "http.proxy=", "-c", "https.proxy=", "clone", "--depth", "1", RVC_REPO, str(rvc_dir)])


def step_venv(rvc_dir: Path) -> None:
    if venv_python(rvc_dir).is_file():
        log("RVC venv already present")
        return
    if run([_uv(), "venv", "--python", "3.12", str(rvc_dir / ".venv")]) != 0:
        raise RuntimeError("uv venv --python 3.12 failed")


def step_torch(rvc_dir: Path) -> None:
    if _venv_py_ok(rvc_dir, "import torch, torchaudio; assert torch.__version__.startswith('2.7.1')"):
        log("torch 2.7.1+cu118 already installed")
        return
    py = str(venv_python(rvc_dir))
    cmd = [_uv(), "pip", "install", "--python", py, f"torch=={TORCH_VERSION}", f"torchaudio=={TORCH_VERSION}", "--index-url", TORCH_INDEX]
    if run(cmd) != 0:
        log("official pytorch index failed; trying mirror")
        cmd[cmd.index(TORCH_INDEX)] = TORCH_INDEX_FALLBACK
        if run(cmd) != 0:
            raise RuntimeError("torch/torchaudio install failed")


def step_requirements(rvc_dir: Path) -> None:
    check = "import transformers, faiss, librosa, soundfile, ffmpeg, torchfcpe, praat_parselmouth"
    if _venv_py_ok(rvc_dir, check):
        log("RVC requirements already installed")
        return
    req = rvc_dir / "requirments_cu118_py312.txt"
    if not req.is_file():
        raise RuntimeError(f"requirements file missing: {req}")
    if run([_uv(), "pip", "install", "--python", str(venv_python(rvc_dir)), "-r", str(req)]) != 0:
        raise RuntimeError("RVC requirements install failed")


def step_ffmpeg(rvc_dir: Path) -> None:
    if all((rvc_dir / name).is_file() and (rvc_dir / name).stat().st_size > MIN_BINARY for name in FFMPEG_FILES):
        log("ffmpeg/ffprobe already present")
        return
    url = os.getenv("RVC_FFMPEG_URL", FFMPEG_ZIP_URL)
    with tempfile.TemporaryDirectory() as td:
        zip_path = Path(td) / "ffmpeg.zip"
        if not download(url, zip_path, min_size=MIN_BINARY):
            raise RuntimeError(f"ffmpeg download failed: {url}")
        with zipfile.ZipFile(zip_path) as zf:
            for member in zf.namelist():
                name = member.rsplit("/", 1)[-1].lower()
                if name in FFMPEG_FILES:
                    target = rvc_dir / name
                    with zf.open(member) as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    log(f"extracted {name}")
    missing = [n for n in FFMPEG_FILES if not (rvc_dir / n).is_file()]
    if missing:
        raise RuntimeError(f"ffmpeg binaries missing after extract: {missing}")


def step_assets(rvc_dir: Path) -> None:
    endpoints = []
    custom = os.getenv("HF_ENDPOINT", "").strip().rstrip("/")
    if custom:
        endpoints.append(f"{custom}/lj1995/VoiceConversionWebUI/resolve/main")
    endpoints.extend([HF_BASE, HF_MIRROR])
    for remote, local in ASSETS:
        dest = rvc_dir / local
        if dest.is_file() and dest.stat().st_size > MIN_ASSET:
            continue
        ok = False
        for base in endpoints:
            if download(f"{base}/{remote}", dest):
                ok = True
                break
        if not ok:
            raise RuntimeError(f"asset download failed: {remote}")


def self_check(rvc_dir: Path) -> bool:
    py = venv_python(rvc_dir)
    if not py.is_file():
        log(f"self-check FAILED: missing {py}")
        return False
    code = (
        "import sys, os\n"
        "rvc_dir = sys.argv[1]\n"
        "sys.path.insert(0, rvc_dir)\n"
        "os.chdir(rvc_dir)\n"
        "os.environ.setdefault('rmvpe_root', os.path.join(rvc_dir, 'assets', 'rmvpe'))\n"
        "os.environ.setdefault('weight_root', os.path.join(rvc_dir, 'assets', 'weights'))\n"
        "import torch\n"
        "print('torch', torch.__version__, 'cuda', torch.cuda.is_available())\n"
        "import configs.config, infer.vc.modules\n"
        "print('rvc imports ok')\n"
    )
    proc = subprocess.run([str(py), "-c", code, str(rvc_dir)], capture_output=True, text=True)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if out:
        log(out)
    if proc.returncode != 0:
        log("self-check FAILED:\n" + err[-2000:])
        return False
    log("[OK] self-check passed")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install the local RVC runtime (idempotent).")
    parser.add_argument("--check", action="store_true", help="只运行自检")
    parser.add_argument("--rvc-dir", default=str(RVC_DIR))
    args = parser.parse_args(argv)
    rvc_dir = Path(args.rvc_dir).resolve()
    if args.check:
        return 0 if self_check(rvc_dir) else 1
    try:
        step_clone(rvc_dir)
        step_venv(rvc_dir)
        step_torch(rvc_dir)
        step_requirements(rvc_dir)
        step_ffmpeg(rvc_dir)
        step_assets(rvc_dir)
    except Exception as exc:  # noqa: BLE001
        log(f"FAILED: {exc}")
        return 1
    return 0 if self_check(rvc_dir) else 1


if __name__ == "__main__":
    raise SystemExit(main())
