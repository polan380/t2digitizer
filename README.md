# t2digitizer

**Offline NMR T₂ curve digitization, visual review and batch export.** Version 0.2.0 adds open-axis and multi-panel detection, numeric tick inference, evidence flags, conservative gap handling and a Windows desktop launcher. [中文使用说明](使用说明.md)

A white-background chart should contain a black baseline trace and a red post-process trace. Verify those roles against the figure legend. All extracted values are image estimates. The area change alone does not establish a measured recovery factor.

## Install and run

Python 3.10+ is required for source installations. On Linux the optional desktop launcher needs Tk and the tick reader needs at least one usable system font such as DejaVu Sans.

```bash
python -m pip install -e .
python make_sample.py
t2d extract examples/t2_sample.png -o out
t2d batch figure1.png figure2.png -o results
t2d batch path/to/figures -o results
t2d gui
```

The desktop launcher accepts dropped files or directories on Windows. A directory scan is non-recursive. Existing nonempty result folders are preserved by selecting a new numbered folder.

### Calibration and strict mode

The reader looks for repeated powers of ten on the horizontal axis and numeric tick labels on a zero-based linear vertical axis. It needs agreement across several labels. If the scale cannot be inferred, the batch records a calibration request and withholds the affected result. Always check inferred limits and units, especially after resizing or compression.

```bash
t2d extract chart.png --xmin 0.1 --xmax 10000 --ymax 240,160 --cuts 5,10,100 -o reviewed
t2d extract chart.png --strict -o unfilled
t2d extract chart.png --box 50,12,365,250 --box 450,12,765,250 --xmin 0.1 --xmax 10000 --ymax 240,160 -o manual
t2d extract chart.png --x-scale linear --xmin 0 --xmax 100 --ymax 300 -o linear
```

- Pixel coordinates are relative to the upright original image. The origin is the upper left corner. Each box is left, top, right, bottom, inclusive. Repeat the flag for more than one panel.
- Automatic panel order is top to bottom, then left to right in each row. One supplied upper limit applies to the entire input. A list must have one entry per panel in each image. Group different formats or calibrations in separate runs.
- Set both x limits if overriding the horizontal axis. The CLI supports linear and logarithmic axes. A logarithmic y axis needs positive manual bounds. The x unit must be milliseconds.
- The default step is one image column. `--step N` samples more sparsely and retains nodes around unresolved and shared intervals.
- `--strict` prohibits the use of the other trace for a hidden segment. Short-gap interpolation and near-zero endpoint estimates are still documented. Missing values stay blank. A single unresolved interval prevents a full-trace decrease and any integral crossing it.
- Exit 0 indicates a completed extraction, including estimates marked for review. Exit 2 indicates at least one incomplete, uncalibrated or failed record. Exit 1 indicates a run-level error. Inspect the QC flags in all cases.

## How it works

1. Pair local vertical and horizontal line segments at the bottom-left corner of every plot. Remove nested frame candidates and detect legend and grid decorations independently.
2. Recognize numeric ticks using local glyph templates. Cross-check position and spacing to reject inconsistent labels. Per-panel calibration and raw candidates are logged.
3. Trace colour components independently, remove disconnected text and short ticks, and recover visible fragments along steep lines. Mark baseline assumptions, short gaps and unresolved gaps separately. A hidden segment may follow the other trace only when both shoulders agree and a continuous visible path supports it. These estimates are flagged for review. A completely hidden early peak must not be extended as a zero baseline.
4. Integrate on log₁₀(T₂/ms) or T₂ according to the horizontal scale. Interpolate inside the integration coordinate at each cut. Check that normalized bin contributions add up to the total change. A zero denominator gives an undefined percentage.
5. Compare the overlay with the input before using the exported arrays. The vector redraw is generated from the sampled arrays alone.

## Results

- `index.html` is an offline review sheet. Click a plot to switch the original and the overlay. Expand a redraw to inspect or download a vector plot. Keep the result directory intact.
- `T2_results.xlsx` contains summary, bins, gap intervals, points, calibration and notes. It is a snapshot of the run.
- `points.csv` is a UTF-8 long table compatible with the offline T₂ reader. `overview.csv` reports the signed area decrease in percent. `batch.json` records source hashes and all panel metadata.
- Each panel receives `source.png`, `overlay.png`, `redrawn.svg`, `extracted.csv` and `summary.json` on successful extraction. Single-panel results remain at the output root. The first line of `extracted.csv` is a comment, as in 0.1.
- `area_ratio_post_over_baseline` is the remaining area fraction. `decrease_pct` is 100 × (1 − ratio). Local decreases use the initial area in the bin. Contributions in percentage points use the full initial area.

## Python API

```python
from t2digitizer import AxisConfig, Options, extract_image, run_batch

# Known limits for a single chart
result = extract_image("chart.png", "out", cfg=AxisConfig(ymax=160))
# Auto-detected limits for a set of charts
root, records = run_batch(["figures"], "results", Options(strict=True))
```

In 0.2, omitted limits request tick inference. Supply `AxisConfig()` to explicitly use the earlier fixed limits. The single-panel API rejects a multi-panel image to avoid combining unrelated plots.

## Validation and Windows build

```bash
python -m pip install pytest
python -m pytest -q
python -m pip install pyinstaller
python -m PyInstaller --onefile --windowed --name T2Digitizer --paths src desktop.py
```

Tests use generated data with known curves, missing and partially shared peaks, broken images, multiple rows, strict mode, export integrity and integral closure. No private figure is needed. The examples folder contains only synthetic data and the original sample overlay from 0.1.

This program does not parse PDF pages or perform general OCR. Dense multi-colour plots, non-white backgrounds, broken frames, strongly overlapping lines and small lettering may require manual work. Do not interpret T₂ bins as calibrated pore diameters without independent calibration.

MIT license. See [LICENSE](LICENSE).
