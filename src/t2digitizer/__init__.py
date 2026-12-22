"""t2digitizer: auto-extract NMR T2 spectrum curves from figure images.

Automatic axis-frame detection + colour tracing, no manual point-by-point
calibration.  Extracted values are digitized approximations.
"""
from .axes import AxisConfig, PlotBox, detect_plot_box
from .cli import extract_image
from .trace import extract_series

__version__ = "0.1.0"
__all__ = ["AxisConfig", "PlotBox", "detect_plot_box",
           "extract_image", "extract_series", "__version__"]
