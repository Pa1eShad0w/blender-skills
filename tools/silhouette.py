"""Optional front-view check. Read-only foreground statistics, no image generation.

Requires system Python, NumPy and OpenCV. For the Sleepy sheet the default
coordinates are the original full sheet, not the cropped panel.
"""

import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np


def read(path):
    data = path.read_bytes()
    rgb = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if rgb is None:
        raise ValueError(f"unreadable image {path}")
    return rgb[:, :, ::-1].astype(np.int16), hashlib.sha256(data).hexdigest()


def compare(sheet, render, rect, center, span, thresholds=(20, 30, 40)):
    """Compare fixed camera-projected samples to a uniformly lit paper background.

    For each pixel of the reference ROI, look up the nearest render pixel
    at the same draft coordinates. No scale fitting or post-alignment.
    """
    x0, y0, x1, y1 = rect
    h, w = render.shape[:2]
    if not (0 <= x0 < x1 <= sheet.shape[1] and 0 <= y0 < y1 <= sheet.shape[0]) or span <= 0:
        raise ValueError("invalid reference rectangle or orthographic span")
    scale = max(h, w) / span
    x = np.floor(w * 0.5 + (np.arange(x0, x1) + 0.5 - center[0]) * scale).astype(int)
    y = np.floor(h * 0.5 + (np.arange(y0, y1) + 0.5 - center[1]) * scale).astype(int)
    if x[0] < 0 or y[0] < 0 or x[-1] >= w or y[-1] >= h:
        raise ValueError("comparison rectangle exceeds the camera view")
    a = sheet[y0:y1, x0:x1]
    b = render[y[:, None], x[None, :]]

    def distance(rgb):
        border = np.concatenate([rgb[0], rgb[-1], rgb[1:-1, 0], rgb[1:-1, -1]])
        paper = np.median(border, axis=0)
        return np.max(abs(rgb - paper), axis=-1), paper.tolist()

    first, bg1 = distance(a)
    second, bg2 = distance(b)
    metrics = []
    for threshold in thresholds:
        ac, bc = first > threshold, second > threshold
        union = int((ac | bc).sum())
        if not union:
            raise ValueError("empty union of foreground samples")
        metrics.append(
            dict(
                threshold=threshold,
                reference_pixels=int(ac.sum()),
                render_pixels=int(bc.sum()),
                intersection_over_union=float((ac & bc).sum() / union),
            )
        )
    return dict(
        sheet_size=list(sheet.shape[1::-1]),
        render_size=[w, h],
        roi=rect,
        optical_center=center,
        orthographic_span=span,
        background_rgb=[bg1, bg2],
        results=metrics,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sheet", type=Path)
    parser.add_argument("render", type=Path)
    parser.add_argument("--rect", type=int, nargs=4, default=(1750, 245, 3130, 2125))
    parser.add_argument("--center", type=float, nargs=2, default=(2440, 1185))
    parser.add_argument("--span", type=float, default=2000)
    args = parser.parse_args()
    reference, sha1 = read(args.sheet)
    actual, sha2 = read(args.render)
    report = compare(reference, actual, args.rect, args.center, args.span)
    report.update(sheet_sha256=sha1, render_sha256=sha2)
    print(json.dumps(report, indent=2, allow_nan=False))
