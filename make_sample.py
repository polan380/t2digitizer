"""Generate a synthetic bimodal T2 spectrum figure + ground truth.

The sample mimics a published shale-oil NMR figure: black curve =
saturated oil (baseline), red curve = after CO2 huff-n-puff
(post_process), x = T2 relaxation time 0.1-10000 ms (log),
y = amplitude 0-240.  All data are synthetic Gaussians in log10(x);
no real measurement data are involved.

Usage:  python make_sample.py [output_dir]   (default: examples/)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# (amplitude, centre in log10(ms), sigma in log10(ms)) per peak
BASELINE_PEAKS = [(180.0, 0.3, 0.35), (210.0, 2.2, 0.45)]
POST_PEAKS = [(90.0, 0.3, 0.35), (150.0, 2.2, 0.45)]


def spectrum(logx: np.ndarray, peaks) -> np.ndarray:
    y = np.zeros_like(logx, dtype=float)
    for amp, centre, sigma in peaks:
        y += amp * np.exp(-(logx - centre) ** 2 / (2 * sigma ** 2))
    return y


def ground_truth() -> dict:
    logx = np.linspace(-1, 4, 2001)
    base = spectrum(logx, BASELINE_PEAKS)
    post = spectrum(logx, POST_PEAKS)
    area = lambda y: float(np.sum((y[1:] + y[:-1]) / 2 * np.diff(logx)))
    return {
        "synthetic": True,
        "baseline_peaks": BASELINE_PEAKS,
        "post_peaks": POST_PEAKS,
        "area_baseline": area(base),
        "area_post_process": area(post),
        "area_ratio_post_over_baseline": area(post) / area(base),
    }


def main(out_dir: str = "examples") -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    logx = np.linspace(-1, 4, 800)
    x = 10 ** logx
    fig, ax = plt.subplots(figsize=(10, 6), dpi=150)
    ax.plot(x, spectrum(logx, BASELINE_PEAKS), color="black", lw=2.2,
            label="Saturated Oil")
    ax.plot(x, spectrum(logx, POST_PEAKS), color="red", lw=2.2,
            label="After CO2 Huff-n-Puff")
    ax.set_xscale("log")
    ax.set_xlim(0.1, 10000)
    ax.set_ylim(0, 240)
    ax.set_xlabel("T2 relaxation time (ms)")
    ax.set_ylabel("Amplitude (a.u.)")
    ax.set_title("Synthetic NMR T2 spectrum (example data)")
    ax.grid(True, which="major", color="0.85", lw=0.6)
    ax.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(out / "t2_sample.png")
    plt.close(fig)
    truth = ground_truth()
    (out / "ground_truth.json").write_text(
        json.dumps(truth, indent=2), encoding="utf-8")
    print(f"wrote {out}/t2_sample.png and {out}/ground_truth.json")
    print(f"true area ratio = {truth['area_ratio_post_over_baseline']:.4f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "examples")
