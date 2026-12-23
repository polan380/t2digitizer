"""Shared desktop and CLI entry point. No network or input mutation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .axes import AxisConfig, PlotBox
from .frames import check_box, detect_plot_boxes
from .plot import write_plot
from .ticks import read_ticks
from .trace import extract_series
from .verify import draw_overlay, write_results

EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
QC = {
    "digitized": "读图估算",
    "incomplete": "缺口待核",
    "review": "需复核",
    "calibration": "待校准",
    "failed": "未提取",
}


@dataclass
class Options:
    xmin: float | None = None
    xmax: float | None = None
    ymax: tuple[float, ...] = ()
    ymin: float = 0.0
    x_scale: str = "log"
    y_scale: str = "linear"
    step: int = 1
    strict: bool = False
    cuts: tuple[float, ...] = (5.0, 10.0, 100.0)
    boxes: tuple[PlotBox, ...] = ()

    def validate(self):
        import math

        if (self.xmin is None) != (self.xmax is None):
            raise ValueError("请同时填写横轴下限和上限。")
        if not (1 <= self.step <= 100):
            raise ValueError("像素间隔应在 1 至 100 之间。")
        if self.x_scale == "linear" and self.xmin is None:
            raise ValueError("线性横轴需手动给出范围。")
        if (self.ymin != 0 or self.y_scale != "linear") and not self.ymax:
            raise ValueError("非零起点或对数纵轴需手动给出上限。")
        if any(not math.isfinite(c) or c <= 0 for c in self.cuts) or any(
            a >= b for a, b in zip(self.cuts, self.cuts[1:])
        ):
            raise ValueError("请按递增顺序输入正的分界值。")
        for v in self.ymax or (240.0,):
            AxisConfig(
                0.1 if self.xmin is None else self.xmin,
                1e4 if self.xmax is None else self.xmax,
                self.ymin,
                v,
                self.x_scale,
                self.y_scale,
            ).validate()


class CalibrationError(ValueError):
    pass


def load_rgb(path):
    with Image.open(path) as original:
        im = ImageOps.exif_transpose(original)
        if "A" in im.getbands() or "transparency" in im.info:
            im = im.convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
        return np.asarray(im.convert("RGB"))


def calibration(rgb, b, index, n, opts):
    auto_x = opts.xmin is None
    auto_y = not opts.ymax
    tokens = read_ticks(rgb, b) if auto_x or auto_y else {}
    xs = tokens.get("x_limits") if auto_x else [opts.xmin, opts.xmax]
    if len(opts.ymax) not in (0, 1, n):
        raise CalibrationError(f"检测到 {n} 幅图。纵轴上限请给一个通用值或逐幅指定。")
    ytop = tokens.get("ymax") if auto_y else opts.ymax[index if len(opts.ymax) > 1 else 0]
    if xs is None or ytop is None:
        missing = ("横轴范围 " if xs is None else "") + ("纵轴上限" if ytop is None else "")
        raise CalibrationError(f"{missing.strip()}无法可靠识别，请按原图补充。")
    cfg = AxisConfig(*xs, opts.ymin, ytop, opts.x_scale, opts.y_scale)
    cfg.validate()
    return cfg, dict(
        x_source="ticks" if auto_x else "manual",
        y_source="ticks" if auto_y else "manual",
        candidates=tokens,
    )


def panel_crop(rgb, b):
    pad_x = max(16, round(0.135 * b.width))
    pad_y = max(24, round(0.161 * b.height))
    return (
        max(0, b.left - pad_x),
        max(0, b.top - pad_y // 2),
        min(rgb.shape[1], b.right + 1 + pad_x // 2),
        min(rgb.shape[0], b.bottom + 1 + pad_y),
    )


def one_panel(rgb, box, cfg, target, opts, meta):
    data = extract_series(rgb, box, cfg, step=opts.step, allow_overlap=not opts.strict)
    summary = write_results(data, box, cfg, target, cuts=opts.cuts, metadata=meta)
    crop = tuple(meta["crop"]) if "crop" in meta else None
    draw_overlay(rgb, data, box, cfg, target / "overlay.png", crop=crop)
    write_plot(data, cfg, target / "redrawn.svg")
    return summary, data


def extract_image(
    image_path, out_dir, cfg=None, box=None, *, strict=False, step=1, cuts=(5.0, 10.0, 100.0)
):
    """Single-panel compatibility API. Explicit calibration bypasses tick recognition."""
    rgb = load_rgb(image_path)
    if box is None:
        boxes = detect_plot_boxes(rgb)
        if len(boxes) != 1:
            raise ValueError("多分图请使用 run_batch 或 t2d extract。")
        box = boxes[0]
    check_box(box, rgb.shape)
    opts = Options(strict=strict, step=step, cuts=cuts)
    if cfg is None:
        cfg, source = calibration(rgb, box, 0, 1, opts)
    else:
        source = dict(x_source="manual", y_source="manual")
    return one_panel(
        rgb, box, cfg, Path(out_dir), opts, dict(calibration=source, strict=strict, step_px=step)
    )[0]


def collect(inputs):
    result = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            result.extend(
                sorted(f for f in p.iterdir() if f.is_file() and f.suffix.lower() in EXTENSIONS)
            )
        else:
            result.append(p)
    return list(dict.fromkeys(p.resolve() for p in result))


def fresh_dir(out):
    candidate = Path(out)
    i = 1
    while candidate.exists() and (not candidate.is_dir() or any(candidate.iterdir())):
        i += 1
        candidate = Path(out).with_name(Path(out).name + "_" + str(i))
    candidate.mkdir(parents=True, exist_ok=True)
    return candidate


def run_batch(inputs, out_dir, options=None, progress=None):
    from .export import export_batch

    opts = options or Options()
    opts.validate()
    files = collect(inputs)
    if not files:
        raise ValueError("没有找到可读的图片。")
    root = fresh_dir(out_dir)
    entries = []
    for no, p in enumerate(files, 1):
        if progress:
            progress(no, len(files), p.name)
        common = {
            "source": p.name,
            "file_index": no,
            "strict": opts.strict,
            "step_px": opts.step,
            "box_source": "manual" if opts.boxes else "detection",
        }
        try:
            rgb = load_rgb(p)
            common["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
            boxes = opts.boxes or detect_plot_boxes(rgb)
        except (OSError, ValueError, Image.DecompressionBombError) as err:
            entries.append((dict(**common, panel=0, qc="failed", warnings=[str(err)]), None))
            continue
        for ip, b in enumerate(boxes):
            folder = "." if len(files) == len(boxes) == 1 else f"{no:03d}_P{ip + 1:02d}"
            target = root / folder
            target.mkdir(exist_ok=True)
            info = dict(**common, panel=ip + 1, folder=folder)
            try:
                check_box(b, rgb.shape)
                info["crop"] = panel_crop(rgb, b)
                Image.fromarray(rgb).crop(tuple(info["crop"])).save(target / "source.png")
                cfg, info["calibration"] = calibration(rgb, b, ip, len(boxes), opts)
                entries.append(one_panel(rgb, b, cfg, target, opts, info))
            except (OSError, ValueError) as err:
                kind = "calibration" if isinstance(err, CalibrationError) else "failed"
                info.update(qc=kind, warnings=[str(err)], plot_box_px=b.as_dict())
                (target / "summary.json").write_text(
                    json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8"
                )
                entries.append((info, None))
    export_batch(root, entries)
    return root, [s for s, _ in entries]
