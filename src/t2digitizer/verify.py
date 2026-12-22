"""Verification overlay, area ratio and result export.

The overlay redraws the extracted points on top of the original figure so
a human can confirm at a glance that the automatic trace follows the
curves.  Areas are integrated against log10(x) for a log x axis (the
natural measure for T2 spectra) and against x otherwise.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .axes import AxisConfig, PlotBox, data_to_pixel

APPROX_NOTE = ("approx_digitized: values were digitized from a figure image "
               "and are approximations, not original measurement data.")


def curve_area(x: np.ndarray, y: np.ndarray, x_scale: str) -> float:
    axis = np.log10(x) if x_scale == "log" else x
    return float(np.sum((y[1:] + y[:-1]) / 2.0 * np.diff(axis)))


def draw_overlay(rgb: np.ndarray, series: dict, box: PlotBox,
                 cfg: AxisConfig, out_path: str | Path) -> Path:
    """Draw extracted baseline (cyan) and post_process (magenta) points."""
    img = Image.fromarray(rgb).convert("RGB")
    draw = ImageDraw.Draw(img)
    colours = {"baseline": (0, 180, 220), "post_process": (230, 0, 200)}
    for name, colour in colours.items():
        pts = [data_to_pixel(float(x), float(y), box, cfg)
               for x, y in zip(series["x"], series[name]["y"])]
        if len(pts) > 1:
            draw.line(pts, fill=colour, width=2)
        for col, row in pts[::10]:
            draw.ellipse([col - 3, row - 3, col + 3, row + 3],
                         outline=colour, width=2)
    out_path = Path(out_path)
    img.save(out_path)
    return out_path


def write_results(series: dict, box: PlotBox, cfg: AxisConfig,
                  out_dir: str | Path) -> dict:
    """Write extracted.csv + summary.json into ``out_dir``; return summary."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    x = series["x"]
    areas = {name: curve_area(x, series[name]["y"], cfg.x_scale)
             for name in ("baseline", "post_process")}
    ratio = areas["post_process"] / areas["baseline"] if areas["baseline"] else float("nan")

    csv_path = out_dir / "extracted.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        fh.write(f"# {APPROX_NOTE}\n")
        writer = csv.writer(fh)
        writer.writerow(["x_ms", "baseline_y", "baseline_status",
                         "post_process_y", "post_process_status",
                         "approx_digitized"])
        for i in range(len(x)):
            writer.writerow([
                f"{x[i]:.6g}",
                f"{series['baseline']['y'][i]:.4f}",
                series["baseline"]["status"][i],
                f"{series['post_process']['y'][i]:.4f}",
                series["post_process"]["status"][i],
                "true",
            ])

    summary = {
        "approx_digitized": True,
        "note": APPROX_NOTE,
        "plot_box_px": box.as_dict(),
        "axis": {"xmin": cfg.xmin, "xmax": cfg.xmax,
                 "ymin": cfg.ymin, "ymax": cfg.ymax,
                 "x_scale": cfg.x_scale, "y_scale": cfg.y_scale},
        "n_points": int(len(x)),
        "area_baseline": areas["baseline"],
        "area_post_process": areas["post_process"],
        "area_ratio_post_over_baseline": ratio,
        "status_counts": {
            name: {s: series[name]["status"].count(s)
                   for s in sorted(set(series[name]["status"]))}
            for name in ("baseline", "post_process")
        },
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary
