"""Offline regression cases. No paper images or digitized data are test fixtures."""

import json

import numpy as np
import openpyxl
import pytest
from PIL import Image, ImageDraw

from t2digitizer import (
    AxisConfig,
    Options,
    PlotBox,
    detect_plot_box,
    detect_plot_boxes,
    extract_series,
    run_batch,
)
from t2digitizer.frames import check_box
from t2digitizer.trace import OVERLAP, UNKNOWN
from t2digitizer.verify import areas, curve_area

BOX = PlotBox(38, 16, 460, 254)
CFG = AxisConfig(0.1, 10000, 0.0, 200.0)


def synthetic(share=False, gap=False, red=True, delta=0.0, frame=False):
    """Explicit smooth peaks; one colour may cover the other completely at the first peak."""
    im = Image.new("RGB", (490, 286), "white")
    draw = ImageDraw.Draw(im)
    b = BOX
    draw.line([(b.left, b.top), (b.left, b.bottom), (b.right, b.bottom)], fill="#444444")
    if frame:
        draw.line([(b.left, b.top), (b.right, b.top), (b.right, b.bottom)], fill="#444444")
    for j in range(1, 10):
        y = b.bottom - j * int(b.height / 10)
        draw.line((b.left, y, b.left + 4, y), fill="black")
    for y in range(b.top, b.bottom, 8):
        draw.line((b.left + 190, y, b.left + 190, y + 4), fill="#888888")
    draw.rectangle((b.left + 12, b.top + 10, b.left + 110, b.top + 45), outline="#888888")
    draw.line((b.left + 18, b.top + 17, b.left + 58, b.top + 17), fill="black", width=2)
    draw.line((b.left + 18, b.top + 30, b.left + 58, b.top + 30), fill="red", width=2)
    x = np.arange(b.left, b.right + 1)
    u = (x - b.left) / b.width
    a = np.exp(-0.5 * ((u - 0.31 - delta) / 0.057) ** 2)
    c = np.exp(-0.5 * ((u - 0.705 - delta) / 0.072) ** 2)
    first = 145 * a + 126 * c
    second = (145 if share else 71) * a + 78 * c
    for y, color in [(first, "black"), (second, "red")]:
        if share == "partial" and color == "red":
            y = 78 * c + 145 * a * (
                1 - 0.35 * np.clip((abs(u - 0.31 - delta) - 0.035) / 0.08, 0, 1)
            )
            second = y
        if color == "red" and not red:
            continue
        pts = list(zip(x.tolist(), np.rint(b.bottom - b.height * y / 200).astype(int).tolist()))
        draw.line(pts, fill=color, width=2)
        if color == "black" and gap:
            draw.rectangle((b.left + 105, b.top + 2, b.left + 150, b.bottom - 1), fill="white")
    return im, curve_area(u, second, "linear") / curve_area(u, first, "linear")


def read(im, allow=True):
    rgb = np.asarray(im)
    return extract_series(rgb, detect_plot_box(rgb), CFG, step=1, allow_overlap=allow)


@pytest.mark.parametrize("frame,delta", [(False, 0.0), (True, 0.0), (False, -0.05), (False, 0.045)])
def test_open_axes_legend_ticks_and_known_area(frame, delta):
    im, expected = synthetic(frame=frame, delta=delta)
    s = read(im)
    assert detect_plot_box(np.asarray(im)) == BOX
    assert s["legend"] is not None
    assert s["baseline"]["y"][0] == 0.0
    out = areas(s, "log")
    assert abs(out["area_ratio_post_over_baseline"] - expected) < 0.015
    assert sum(r["contribution_pp"] for r in out["regions"]) == pytest.approx(out["decrease_pct"])


def test_partial_sharing_needs_two_shoulders():
    im, expected = synthetic(share="partial")
    s = read(im)
    assert s["baseline"]["status"].count(OVERLAP) > 10
    assert [r["quality"] for r in areas(s, "log")["regions"]] == [
        "含重合估计",
        "含重合估计",
        "",
        "",
    ]
    assert abs(areas(s, "log")["area_ratio_post_over_baseline"] - expected) < 0.015
    strict = read(im, False)
    assert UNKNOWN in strict["baseline"]["status"]
    assert areas(strict, "log")["decrease_pct"] is None
    assert max(strict["post_process"]["y"]) > 135


