"""Optional read-only decode checks for the five 24 fps preview films.

Uses a system Python with NumPy and OpenCV. It does not import or run Blender.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

FILMS = {
    "sleepy": (144, 1080, 1490),
    "sleepy-turntable": (216, 960, 1324),
    "stride": (120, 960, 960),
    "trot": (96, 1280, 720),
    "team": (72, 1280, 720),
}


def check(folder, name):
    """Detect missing, static, malformed or tightly cropped sample renders."""
    count, width, height = FILMS[name]
    path = folder / f"{name}.mp4"
    movie = cv2.VideoCapture(str(path))
    n, borders, changes = 0, [], []
    previous = None
    try:
        if not movie.isOpened() or movie.get(cv2.CAP_PROP_FPS) != 24:
            raise ValueError(f"could not open a 24 fps video at {path}")
        while True:
            ok, frame = movie.read()
            if not ok:
                break
            n += 1
            if frame.shape != (height, width, 3):
                raise ValueError(f"{name}: unexpected dimensions on frame {n}")
            sample = frame[::4, ::4].astype("int16")
            if sample.std() <= 15:
                raise ValueError(f"{name}: nearly blank frame {n}")
            if name.startswith("sleepy"):
                y, x = np.nonzero(np.max(np.abs(sample - sample[0, 0]), -1) > 45)
                if not len(y):
                    raise ValueError(f"{name}: no foreground on frame {n}")
                borders.append((4 * x.min(), width - 4 * x.max(), 4 * y.min(), height - 4 * y.max()))
            if previous is not None:
                changes.append(float(np.abs(sample - previous).mean()))
            previous = sample
    finally:
        movie.release()
    if n != count or np.mean(changes) <= 0.05:
        raise ValueError(f"{name}: static clip or wrong frame count ({n}/{count})")
    if borders and np.min(borders) <= 35:
        raise ValueError(f"{name}: insufficient margin")
    return dict(
        frames=n,
        width=width,
        height=height,
        fps=24,
        sampled_margin_lrtb_px=np.min(borders, axis=0).tolist() if borders else None,
        mean_frame_change=float(np.mean(changes)),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("build"))
    args = p.parse_args()
    print(json.dumps({name: check(args.out, name) for name in FILMS}, indent=2, allow_nan=False))
