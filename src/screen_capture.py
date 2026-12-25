from base64 import b64encode
from pathlib import Path

from mss import mss


def capture_primary_screen(output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with mss() as sct:
        monitor = sct.monitors[1]
        screenshot = sct.grab(monitor)
        from PIL import Image

        image = Image.frombytes("RGB", screenshot.size, screenshot.rgb)
        image.save(output_path.as_posix(), format="PNG")
    return output_path


def image_to_data_url(image_path: Path) -> str:
    raw = image_path.read_bytes()
    b64 = b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"
