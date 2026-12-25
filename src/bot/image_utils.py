"""Turn OneBot image segments into data URLs a multimodal LLM can consume.

Sources can be:
- ``data:image/...;base64,...`` (already encoded)
- ``http(s)://...`` (QQ image CDN)
- a local file path (NapCat sometimes reports its cache path)
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

import requests
from PIL import Image

MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB per image
_RAW_MIMES = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
_USER_AGENT = "Mozilla/5.0 (ProjectLeaf QQ Bot)"


def _bytes_to_data_url(raw: bytes) -> str:
    """Validate image bytes and return a data URL (GIF/BMP converted to PNG)."""
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        return ""
    try:
        with Image.open(io.BytesIO(raw)) as im:
            fmt = (im.format or "").lower()
            if fmt in _RAW_MIMES:
                return f"data:{_RAW_MIMES[fmt]};base64,{base64.b64encode(raw).decode()}"
            # Formats such as GIF/BMP are not reliably accepted by vision APIs.
            im.seek(0)
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="PNG")
            return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def source_to_data_url(source: str, timeout: float = 15.0) -> str:
    """Resolve one image source to a data URL, or ``""`` on failure."""
    src = (source or "").strip()
    if not src:
        return ""
    if src.startswith("data:image/"):
        return src

    if src.startswith(("http://", "https://")):
        try:
            with requests.get(
                src,
                timeout=timeout,
                stream=True,
                headers={"User-Agent": _USER_AGENT},
            ) as resp:
                resp.raise_for_status()
                length = int(resp.headers.get("Content-Length") or 0)
                if length > MAX_IMAGE_BYTES:
                    return ""
                raw = resp.raw.read(MAX_IMAGE_BYTES + 1, decode_content=True)
                if len(raw) > MAX_IMAGE_BYTES:
                    return ""
                return _bytes_to_data_url(raw)
        except Exception:
            return ""

    try:
        path = Path(src)
        if path.is_file():
            return _bytes_to_data_url(path.read_bytes())
    except OSError:
        pass
    return ""


def fetch_image_data_urls(sources: list[str], limit: int = 2) -> list[str]:
    """Resolve up to *limit* image sources, skipping failures."""
    result: list[str] = []
    for src in sources:
        if len(result) >= max(1, limit):
            break
        data_url = source_to_data_url(src)
        if data_url:
            result.append(data_url)
    return result