@pytest.mark.parametrize("args", [dict(gap=True), dict(share=True)])
def test_unrecoverable_not_integrated(args):
    im, _ = synthetic(**args)
    s = read(im)
    assert UNKNOWN in s["baseline"]["status"]
    assert OVERLAP not in s["baseline"]["status"]
    assert areas(s, "log")["decrease_pct"] is None


def test_one_colour_cannot_create_two_curves():
    im, _ = synthetic(red=False)
    with pytest.raises(ValueError):
        read(im)


def test_row_major_panels_and_single_api(tmp_path):
    im, _ = synthetic()
    both = Image.new("RGB", (1000, 595), "white")
    for dx in (0, 500):
        for dy in (0, 300):
            both.paste(im, (dx, dy))
    boxes = detect_plot_boxes(np.asarray(both))
    assert [(v.left, v.top) for v in boxes] == [(38, 16), (538, 16), (38, 316), (538, 316)]
    with pytest.raises(ValueError):
        detect_plot_box(np.asarray(both))
    src = tmp_path / "test.png"
    both.save(src)
    out, s = run_batch(
        [src], tmp_path / "out", Options(xmin=0.1, xmax=10000, ymax=(200, 300, 150, 100))
    )
    assert [row["axis"]["ymax"] for row in s] == [200, 300, 150, 100]
    assert all((out / z["folder"] / "overlay.png").is_file() for z in s)


def test_mixed_batch_safe_exports_and_retry(tmp_path):
    img, _ = synthetic()
    im2, _ = synthetic(share="partial")
    f = tmp_path / "=spectrum.png"
    f2 = tmp_path / "p2.png"
    f3 = tmp_path / "invalid.jpg"
    img.save(f)
    im2.save(f2)
    f3.write_bytes(b"not an image")
    before = f.read_bytes()
    out, s = run_batch(
        [f, f2, f3],
        tmp_path / "out",
        Options(xmin=0.1, xmax=10000, ymax=(200.0,), strict=True, step=7),
    )
    assert f.read_bytes() == before
    assert [v["qc"] for v in s] == ["digitized", "incomplete", "failed"]
    assert json.loads((out / "batch.json").read_text(encoding="utf8"))[1]["decrease_pct"] is None
    assert "NaN" not in (out / "batch.json").read_text(encoding="utf8")
    assert "'=spectrum" in (out / "points.csv").read_text(encoding="utf-8-sig")
    wb = openpyxl.load_workbook(out / "T2_results.xlsx", read_only=True)
    assert len(wb.sheetnames) == 6
    assert wb.worksheets[0]["K3"].value is None
    assert wb.worksheets[0]["A2"].data_type != "f"
    wb.close()
    out2, s = run_batch([f], tmp_path / "out")
    assert out2 != out and s[0]["qc"] == "calibration"
    assert not (out2 / "extracted.csv").exists()


def test_piecewise_log_and_linear_integrals():
    s = {
        "x": np.array([1.0, 100.0]),
        "baseline": {"y": np.array([2.0, 4.0])},
        "post_process": {"y": np.array([1.0, 2.0])},
    }
    log = areas(s, "log", [10])
    assert log["area_baseline"] == pytest.approx(6)
    assert log["regions"][0]["initial"] == pytest.approx(2.5)
    assert log["decrease_pct"] == pytest.approx(50.0)
    assert areas(s, "linear", [50.5])["regions"][0]["initial"] == pytest.approx(123.75)
    with pytest.raises(ValueError):
        areas(s, "log", [10, 5])
    with pytest.raises(ValueError):
        curve_area([0.1, 1, 10], [1, np.nan, 2], "log")


def test_bad_parameters_and_blank():
    with pytest.raises(ValueError):
        check_box(PlotBox(-1, 2, 40, 60), (100, 100))
    with pytest.raises(ValueError):
        Options(xmin=1).validate()
    with pytest.raises(ValueError):
        Options(ymax=(float("nan"),)).validate()
    with pytest.raises(ValueError):
        detect_plot_boxes(np.full((200, 300, 3), 255, dtype=np.uint8))
