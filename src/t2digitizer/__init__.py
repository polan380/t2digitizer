"""Offline T2 curve digitization. Values are approximate and carry provenance flags."""

from .axes import AxisConfig, PlotBox, detect_plot_box
from .batch import Options, extract_image, run_batch
from .frames import detect_plot_boxes
from .ticks import read_ticks
from .trace import extract_series

__version__ = "0.2.0"
__all__ = [
    "AxisConfig",
    "PlotBox",
    "detect_plot_box",
    "detect_plot_boxes",
    "extract_image",
    "extract_series",
    "read_ticks",
    "Options",
    "run_batch",
    "__version__",
]
