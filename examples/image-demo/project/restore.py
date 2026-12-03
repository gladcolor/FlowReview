"""A toy rolling-shutter repair, small enough to read in one sitting.

A striped scene is "captured" with every row shifted sideways by a different
amount, the wobble a rolling shutter makes when the camera shakes. The shift of
each row is estimated against a sharp reference and undone. NumPy only.
"""

import numpy as np


def make_scene(height=96, width=160):
    """The sharp scene: coloured vertical bars, a bright diagonal band, a darker floor."""
    y, x = np.mgrid[0:height, 0:width]
    scene = np.zeros((height, width, 3), dtype=np.uint8)
    scene[..., 0] = np.where((x // 20) % 2 == 0, 190, 60)
    scene[..., 1] = np.clip(40 + x, 0, 255)
    scene[..., 2] = np.where(np.abs(x - 1.3 * y - 20) < 9, 235, 70)
    scene[height * 3 // 4:] //= 2
    return scene


def add_row_wobble(scene, amplitude=6.0, period=31.0):
    """Shift each row sideways by a slowly varying amount, as a shaking rolling shutter does."""
    rows = np.arange(scene.shape[0])
    true_shifts = np.rint(amplitude * np.sin(2 * np.pi * rows / period)).astype(int)
    captured = np.stack([np.roll(scene[r], s, axis=0) for r, s in zip(rows, true_shifts)])
    return captured


def to_gray(image):
    """Brightness of each pixel."""
    return image.astype(float).mean(axis=2)


def estimate_shifts(reference, gray, max_shift=8):
    """For every row, the sideways shift that best lines it up with the reference."""
    candidates = np.arange(-max_shift, max_shift + 1)
    cost = np.stack([np.abs(np.roll(gray, -s, axis=1) - reference).mean(axis=1) for s in candidates])
    shifts = candidates[cost.argmin(axis=0)]
    return shifts


def undo_shifts(image, shifts):
    """Move every row back by its estimated shift."""
    restored = np.stack([np.roll(image[r], -int(s), axis=0) for r, s in enumerate(shifts)])
    return restored


def main(amplitude=6.0):
    """Wobble a scene, repair it, and report how much error is left."""
    scene = make_scene()
    captured = add_row_wobble(scene, amplitude)
    reference = to_gray(scene)
    gray = to_gray(captured)
    shifts = estimate_shifts(reference, gray)
    restored = undo_shifts(captured, shifts)
    error = np.abs(restored.astype(float) - scene).mean(axis=2)
    before = float(np.abs(captured.astype(float) - scene).mean())
    after = float(error.mean())
    return {"error_before": round(before, 3), "error_after": round(after, 3),
            "largest_shift": int(np.abs(shifts).max())}


if __name__ == "__main__":
    print(main())
