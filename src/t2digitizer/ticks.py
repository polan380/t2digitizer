"""Small offline recognizer for printed numeric y ticks and powers of ten.

This is deliberately a consensus reader, not a general OCR engine. A template
match in isolation must never choose an axis scale.
"""

from __future__ import annotations

import os
from functools import lru_cache
from itertools import combinations
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .frames import runs


def _shape(grey):
    ink = np.uint8(255 - grey)
    ys, xs = np.where(ink > 52)
    if not len(xs):
        return None
    obj = ink[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    a = np.asarray(Image.fromarray(obj).resize((12, 18), Image.Resampling.BILINEAR), float)
    return (a.ravel() / max(np.linalg.norm(a), 1), obj.shape[1] / obj.shape[0])


@lru_cache(1)
def _templates():
    fonts = [
        "DejaVuSans.ttf",
        "DejaVuSerif.ttf",
        "times.ttf",
        "arial.ttf",
        "LiberationSerif-Regular.ttf",
    ]
    for base in [
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
        Path("/usr/share/fonts/truetype/dejavu"),
    ]:
        fonts.extend(str(base / f) for f in fonts[:4] if (base / f).is_file())
    samples, digits, ratios = [], [], []
    used = set()
    for name in fonts:
        try:
            path = ImageFont.truetype(name, 13).path
        except OSError:
            continue
        if path in used:
            continue
        used.add(path)
        for size in (8, 10, 12, 13, 14, 16, 20, 26, 36):
            font = ImageFont.truetype(name, size)
            for n in range(10):
                canvas = Image.new("L", (55, 60), 255)
                ImageDraw.Draw(canvas).text((2, 1), str(n), font=font, fill=0)
                a, ratio = _shape(np.asarray(canvas))
                samples.append(a)
                digits.append(n)
                ratios.append(ratio)
    return np.asarray(samples), np.asarray(digits), np.asarray(ratios)


def _digit(grey):
    letters, nums, aspect = _templates()
    shape = _shape(grey)
    if shape is None or not len(nums):
        return None
    a, ratio = shape
    if ratio < 0.395:
        return 1
    dist = (letters * a).sum(1) - 0.16 * abs(aspect - ratio)
    j = np.argmax(dist)
    return int(nums[j]) if dist[j] > 0.65 else None


def _numeric(crop):
    mask = crop < 205
    chars = list(runs(mask.any(0)))
    val = ""
    for a, b in chars:
        ys = np.flatnonzero(mask[:, a : b + 1].any(1))
        if ys[-1] - ys[0] + 1 < 0.43 * len(mask):
            if ys[0] < 0.5 * len(mask) or "." in val:
                return None
            val += "."
            continue
        digit = _digit(crop[:, a : b + 1])
        if digit is None:
            return None
        val += str(digit)
    if not val or val == "." or len(val) > 7 or val.endswith("."):
        return None
    return float(val)


def _linear_y(g, b):
    h = b.height
    margin = max(10, int(0.04 * h))
    y0 = max(0, b.top - margin)
    x1 = b.left - max(2, round(0.015 * h))
    x0 = max(0, x1 - max(24, round(0.076 * h)))
    if x1 - x0 < 4:
        return [], None
    strip = g[y0 : b.bottom + margin + 1, x0:x1]
    mask = strip < 195
    out = []
    for a, z in runs(mask.any(1)):
        if z - a < 4 or z - a > max(12, 0.06 * h):
            continue
        cols = list(runs(mask[a : z + 1].any(0), max(3, round((z - a) * 0.45))))
        if not cols:
            continue
        u, v = cols[-1]
        if x1 - v - x0 > max(10, 0.036 * h):
            continue
        y = (a + z) / 2 + y0
        if not b.top - 0.018 * h <= y <= b.bottom + 0.018 * h:
            continue
        value = _numeric(strip[a : z + 1, u : v + 1])
        if value is not None:
            out.append([float(y), value])
    # Anchor at zero only when the bottom tick was actually read as 0.
    bottom = [y for y, k in out if k == 0 and abs(y - b.bottom) < max(3, 0.01 * h)]
    if not bottom or len(out) < 4:
        return out, None
    y0 = bottom[-1]
    estimates = np.array([k * h / (y0 - y) for y, k in out if k > 0 and y0 - y > 0.08 * h])
    if len(estimates) < 3:
        return out, None
    best = max((estimates[abs(estimates - y) <= 0.027 * y] for y in estimates), key=len)
    if len(best) < max(3, 0.60 * len(estimates)):
        return out, None
    m = np.median(best)
    # Require high-span support; infer the integer tick count from pixel spacing.
    good = sorted((y, k) for y, k in out if abs(k - m * (y0 - y) / h) < 0.021 * m)
    if not good or y0 - good[0][0] < 0.57 * h:
        return out, None
    interval = np.diff([v for _, v in good]) * (-1)
    if not len(interval) or min(interval) <= 0:
        return out, None
    step = min(interval)
    top = round(float(m / step)) * step
    # A final full tick can lie below the physical top of an open axis.
    # Allow a fractional step only with four points on the same line.
    if abs(top - m) > 0.023 * m and len(good) >= 4:
        top = round(float(10 * m / step)) * step / 10
    if abs(top - m) > 0.012 * m:
        return out, None
    return out, round(float(top), 10)


def _log_x(g, b):
    pad = max(14, int(b.width * 0.037))
    x0 = max(0, b.left - pad)
    y0 = b.bottom + max(3, int(b.height * 0.012))
    region = g[y0 : b.bottom + max(24, round(0.099 * b.height)), x0 : b.right + pad + 1]
    clusters = []
    for a, z in runs((region < 195).any(1)):
        if z - a < 5:
            continue
        band = region[a : z + 1]
        h = len(band)
        ink = band < 211
        letters = list(runs(ink.any(0), max(3, round(0.54 * h))))
        if len(letters) < 3:
            continue
        centers = []
        for u, v in letters:
            if not 0.95 * h < v - u + 1 < 3.5 * h:
                continue
            patch = band[:, u : v + 1]
            chars = list(runs((patch < 210).any(0)))
            if len(chars) < 3:
                continue
            i, j = chars[0]
            m, n = chars[1]
            if _digit(patch[:, i : j + 1]) != 1 or _digit(patch[:, m : n + 1]) != 0:
                continue
            exp = patch[:, n + 1 :]
            pos = np.where(exp < 220)
            if not len(pos[0]) or max(pos[0]) >= h * 0.76:
                continue
            marks = list(runs((exp < 224).any(0)))
            if not marks:
                continue
            neg = False
            if len(marks) > 1:
                start, end = marks[0]
                minus = exp[:, start : end + 1]
                neg = end - start + 1 >= 0.2 * h and (minus < 226).any(1).sum() < h * 0.29
            start, end = marks[-1]
            digit = _digit(exp[:, start : end + 1])
            if digit is None:
                continue
            centers.append([x0 + (u + v) / 2, -digit if neg else digit])
        if len(centers) > len(clusters):
            clusters = centers
    best, scale = 0, None
    for (a, u), (z, v) in combinations(clusters, 2):
        if v <= u or z - a < b.width * 0.24:
            continue
        span = int(round((v - u) * b.width / (z - a)))
        if not 1 <= span <= 14:
            continue
        left = int(round(u - span * (a - b.left) / b.width))
        votes = sum(abs(left + span * (x - b.left) / b.width - y) < 0.085 for x, y in clusters)
        if votes > best and votes >= max(3, len(clusters) * 0.65):
            best, scale = votes, [10.0**left, 10.0 ** (left + span)]
    return clusters, scale


def read_ticks(rgb, box):
    grey = rgb[:, :, :3].max(2)
    yt, ymax = _linear_y(grey, box)
    xt, limits = _log_x(grey, box)
    return dict(y_ticks=yt, ymax=ymax, x_powers=xt, x_limits=limits)
