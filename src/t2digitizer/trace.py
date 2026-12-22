"""Colour-based curve tracing inside the detected plot frame.

Two series are extracted by colour: black (``baseline``) and red
(``post_process``).  Each image column is scanned for mask pixels; when a
column contains several candidate runs (curve + legend stroke, gridline
remnant, ...), the run closest to the previous column's position wins,
which keeps the trace continuous and ignores legend samples.

Every sampled point carries a status flag:
``ok``, ``missing_interpolated``, ``overlap`` (the other colour covers
this curve here) or ``near_baseline`` (value within 2% of full scale).
"""
from __future__ import annotations

import numpy as np

from .axes import AxisConfig, PlotBox, pixel_to_data

# status labels
OK = "ok"
MISSING = "missing_interpolated"
OVERLAP = "overlap"
NEAR_BASELINE = "near_baseline"


def black_mask(rgb: np.ndarray) -> np.ndarray:
    return (rgb[:, :, 0] < 80) & (rgb[:, :, 1] < 80) & (rgb[:, :, 2] < 80)


def red_mask(rgb: np.ndarray) -> np.ndarray:
    r = rgb[:, :, 0].astype(int)
    g = rgb[:, :, 1].astype(int)
    b = rgb[:, :, 2].astype(int)
    return (r > 150) & (g < 110) & (b < 110) & ((r - g) > 80)


def _run_centres(col_mask: np.ndarray) -> list[float]:
    """Centre row of each contiguous run of True pixels in a column."""
    idx = np.flatnonzero(col_mask)
    if len(idx) == 0:
        return []
    centres, start, prev = [], idx[0], idx[0]
    for i in idx[1:]:
        if i > prev + 1:
            centres.append((start + prev) / 2.0)
            start = i
        prev = i
    centres.append((start + prev) / 2.0)
    return centres


def _trace_columns(mask: np.ndarray, box: PlotBox,
                   other_mask: np.ndarray) -> tuple[np.ndarray, list[str]]:
    """Trace one colour mask column by column inside the frame.

    Returns (rows, statuses) aligned with columns ``box.left..box.right``;
    rows are float pixel rows, NaN where the curve is absent.
    """
    top, bottom = box.top + 2, box.bottom - 2  # stay off the spines
    n = box.width + 1
    rows = np.full(n, np.nan)
    statuses = [OK] * n
    # T2 spectra start/end near the baseline, so seed the tracker at the
    # bottom spine.  A per-column step limit then rejects far-away
    # candidates (legend strokes/text) instead of jumping onto them when
    # the real curve merges with the bottom spine.
    prev_row = float(bottom)
    max_step = max(10.0, 0.02 * box.height)
    miss_streak = 0
    for i, col in enumerate(range(box.left, box.right + 1)):
        centres = _run_centres(mask[top:bottom + 1, col])
        centres = [c + top for c in centres]
        if not centres:
            # absent here: covered by the other curve, or simply missing
            statuses[i] = OVERLAP if other_mask[top:bottom + 1, col].any() else MISSING
            miss_streak += 1
            continue
        chosen = min(centres, key=lambda c: abs(c - prev_row))
        # tolerance grows across a gap so a steep curve can be re-acquired
        tolerance = min(max_step * (1 + miss_streak), 0.25 * box.height)
        if abs(chosen - prev_row) > tolerance:
            statuses[i] = OVERLAP if other_mask[top:bottom + 1, col].any() else MISSING
            miss_streak += 1
            continue
        rows[i] = chosen
        prev_row = chosen
        miss_streak = 0
    return rows, statuses


def _interpolate(rows: np.ndarray) -> np.ndarray:
    """Linearly fill NaN gaps (edges take the nearest known value)."""
    idx = np.arange(len(rows))
    known = ~np.isnan(rows)
    if known.sum() < 2:
        raise ValueError("curve not found: fewer than 2 traced columns")
    return np.interp(idx, idx[known], rows[known])


def _median_smooth(values: np.ndarray, window: int = 5) -> np.ndarray:
    if window < 2 or len(values) < window:
        return values
    pad = window // 2
    padded = np.pad(values, pad, mode="edge")
    return np.array([np.median(padded[i:i + window])
                     for i in range(len(values))])


def extract_series(rgb: np.ndarray, box: PlotBox, cfg: AxisConfig,
                   step: int = 2) -> dict:
    """Extract baseline (black) and post_process (red) series.

    Returns a dict with sampled ``x`` values and, per series, ``y`` values
    and per-point ``status`` labels.  Values are digitized approximations.
    """
    masks = {"baseline": black_mask(rgb), "post_process": red_mask(rgb)}
    traced = {}
    for name, mask in masks.items():
        other = masks["post_process" if name == "baseline" else "baseline"]
        rows, statuses = _trace_columns(mask, box, other)
        traced[name] = (rows, statuses)

    cols = np.arange(box.left, box.right + 1)
    sample = np.arange(0, len(cols), step)
    if sample[-1] != len(cols) - 1:
        sample = np.append(sample, len(cols) - 1)

    result: dict = {"x": [], "baseline": {"y": [], "status": []},
                    "post_process": {"y": [], "status": []}}
    filled = {name: _median_smooth(_interpolate(rows))
              for name, (rows, _) in traced.items()}
    near = cfg.ymin + 0.02 * (cfg.ymax - cfg.ymin)
    for i in sample:
        x, _ = pixel_to_data(cols[i], box.bottom, box, cfg)
        result["x"].append(x)
        for name in ("baseline", "post_process"):
            _, y = pixel_to_data(cols[i], filled[name][i], box, cfg)
            status = traced[name][1][i]
            if status == OK and y <= near:
                status = NEAR_BASELINE
            result[name]["y"].append(max(y, cfg.ymin) if cfg.y_scale == "linear" else y)
            result[name]["status"].append(status)
    result["x"] = np.asarray(result["x"], dtype=float)
    for name in ("baseline", "post_process"):
        result[name]["y"] = np.asarray(result[name]["y"], dtype=float)
    return result
