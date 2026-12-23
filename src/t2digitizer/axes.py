"""Automatic axis-box detection and pixel <-> data coordinate conversion.

Long segments are paired locally to find left and bottom axes. A manual
``--box`` override is available in the CLI when detection fails.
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
    x_scale: str = "log"  # "log" or "linear"
    y_scale: str = "linear"  # "log" or "linear"

    def validate(self) -> None:
        if not all(map(math.isfinite, [self.xmin, self.xmax, self.ymin, self.ymax])):
            raise ValueError("axis limits must be finite")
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
        return {"left": self.left, "top": self.top, "right": self.right, "bottom": self.bottom}


def detect_plot_box(rgb: np.ndarray, dark_thresh: int = 185, min_frac: float = 0.15) -> PlotBox:
    """Single-panel API. Multiple panels must not be silently merged."""
    from .frames import detect_plot_boxes

    boxes = detect_plot_boxes(rgb, dark_thresh, min_frac)
    if len(boxes) != 1:
        raise ValueError(f"{len(boxes)} panels found. Use detect_plot_boxes or the batch CLI.")
    return boxes[0]


def _frac_to_value(frac: float, vmin: float, vmax: float, scale: str) -> float:
    if scale == "log":
        return 10 ** (math.log10(vmin) + frac * (math.log10(vmax) - math.log10(vmin)))
    return vmin + frac * (vmax - vmin)


def pixel_to_data(col: float, row: float, box: PlotBox, cfg: AxisConfig) -> tuple[float, float]:
    """Convert a pixel position inside the frame to data coordinates."""
    fx = (col - box.left) / box.width
    fy = (box.bottom - row) / box.height  # image rows grow downwards
    x = _frac_to_value(fx, cfg.xmin, cfg.xmax, cfg.x_scale)
    y = _frac_to_value(fy, cfg.ymin, cfg.ymax, cfg.y_scale)
    return x, y


def data_to_pixel(x: float, y: float, box: PlotBox, cfg: AxisConfig) -> tuple[float, float]:
    """Inverse of :func:`pixel_to_data` (used for the overlay check)."""

    def frac(v: float, vmin: float, vmax: float, scale: str) -> float:
        if scale == "log":
            return (math.log10(v) - math.log10(vmin)) / (math.log10(vmax) - math.log10(vmin))
        return (v - vmin) / (vmax - vmin)

    col = box.left + frac(x, cfg.xmin, cfg.xmax, cfg.x_scale) * box.width
    row = box.bottom - frac(y, cfg.ymin, cfg.ymax, cfg.y_scale) * box.height
    return col, row
