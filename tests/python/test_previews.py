"""Image previews in run records.

The recorder never imports NumPy; it uses the array's own methods. These tests
need NumPy to make the arrays and are skipped where it is not installed.
"""

import base64
import json
import struct
import unittest
import zlib

from helpers import ProjectCase, by_label, starts
from flowreview import recorder, runs
from flowreview.store import Store

try:
    import numpy as np
except Exception:                                      # pragma: no cover
    np = None


def decode_png(data):
    """(width, height, channels, pixel bytes) of an 8-bit PNG with unfiltered rows."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    pos, idat, head = 8, b"", None
    while pos < len(data):
        length, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        crc, = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
        assert crc == zlib.crc32(tag + body) & 0xFFFFFFFF, "bad checksum in %r" % tag
        if tag == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif tag == b"IDAT":
            idat += body
        pos += 12 + length
    width, height, depth, color = head[:4]
    assert depth == 8
    channels = {0: 1, 2: 3, 6: 4}[color]
    raw = zlib.decompress(idat)
    stride = width * channels + 1
    assert len(raw) == stride * height
    rows = []
    for i in range(height):
        assert raw[i * stride] == 0, "row %d is filtered" % i
        rows.append(raw[i * stride + 1:(i + 1) * stride])
    return width, height, channels, b"".join(rows)


SRC = """
    import numpy as np

    def make(n):
        img = np.zeros((n, 2 * n, 3), dtype=np.uint8)
        img[:, :, 2] = 200
        img[n // 2:, :, 0] = 50
        return img

    def run(n=64):
        img = make(n)
        gray = img.mean(axis=2)
        mask = gray > 80
        count = int(mask.sum())
        return count
"""


@unittest.skipIf(np is None, "NumPy is not installed")
class PreviewPngTests(unittest.TestCase):
    def test_colour_image_is_thinned_out_not_altered(self):
        arr = (np.arange(40 * 80 * 3) % 251).astype(np.uint8).reshape(40, 80, 3)
        pic = recorder.preview_png(arr, max_side=20)
        self.assertEqual((pic["w"], pic["h"], pic["channels"], pic["every"], pic["note"]), (20, 10, 3, 4, ""))
        width, height, channels, pixels = decode_png(pic["png"])
        self.assertEqual((width, height, channels), (20, 10, 3))
        self.assertEqual(pixels, arr[::4, ::4].tobytes())
        # small enough already: kept pixel for pixel
        same = recorder.preview_png(arr, max_side=256)
        self.assertEqual(decode_png(same["png"])[3], arr.tobytes())

    def test_other_number_types_are_stretched_and_say_so(self):
        ramp = np.linspace(-2.0, 6.0, 32 * 32).reshape(32, 32)
        pic = recorder.preview_png(ramp)
        pixels = decode_png(pic["png"])[3]
        self.assertEqual((pixels[0], pixels[-1], pic["channels"]), (0, 255, 1))
        self.assertIn("stretched from -2 (black) to 6 (white)", pic["note"])
        wide = recorder.preview_png(np.full((16, 16), 4000, dtype=np.uint16))
        self.assertEqual(set(decode_png(wide["png"])[3]), {0})      # flat image: no contrast to stretch
        holes = ramp.copy()
        holes[0, 0] = np.nan
        self.assertIn("NaN", recorder.preview_png(holes)["note"])
        mask = recorder.preview_png(ramp > 0)
        self.assertEqual(set(decode_png(mask["png"])[3]), {0, 255})
        self.assertIn("mask", mask["note"])
        one = recorder.preview_png(np.zeros((16, 16, 1), dtype=np.uint8))
        self.assertEqual(one["channels"], 1)

    def test_things_that_are_not_images_get_no_preview(self):
        for value in (np.arange(100), np.zeros((4, 4)), np.zeros((16, 16, 5)), np.zeros((2, 16, 16, 3)),
                      np.array([["a"] * 16] * 16), [[0] * 16] * 16, "text", None, object()):
            self.assertIsNone(recorder.preview_png(value))

        class Liar:                                    # looks like an array, breaks when used
            shape = (16, 16)
            dtype = np.dtype("uint8")

            def __getitem__(self, key):
                raise RuntimeError("no")

        self.assertIsNone(recorder.preview_png(Liar()))


@unittest.skipIf(np is None, "NumPy is not installed")
class RecordedPreviewTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"m.py": SRC})

    def test_a_recorded_run_keeps_small_pictures_of_image_values(self):
        rec, snap = recorder.record(self.root, "m.py::run", call_kwargs={"n": 64}, preview_size=32)
        self.assertEqual(rec["status"], "ok")
        obs = {o["node"]: o for o in rec["observations"]}
        img = obs[by_label(snap, "make")["id"]]["outputs"]["img"]
        self.assertEqual(img["shape"], [64, 128, 3])
        self.assertEqual({k: img["preview"][k] for k in ("w", "h", "channels", "every")},
                         {"w": 32, "h": 16, "channels": 3, "every": 4})
        gray = obs[starts(snap, "gray = img.mean")["id"]]["outputs"]["gray"]
        self.assertEqual(gray["preview"]["channels"], 1)
        self.assertIn("stretched", gray["preview"]["note"])
        mask = obs[starts(snap, "mask = gray")["id"]]["outputs"]["mask"]
        self.assertIn("mask", mask["preview"]["note"])
        count = obs[starts(snap, "count = int")["id"]]["outputs"]["count"]
        self.assertNotIn("preview", count)
        # every picture an observation names is in the record, once
        keys = set()
        for o in rec["observations"]:
            for outs in (o.get("outputs") or {}, o.get("lastOutputs") or {}):
                keys.update(v["preview"]["key"] for v in outs.values() if "preview" in v)
        self.assertEqual(keys, set(rec["previews"]))
        # the image as make() builds it (black, then one channel set, then the other), gray, mask
        self.assertEqual(len(keys), 5)
        # the finished image appears three times (last step of make, its return, the caller): one picture
        returned = obs[starts(snap, "return img")["id"]]["outputs"]["<return>"]
        self.assertEqual(returned["preview"]["key"], img["preview"]["key"])
        width, height, channels, pixels = decode_png(base64.b64decode(rec["previews"][img["preview"]["key"]]))
        self.assertEqual((width, height, channels), (32, 16, 3))
        self.assertEqual(pixels[:3], bytes([0, 0, 200]))
        self.assertEqual(pixels[-3:], bytes([50, 0, 200]))
        self.assertEqual(rec["recorder"]["previewSize"], 32)

    def test_previews_can_be_turned_off_and_then_the_record_is_as_before(self):
        rec, _ = recorder.record(self.root, "m.py::run", preview_size=0)
        self.assertNotIn("previews", rec)
        self.assertNotIn("previewSize", rec["recorder"])
        self.assertNotIn('"preview"', json.dumps(rec["observations"]))

    def test_queries_stay_small_and_one_picture_is_fetched_by_key(self):
        rec, snap = recorder.record(self.root, "m.py::run", preview_size=48, run_id="r_pics")
        store = Store(self.root)
        store.save_snapshot(snap)
        runs.import_run(store, rec)
        key = next(iter(rec["previews"]))
        got = self.cli("run", "preview", "r_pics", key)["preview"]
        self.assertEqual((got["runId"], got["key"], got["mime"]), ("r_pics", key, "image/png"))
        self.assertEqual(base64.b64decode(got["base64"])[:8], b"\x89PNG\r\n\x1a\n")
        shown = self.cli("run", "show", "r_pics")["run"]
        self.assertNotIn("previews", shown)
        self.assertEqual(shown["previewCount"], len(rec["previews"]))
        overlay = self.cli("run", "overlay", "r_pics", "--entry", "m.py::run")["overlay"]
        text = json.dumps(overlay)
        self.assertNotIn(rec["previews"][key][:60], text, "pictures are not sent with the overlay")
        self.assertIn(key, text, "but each value says which picture is its own")
        missing = self.cli("run", "preview", "r_pics", "p_nope", expect_ok=False)
        self.assertEqual(missing["error"]["code"], "not-found")


if __name__ == "__main__":
    unittest.main()
