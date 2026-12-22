"""Command line interface: one command extracts a T2 spectrum figure.

    t2d extract figure.png -o out/

Axis limits default to a typical T2 spectrum (x: 0.1-10000 ms, log;
y: 0-240, linear) and can be overridden; ``--box`` is the manual
fallback when automatic frame detection fails.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from .axes import AxisConfig, PlotBox, detect_plot_box
from .trace import extract_series
from .verify import draw_overlay, write_results


def extract_image(image_path: str | Path, out_dir: str | Path,
                  cfg: AxisConfig | None = None,
                  box: PlotBox | None = None) -> dict:
    """Run the full pipeline on one figure; returns the summary dict."""
    cfg = cfg or AxisConfig()
    cfg.validate()
    rgb = np.asarray(Image.open(image_path).convert("RGB"))
    box = box or detect_plot_box(rgb)
    series = extract_series(rgb, box, cfg)
    out_dir = Path(out_dir)
    summary = write_results(series, box, cfg, out_dir)
    draw_overlay(rgb, series, box, cfg, out_dir / "overlay.png")
    return summary


def _parse_box(text: str) -> PlotBox:
    parts = [int(p) for p in text.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("--box expects left,top,right,bottom")
    return PlotBox(left=parts[0], top=parts[1], right=parts[2], bottom=parts[3])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="t2d",
        description="Auto-extract T2 spectrum curves from a figure image "
                    "(no manual axis calibration).")
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("extract", help="extract curves from one figure")
    ex.add_argument("image", help="figure image (PNG/JPG)")
    ex.add_argument("-o", "--out", default="out",
                    help="output directory (default: out)")
    ex.add_argument("--xmin", type=float, default=0.1)
    ex.add_argument("--xmax", type=float, default=10000.0)
    ex.add_argument("--ymin", type=float, default=0.0)
    ex.add_argument("--ymax", type=float, default=240.0)
    ex.add_argument("--x-scale", choices=["log", "linear"], default="log")
    ex.add_argument("--y-scale", choices=["log", "linear"], default="linear")
    ex.add_argument("--box", type=_parse_box, default=None,
                    help="manual plot frame left,top,right,bottom in pixels "
                         "(fallback if auto-detection fails)")
    args = parser.parse_args(argv)

    cfg = AxisConfig(xmin=args.xmin, xmax=args.xmax,
                     ymin=args.ymin, ymax=args.ymax,
                     x_scale=args.x_scale, y_scale=args.y_scale)
    try:
        summary = extract_image(args.image, args.out, cfg=cfg, box=args.box)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"wrote {args.out}/extracted.csv, {args.out}/overlay.png, "
          f"{args.out}/summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
