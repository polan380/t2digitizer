# t2digitizer

**Auto-extract NMR T₂ spectrum curves from a figure image — without
manual point-by-point axis calibration.**

![sample](examples/t2_sample.png)
![overlay](examples/overlay.png)

Left/top: a synthetic bimodal T₂ spectrum (black = saturated oil,
red = after CO₂ huff-n-puff). Right/bottom: the same figure with the
automatically extracted traces overlaid (cyan = baseline,
magenta = post-process), so you can verify the trace at a glance.

Unlike general-purpose digitizers (WebPlotDigitizer, Engauge, …) where
you first click axis calibration points by hand, t2digitizer finds the
plot frame automatically by row/column projection of dark pixels, then
traces the black and red curves by colour, column by column.

## Quick start (30 seconds)

```bash
pip install -e .
python make_sample.py            # writes examples/t2_sample.png (synthetic)
t2d extract examples/t2_sample.png -o out/
```

Outputs in `out/`:

- `extracted.csv` — `x_ms, baseline_y, baseline_status,
  post_process_y, post_process_status, approx_digitized`
- `overlay.png` — original figure with extracted traces overlaid
- `summary.json` — plot box, axis config, peak areas and the
  post/baseline **area ratio** (integrated against log₁₀ x)

## How it works

1. **Axes** (`axes.py`) — dark-pixel projection locates the spines;
   pixel ↔ data conversion supports log/linear scales.
2. **Trace** (`trace.py`) — black/red colour masks, per-column run
   detection with continuity tracking (legend strokes are ignored),
   median smoothing, and per-point status flags:
   `ok`, `missing_interpolated`, `overlap`, `near_baseline`.
3. **Verify** (`verify.py`) — overlay image, area ratio, CSV/JSON export.

## Options & fallback

Axis limits default to a typical T₂ spectrum (x 0.1–10000 ms log,
y 0–240 linear). Override when your figure differs:

```bash
t2d extract fig.png -o out/ --xmin 0.01 --xmax 1000 --ymax 300
t2d extract fig.png -o out/ --x-scale linear --y-scale linear
```

If automatic frame detection fails (unusual styling, no spines), pass
the frame manually in pixels:

```bash
t2d extract fig.png -o out/ --box left,top,right,bottom
```

## Scope & limits

- Single-panel figures with a visible rectangular frame; black +
  red curve pair (the common before/after T₂ presentation).
- Extracted values are **digitized approximations**, not original
  measurement data — every output says so (`approx_digitized`).
- Not included (by design): PDF figure scraping, OCR of tick labels,
  multi-curve topology solving, peak deconvolution.

Found a figure layout that breaks detection? Open an issue with the
image — mis-detection examples are the most useful contribution.

## Development

```bash
pip install -e . pytest
python -m pytest        # round-trip test vs synthetic ground truth
```

Dependencies: numpy, Pillow, matplotlib. License: MIT.
