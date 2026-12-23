"""Find L-shaped pairs of spines, including separate panels and open axes."""

from __future__ import annotations

import numpy as np

from .axes import PlotBox


def runs(row, gap=0):
    idx = np.flatnonzero(row)
    if idx.size:
        for block in np.split(idx, np.flatnonzero(np.diff(idx) > gap + 1) + 1):
            yield int(block[0]), int(block[-1])


def _lines(mask, minlen, gap):
    # Trace locally, never join the axes of panels that share a baseline.
    out = []
    for pos in np.flatnonzero(mask.sum(1) >= minlen * 0.75):
        for a, b in runs(mask[pos], gap):
            if b - a >= minlen and mask[pos, a : b + 1].mean() >= 0.78:
                out.append((int(pos), a, b))
    return out


def check_box(box, shape):
    h, w = shape[:2]
    if not (
        0 <= box.left < box.right < w
        and 0 <= box.top < box.bottom < h
        and box.width >= 32
        and box.height >= 32
    ):
        raise ValueError(f"Invalid plot box for {w}x{h}: {box}")


def detect_plot_boxes(rgb: np.ndarray, dark_thresh=185, min_frac=0.15):
    """Return axis coordinates in the input pixel grid, ordered by row then x."""
    if rgb.ndim != 3 or rgb.shape[-1] < 3:
        raise ValueError("expected an HxWx3 RGB array")
    h, w = rgb.shape[:2]
    hi, lo = rgb[:, :, :3].max(2), rgb[:, :, :3].min(2)
    neutral = (hi < dark_thresh) & (hi - lo < 55)
    verticals = _lines(neutral.T, max(48, h * min_frac), 1)
    horizontals = _lines(lo < max(188, dark_thresh), max(55, w * min_frac), 2)
    candidates = []
    for x, top, end in verticals:
        for y, start, right in horizontals:
            if abs(x - start) > max(5, 0.032 * (right - start)) or abs(end - y) > max(
                5, 0.042 * (end - top)
            ):
                continue
            if neutral[y, x:right].sum() < 0.15 * (right - x):
                continue
            # A closed axis has tick marks protruding beyond the frame. Locate
            # the actual right/top spine instead of taking protruding ends.
            rv = [
                xx
                for xx, a, b in verticals
                if abs(xx - right) < max(5, (right - x) * 0.032)
                and abs(a - top) < 0.05 * (y - top)
                and abs(b - y) < 0.05 * (y - top)
            ]
            if rv:
                right = round(np.median(rv))
            tt = [
                yy
                for yy, a, b in horizontals
                if abs(yy - top) < max(4, 0.03 * (y - top))
                and abs(a - x) < 0.04 * (right - x)
                and abs(b - right) < 0.04 * (right - x)
            ]
            if tt:
                top2 = round(np.median(tt))
            else:
                top2 = top
            # Prefer the darkest long neutral line for a multi-pixel spine.
            score = np.mean(255.0 - hi[top2:y, x]) + np.mean(255.0 - lo[y, x:right])
            if right - x > 40 and y - top2 > 40:
                candidates.append((PlotBox(x, top2, right, y), score))
    boxes = []
    for b, score in sorted(candidates, key=lambda c: -c[1]):
        if any(
            abs(b.left - k.left) < 0.045 * k.width and abs(b.bottom - k.bottom) < 0.045 * k.height
            for k in boxes
        ):
            continue
        boxes.append(b)
    # Suppress legend rectangles wholly inside a larger graph.
    boxes = [
        b
        for b in boxes
        if not any(
            k is not b
            and k.left <= b.left
            and k.top <= b.top
            and k.right >= b.right
            and k.bottom >= b.bottom
            for k in boxes
        )
    ]
    if not boxes:
        raise ValueError("没有找到坐标轴，请给出左、上、右、下四个边界像素。")
    result = []
    while boxes:
        first = min(boxes, key=lambda b: b.top)
        row = [b for b in boxes if abs(b.top - first.top) < 0.28 * min(first.height, b.height)]
        result.extend(sorted(row, key=lambda b: b.left))
        boxes = [b for b in boxes if b not in row]
    return result
