from base64 import b64decode, b64encode
from io import BytesIO
from pathlib import Path

from mss import mss
from PIL import Image


def _grab_primary_image() -> Image.Image:
    with mss() as sct:
        monitor = sct.monitors[1]
        screenshot = sct.grab(monitor)
        return Image.frombytes("RGB", screenshot.size, screenshot.rgb)


def capture_primary_screen(output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image = _grab_primary_image()
    image.save(output_path.as_posix(), format="PNG")
    return output_path


def image_to_data_url(image_path: Path) -> str:
    raw = image_path.read_bytes()
    b64 = b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _resize_to_max_edge(image: Image.Image, max_edge: int) -> Image.Image:
    w, h = image.size
    longest = max(w, h)
    if longest <= max_edge:
        return image
    ratio = max_edge / float(longest)
    size = (max(1, round(w * ratio)), max(1, round(h * ratio)))
    return image.resize(size, Image.LANCZOS)


def encode_screen_data_url(image: Image.Image, max_edge: int = 1280, quality: int = 80) -> str:
    resized = _resize_to_max_edge(image.convert("RGB"), max_edge)
    buf = BytesIO()
    resized.save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + b64encode(buf.getvalue()).decode("ascii")


def capture_screen_data_url(
    max_edge: int = 1280, quality: int = 80, path: Path | None = None
) -> str:
    url = encode_screen_data_url(_grab_primary_image(), max_edge=max_edge, quality=quality)
    if path is not None:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b64decode(url.split(",", 1)[1]))
    return url


def dhash(image: Image.Image, hash_size: int = 8) -> int:
    gray = image.convert("L").resize((hash_size + 1, hash_size), Image.LANCZOS)
    pixels = list(gray.getdata())
    bits = 0
    for row in range(hash_size):
        base = row * (hash_size + 1)
        for col in range(hash_size):
            left = pixels[base + col]
            right = pixels[base + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def hamming_distance(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def capture_small_dhash(max_edge: int = 256) -> int:
    small = _resize_to_max_edge(_grab_primary_image(), max_edge)
    return dhash(small)
