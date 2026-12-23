"""Numerical checks and exports. Unresolved data remain gaps, including in plots."""

from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .axes import AxisConfig, PlotBox, data_to_pixel
from .trace import EDGE, MISSING, NAMES, OVERLAP, UNKNOWN

APPROX_NOTE = (
    "approx_digitized: digitized image estimates, not instrument values. "
    "Area decrease is not a measured recovery factor."
)
COLORS = ((0, 144, 183), (191, 29, 163))
ESTIMATE = (216, 118, 0)


def curve_area(x, y, x_scale):
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if x_scale not in ("log", "linear") or x.shape != y.shape or x.ndim != 1 or len(x) < 2:
        raise ValueError("invalid arrays or integration scale")
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("area withheld: unresolved or non-finite values")
    if (np.diff(x) <= 0).any() or (x_scale == "log" and x[0] <= 0):
        raise ValueError("x must increase and log axes must be positive")
    axis = np.log10(x) if x_scale == "log" else x
    return float(np.sum((y[1:] + y[:-1]) * 0.5 * np.diff(axis)))


def areas(series, scale, cuts=(5.0, 10.0, 100.0)):
    x = series["x"]
    cuts = list(cuts)
    if any(not np.isfinite(v) or v <= 0 for v in cuts) or any(
        b <= a for a, b in zip(cuts, cuts[1:])
    ):
        raise ValueError("分界值必须为有限正数，且从小到大排列。")
    axis = np.log10(x) if scale == "log" else x
    lo, hi = float(x[0]), float(x[-1])
    edges = [lo] + [float(v) for v in cuts if lo < v < hi] + [hi]

    def measure(name, a, b):
        s, e = np.log10([a, b]) if scale == "log" else (a, b)
        cols = np.r_[s, axis[(axis > s) & (axis < e)], e]
        y = np.interp(cols, axis, series[name]["y"])
        if not np.isfinite(y).all():
            return None
        return curve_area(cols, y, "linear")

    def pair(a, b):
        return [measure(k, a, b) for k in NAMES]

    base, post = pair(lo, hi)
    ratio = post / base if base is not None and base > 0 and post is not None else None
    regions = []
    for a, b in zip(edges, edges[1:]):
        sa, sb = pair(a, b)
        delta = sa - sb if sa is not None and sb is not None else None
        # A cut may split an estimated interval. Use the two nodes bracketing
        # each cut, even for bins narrower than one sampled step.
        first = max(0, int(np.searchsorted(x, a, side="right")) - 1)
        stop = min(len(x), int(np.searchsorted(x, b, side="left")) + 1)
        kinds = {t for k in NAMES for t in series[k].get("status", [])[first:stop]}
        warning = "缺失待核" if delta is None else ("含重合估计" if OVERLAP in kinds else "")
        regions.append(
            dict(
                quality=warning,
                start_ms=a,
                end_ms=b,
                initial=sa,
                final=sb,
                delta=delta,
                local_pct=100 * delta / sa if sa and delta is not None else None,
                contribution_pp=100 * delta / base if base and delta is not None else None,
            )
        )
    change = (1 - ratio) * 100 if ratio is not None else None
    if change is not None:
        if not np.isclose(sum(r["contribution_pp"] for r in regions), change, atol=1e-7):
            raise ValueError("分区贡献与全谱不闭合")
    return dict(
        area_baseline=base,
        area_post_process=post,
        area_ratio_post_over_baseline=ratio,
        decrease_pct=change,
        regions=regions,
    )


def draw_overlay(
    rgb: np.ndarray, series: dict, box: PlotBox, cfg: AxisConfig, out_path: str | Path, *, crop=None
) -> Path:
    """Keep missing spans blank. Draw estimates with an amber dashed line."""
    img = Image.fromarray(rgb).convert("RGB")
    draw = ImageDraw.Draw(img)
    width = max(1, round(box.width / 500))
    estimates = []
    for name, color in zip(NAMES, COLORS):
        prev = None
        for j, (x, y, status) in enumerate(
            zip(series["x"], series[name]["y"], series[name]["status"])
        ):
            if not np.isfinite(y):
                prev = None
                continue
            pt = data_to_pixel(float(x), float(y), box, cfg)
            if prev is not None:
                p, old = prev
                if status in [OVERLAP, MISSING] or old in [OVERLAP, MISSING]:
                    if j % 5 < 3:
                        estimates.append((p, pt))
                elif old != EDGE and status != EDGE:
                    draw.line([p, pt], fill=color, width=width + 1)
                elif j % 6 < 2:
                    draw.line([p, pt], fill=color, width=width)
            prev = pt, status
    for p, q in estimates:
        draw.line([p, q], fill=ESTIMATE, width=width + 2)
    if crop:
        img = img.crop(crop)
    path = Path(out_path)
    img.save(path)
    return path


def write_results(series, box, cfg, out_dir, *, cuts=(5.0, 10.0, 100.0), metadata=None):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    x = series["x"]
    with (out_dir / "extracted.csv").open("w", newline="", encoding="utf-8") as fh:
        fh.write(f"# {APPROX_NOTE}\n")
        writer = csv.writer(fh)
        writer.writerow(
            [
                "x_ms",
                "baseline_y",
                "baseline_status",
                "post_process_y",
                "post_process_status",
                "approx_digitized",
            ]
        )
        for i, v in enumerate(x):
            row = [float(v)]
            for k in NAMES:
                y = series[k]["y"][i]
                row.extend([float(y) if np.isfinite(y) else "", series[k]["status"][i]])
            writer.writerow(row + ["true"])
    stats = areas(series, cfg.x_scale, cuts)
    counts = {k: dict(Counter(series[k]["status"])) for k in NAMES}
    flags = []
    if any(UNKNOWN in counts[k] for k in NAMES):
        flags.append("存在未判定的缺口，全谱减少比例留空")
    if any(OVERLAP in counts[k] for k in NAMES):
        flags.append("含重合轨迹估计，请复核峰顶")
    if stats["decrease_pct"] is not None and stats["decrease_pct"] < 0:
        flags.append("结束面积大于初始面积，请核对曲线身份与标定")
    if stats["area_baseline"] == 0:
        flags.append("初始面积为零，比例未定义")
    status = "incomplete" if stats["decrease_pct"] is None else ("review" if flags else "digitized")
    summary = dict(
        approx_digitized=True,
        note=APPROX_NOTE,
        plot_box_px=box.as_dict(),
        axis=asdict(cfg),
        n_points=len(x),
        **stats,
        status_counts=counts,
        pixel_counts={k: series[k]["raw_counts"] for k in NAMES},
        spans={k: series[k]["spans"] for k in NAMES},
        qc=status,
        warnings=flags,
        legend_in_roi=series["legend"],
        grid_stripes=series["n_grid_lines"],
        **(metadata or {}),
    )
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )
    return summary
