import base64
import unittest
from io import BytesIO

from PIL import Image, ImageDraw

from src import screen_capture as sc


def _sample(w=1920, h=1080, box=False):
    im = Image.new("RGB", (w, h), "white")
    if box:
        ImageDraw.Draw(im).rectangle((0, 0, w // 4, h // 4), fill="black")
    return im


class ScreenCaptureTests(unittest.TestCase):
    def test_encode_resizes_long_edge(self):
        url = sc.encode_screen_data_url(_sample(), max_edge=1280, quality=80)
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))
        raw = base64.b64decode(url.split(",", 1)[1])
        with Image.open(BytesIO(raw)) as im:
            self.assertEqual(im.size, (1280, 720))

    def test_encode_keeps_small_image(self):
        url = sc.encode_screen_data_url(_sample(100, 50), max_edge=1280)
        raw = base64.b64decode(url.split(",", 1)[1])
        with Image.open(BytesIO(raw)) as im:
            self.assertEqual(im.size, (100, 50))

    def test_dhash_same_and_different(self):
        a = sc.dhash(_sample())
        b = sc.dhash(_sample())
        c = sc.dhash(_sample(box=True))
        self.assertEqual(sc.hamming_distance(a, b), 0)
        self.assertGreater(sc.hamming_distance(a, c), 0)


if __name__ == "__main__":
    unittest.main()
