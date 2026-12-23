"""Command-line entry points. "extract" accepts one file including multi-panel figures."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .axes import PlotBox
from .batch import Options, run_batch
from .batch import extract_image as extract_image


def numbers(text):
    return tuple(float(x.strip()) for x in text.replace("，", ",").split(",") if x.strip())


def parse_box(spec):
    parts = [int(v.strip()) for v in spec.replace("，", ",").split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("expected left,top,right,bottom")
    return PlotBox(*parts)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="t2d", description="Offline T2 spectrum digitization")
    modes = parser.add_subparsers(dest="command", required=True)
    modes.add_parser("gui", help="Open the desktop window")
    for name in ("extract", "batch"):
        cmd = modes.add_parser(name)
        cmd.add_argument("images", nargs=1 if name == "extract" else "+", type=Path)
        cmd.add_argument("-o", "--out", type=Path, default=Path("out"))
        cmd.add_argument(
            "--box",
            type=parse_box,
            action="append",
            help="left,top,right,bottom (repeat per panel)",
        )
        cmd.add_argument("--xmin", type=float)
        cmd.add_argument("--xmax", type=float)
        cmd.add_argument("--ymin", type=float, default=0.0)
        cmd.add_argument(
            "--ymax", type=numbers, default=(), help="one upper limit or a list such as 240,160"
        )
        cmd.add_argument("--x-scale", choices=["log", "linear"], default="log")
        cmd.add_argument("--y-scale", choices=["log", "linear"], default="linear")
        cmd.add_argument("--step", type=int, default=1, help="pixel sampling interval")
        cmd.add_argument(
            "--cuts", type=numbers, default=(5.0, 10.0, 100.0), help="time boundaries (ms)"
        )
        cmd.add_argument(
            "--strict",
            action="store_true",
            help="never infer a hidden segment from the other trace",
        )
    args = parser.parse_args(argv)
    if args.command == "gui":
        from .gui import launch

        launch()
        return 0
    try:
        params = vars(args).copy()
        for key in ["command", "images", "out", "box"]:
            del params[key]
        opts = Options(boxes=tuple(args.box or []), **params)
        root, results = run_batch(args.images, args.out, opts)
    except (OSError, ValueError) as err:
        print(str(err), file=sys.stderr)
        return 1
    payload = results[0] if len(results) == 1 else dict(panels=results)
    print(
        json.dumps(dict(output=str(root), **payload), ensure_ascii=False, allow_nan=False, indent=2)
    )
    if any(s["qc"] in ("failed", "calibration", "incomplete") for s in results):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
