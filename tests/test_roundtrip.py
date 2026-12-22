"""Round-trip test: synthetic figure -> extraction -> compare with truth."""
import json

import numpy as np
import pytest
from PIL import Image

import make_sample
from t2digitizer import AxisConfig, detect_plot_box, extract_image
from t2digitizer.trace import extract_series


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    out = tmp_path_factory.mktemp("sample")
    make_sample.main(str(out))
    return out


@pytest.fixture(scope="module")
def extracted(sample, tmp_path_factory):
    out = tmp_path_factory.mktemp("extracted")
    summary = extract_image(sample / "t2_sample.png", out)
    return out, summary


def _series(sample):
    rgb = np.asarray(Image.open(sample / "t2_sample.png").convert("RGB"))
    box = detect_plot_box(rgb)
    return extract_series(rgb, box, AxisConfig()), box


def test_detects_plot_box(sample):
    rgb = np.asarray(Image.open(sample / "t2_sample.png").convert("RGB"))
    box = detect_plot_box(rgb)
    h, w = rgb.shape[:2]
    assert 0 < box.left < box.right < w
    assert 0 < box.top < box.bottom < h
    assert box.width > 0.5 * w and box.height > 0.5 * h


def test_mae_against_ground_truth(sample):
    series, _ = _series(sample)
    logx = np.log10(series["x"])
    truth = {
        "baseline": make_sample.spectrum(logx, make_sample.BASELINE_PEAKS),
        "post_process": make_sample.spectrum(logx, make_sample.POST_PEAKS),
    }
    for name in ("baseline", "post_process"):
        mae = float(np.mean(np.abs(series[name]["y"] - truth[name])))
        assert mae < 6.0, f"{name} MAE {mae:.2f} >= 6"


def test_area_ratio_against_ground_truth(sample, extracted):
    _, summary = extracted
    truth = json.loads((sample / "ground_truth.json").read_text())
    err = abs(summary["area_ratio_post_over_baseline"]
              - truth["area_ratio_post_over_baseline"])
    assert err < 0.05, f"area ratio error {err:.4f} >= 0.05"


def test_outputs_written(extracted):
    out, summary = extracted
    csv_text = (out / "extracted.csv").read_text(encoding="utf-8")
    assert "approx_digitized" in csv_text
    assert "baseline_status" in csv_text
    assert (out / "overlay.png").exists()
    assert (out / "summary.json").exists()
    assert summary["approx_digitized"] is True
    assert summary["n_points"] > 100


def test_manual_box_fallback(sample, tmp_path):
    rgb = np.asarray(Image.open(sample / "t2_sample.png").convert("RGB"))
    box = detect_plot_box(rgb)
    summary = extract_image(sample / "t2_sample.png", tmp_path / "o",
                            box=box)
    assert summary["plot_box_px"] == box.as_dict()
