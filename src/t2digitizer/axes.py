"""Automatic axis-box detection and pixel <-> data coordinate conversion.

No manual calibration clicks: the plot frame is found by row/column
projection of dark pixels (the spines are the longest straight dark lines
in a typical scientific figure).  A manual ``--box`` override is available
in the CLI for figures where detection fails.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass
class AxisConfig:
    xmin: float = 0.1
    xmax: float = 10000.0
    ymin: float = 0.0
    ymax: float = 240.0
    x_scale: str = "log"      # "log" or "linear"
    y_scale: str = "linear"   # "log" or "linear"

    def validate(self) -> None:
        if self.x_scale not in ("log", "linear"):
            raise ValueError(f"x_scale must be 'log' or 'linear', got {self.x_scale!r}")
        if self.y_scale not in ("log", "linear"):
            raise ValueError(f"y_scale must be 'log' or 'linear', got {self.y_scale!r}")
        if self.xmax <= self.xmin or self.ymax <= self.ymin:
            raise ValueError("axis max must be greater than axis min")
        if self.x_scale == "log" and self.xmin <= 0:
            raise ValueError("log x axis requires xmin > 0")
        if self.y_scale == "log" and self.ymin <= 0:
            raise ValueError("log y axis requires ymin > 0")


@dataclass
class PlotBox:
    """Pixel coordinates of the axes frame (inclusive spine positions)."""
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def as_dict(self) -> dict:
        return {"left": self.left, "top": self.top,
                "right": self.right, "bottom": self.bottom}


def detect_plot_box(rgb: np.ndarray, dark_thresh: int = 80,
                    min_frac: float = 0.35) -> PlotBox:
    """Find the axes frame by projecting dark pixels onto rows/columns.

    Horizontal spines produce rows with dark pixels spanning most of the
    image width; vertical spines produce columns spanning most of the
    height.  Tick labels, legends and curves are far shorter, so a
    35%-of-dimension threshold isolates the frame.
    """
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        raise ValueError("expected an HxWx3 RGB array")
    dark = (rgb[:, :, 0] < dark_thresh) & (rgb[:, :, 1] < dark_thresh) \
        & (rgb[:, :, 2] < dark_thresh)
    h, w = dark.shape
    row_counts = dark.sum(axis=1)
    col_counts = dark.sum(axis=0)
    rows = np.flatnonzero(row_counts > min_frac * w)
    cols = np.flatnonzero(col_counts > min_frac * h)
    if len(rows) < 2 or len(cols) < 2:
        raise ValueError(
            "could not auto-detect the axes frame "
            f"(candidate rows={len(rows)}, cols={len(cols)}); "
            "pass --box left,top,right,bottom manually")
    box = PlotBox(left=int(cols.min()), top=int(rows.min()),
                  right=int(cols.max()), bottom=int(rows.max()))
    if box.width < 50 or box.height < 50:
        raise ValueError(f"detected plot box is implausibly small: {box}")
    return box


def _frac_to_value(frac: float, vmin: float, vmax: float, scale: str) -> float:
    if scale == "log":
        return 10 ** (math.log10(vmin) + frac * (math.log10(vmax) - math.log10(vmin)))
    return vmin + frac * (vmax - vmin)


def pixel_to_data(col: float, row: float, box: PlotBox,
                  cfg: AxisConfig) -> tuple[float, float]:
    """Convert a pixel position inside the frame to data coordinates."""
    fx = (col - box.left) / box.width
    fy = (box.bottom - row) / box.height  # image rows grow downwards
    x = _frac_to_value(fx, cfg.xmin, cfg.xmax, cfg.x_scale)
    y = _frac_to_value(fy, cfg.ymin, cfg.ymax, cfg.y_scale)
    return x, y


def data_to_pixel(x: float, y: float, box: PlotBox,
                  cfg: AxisConfig) -> tuple[float, float]:
    """Inverse of :func:`pixel_to_data` (used for the overlay check)."""
    def frac(v: float, vmin: float, vmax: float, scale: str) -> float:
        if scale == "log":
            return (math.log10(v) - math.log10(vmin)) / (math.log10(vmax) - math.log10(vmin))
        return (v - vmin) / (vmax - vmin)

    col = box.left + frac(x, cfg.xmin, cfg.xmax, cfg.x_scale) * box.width
    row = box.bottom - frac(y, cfg.ymin, cfg.ymax, cfg.y_scale) * box.height
    return col, row
