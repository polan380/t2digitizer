"""Trace two independent colours. Keep inferences separate from observations."""

from __future__ import annotations

from collections import Counter

import numpy as np

from .axes import AxisConfig, PlotBox, pixel_to_data
from .frames import check_box, runs

OK, NEAR_BASELINE = "ok", "near_baseline"
MISSING, OVERLAP = "missing_interpolated", "overlap_estimate"
EDGE, UNKNOWN = "baseline_estimate", "unresolved"
NAMES = ("baseline", "post_process")
LABEL = {
    OK: "可见",
    NEAR_BASELINE: "可见近基线",
    MISSING: "短缺口插值",
    OVERLAP: "重合轨迹估计",
    EDGE: "端部基线估计",
    UNKNOWN: "缺失待定",
}


def black_mask(rgb):
    mx, mn = rgb.max(2), rgb.min(2)
    return ((mx < 192) & (mx - mn < 45)) | ((mx < 122) & (mx - mn < 94))


def red_mask(rgb):
    r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)
    return (r >= 110) & (r - np.maximum(g, b) > 36) & (abs(g - b) < 0.50 * r)


def _legends(roi):
    """Closed legend rectangles, also those with light grey spines."""
    h, w = roi.shape[:2]
    light = roi.max(2)
    lines = []
    for limit in (198, 241):
        dark = light < limit
        for y in np.flatnonzero(dark.sum(1) > w * 0.084):
            if 2 < y < h - 3:
                for a, b in runs(dark[y], 1):
                    if w * 0.08 < b - a < w * 0.62 and a > 2 and b < w - 3:
                        lines.append((a, int(y), b))
        for j, (a, y, b) in enumerate(lines):
            for c, z, d in lines[j + 1 :]:
                if not (
                    max(9, h * 0.03) < z - y < h * 0.5
                    and abs(a - c) + abs(b - d) < max(8, w * 0.02)
                ):
                    continue
                tol = max(3, round(w * 0.006))
                if all(
                    dark[y : z + 1, max(0, u - tol) : u + tol + 1].any(1).mean() > 0.73
                    for u in [a, b]
                ):
                    pad = max(2, round(w * 0.003))
                    return (
                        max(0, a - pad),
                        max(0, y - pad),
                        min(w - 1, b + pad),
                        min(h - 1, z + pad),
                    )
        lines.clear()
    return None


def _prepare(roi):
    h, w = roi.shape[:2]
    black, red = black_mask(roi), red_mask(roi)
    legend = _legends(roi)
    if legend:
        a, b, c, d = legend
        for m in (black, red):
            m[b : d + 1, a : c + 1] = False
    # Drop only the dark decoration, keeping coloured data on top of it.
    stripes = []
    for dim, m in enumerate([black, black.T]):
        span = m.shape[0]
        # A dashed grid line occupies many disjoint portions of a column.
        ix = np.flatnonzero(m.sum(0) > 0.27 * span)
        for i in ix:
            coverage = sum(z.any() for z in np.array_split(m[:, i], 10))
            if coverage >= 8:
                stripes.append((dim, int(i)))
    for dim, i in stripes:
        m = black if dim == 0 else black.T
        m[:, i] = False
    # Avoid y ticks and tick extensions. The real signal close to the
    # bottom is represented by a documented estimate if fully concealed.
    cut = max(5, round(0.014 * w))
    black[:, :cut] = False
    black[:, -max(2, cut // 2) :] = False
    black[: max(2, round(0.004 * h)), :] = False
    black[-max(2, round(0.004 * h)) :, :] = False
    return black, red, legend, stripes


def _connected(mask):
    """Union adjacent vertical runs. Tiny isolated glyphs must not seed a trace."""
    h, w = mask.shape
    parts, parent, last = [], [], []

    def root(j):
        while j != parent[j]:
            parent[j] = parent[parent[j]]
            j = parent[j]
        return j

    for x, col in enumerate(mask.T):
        here = []
        for a, b in runs(col):
            idx = len(parts)
            parent.append(idx)
            parts.append((x, a, b))
            here.append(idx)
            for j in last:
                _, u, v = parts[j]
                if b >= u - 3 and a <= v + 3:
                    parent[root(j)] = root(idx)
        last = here
    groups = {}
    for i, part in enumerate(parts):
        groups.setdefault(root(i), []).append(part)
    keep = np.zeros_like(mask)
    for component in groups.values():
        dx = component[-1][0] - component[0][0] + 1
        dy = max(c[2] for c in component) - min(c[1] for c in component) + 1
        if dx >= max(14, 0.045 * w) or (dx >= 4 and dy >= max(16, 0.065 * h)):
            # Very flat, short strokes high in the plot are legend samples.
            if dy < max(4, h * 0.009) and dx < 0.14 * w and component[0][1] < 0.9 * h:
                continue
            for x, a, b in component:
                keep[a : b + 1, x] = True
    return keep


def _observations(mask, weight):
    h, w = mask.shape
    supported = _connected(mask)
    # Recover marker fragments adjacent to a supported run. Match by local
    # distance in both x and y, so near-vertical limbs survive at low dpi.
    near = supported.copy()
    for _ in range(max(3, round(0.006 * w))):
        v = near.copy()
        v[:-1] |= near[1:]
        v[1:] |= near[:-1]
        near = v.copy()
        near[:, :-1] |= v[:, 1:]
        near[:, 1:] |= v[:, :-1]
    keep = mask & near
    obs = np.full(w, np.nan)
    for x, col in enumerate(keep.T):
        ids = np.flatnonzero(col)
        if len(ids):
            # Split only widely separated traces in a column. Hollow markers
            # and both edges of steep lines contribute to the centre.
            blocks = np.split(ids, np.flatnonzero(np.diff(ids) > max(10, 0.05 * h)) + 1)
            group = max(blocks, key=lambda b: (supported[b, x].sum(), len(b)))
            obs[x] = np.average(group, weights=weight[group, x].clip(0.01))
    return obs


def _recover_fragments(raw, red, black):
    """Keep visible fragments beside a steep red limb, not isolated dark labels."""
    h, w = black.shape
    evidence = np.full(w, np.nan)
    for x in np.flatnonzero(np.isfinite(red) & (red < h - 2)):
        band = red[max(0, x - 1) : x + 2]
        tol = max(4, 0.022 * h, 0.7 * (np.nanmax(band) - np.nanmin(band)))
        ids = np.flatnonzero(black[:, x])
        close = ids[np.abs(ids - red[x]) <= tol]
        if len(close):
            evidence[x] = np.mean(close)
    for a, b in runs(np.isfinite(evidence), 1):
        found = np.isfinite(evidence[a : b + 1])
        if found.sum() < max(6, 0.012 * w) or (
            np.nanmax(red[a : b + 1]) - np.nanmin(red[a : b + 1]) < 0.03 * h
        ):
            continue
        new = found & np.isnan(raw[a : b + 1])
        raw[a : b + 1][new] = evidence[a : b + 1][new]


def _short_and_edges(raw, h, can_zero):
    w = len(raw)
    out = raw.copy()
    labels = np.full(w, OK, dtype=object)
    tol = max(2.55, min(5.0, 0.009 * h))
    near = out >= h - 1 - tol
    labels[near] = NEAR_BASELINE
    if can_zero:
        out[near] = h - 1
    for a, b in runs(np.isnan(raw)):
        labels[a : b + 1] = UNKNOWN
        edge = a == 0 or b == w - 1
        if edge:
            # No default endpoint extension at high amplitudes.
            adj = b + 1 if a == 0 else a - 1
            around = out[adj : adj + 4] if a == 0 else out[max(0, adj - 3) : adj + 1]
            at_zero = 0 <= adj < w and (
                out[adj] >= h - 1 - max(6.5, 0.022 * h)
                or (out[adj] >= h - 1 - 0.04 * h and (around >= h - 1 - tol).sum() >= 2)
            )
            if can_zero and at_zero:
                out[a : b + 1] = h - 1
                labels[a : b + 1] = EDGE
        elif b - a + 1 <= max(4, round(0.012 * w)) and abs(out[b + 1] - out[a - 1]) < 0.22 * h:
            out[a : b + 1] = np.linspace(out[a - 1], out[b + 1], b - a + 3)[1:-1]
            labels[a : b + 1] = MISSING
    return out, labels


def _coincident(data, labels, other, other_labels, h, allow):
    """Require a visible matching trace on both shoulders, never infer by colour alone."""
    if not allow:
        return
    for a, b in runs(np.isnan(data)):
        if a == 0 or b == len(data) - 1:
            continue
        seg = slice(a, b + 1)
        if not np.isfinite(other[a - 1 : b + 2]).all():
            continue
        evidence = np.isin(other_labels[seg], [OK, NEAR_BASELINE])
        if evidence.mean() < 0.80 or b - a + 1 > 0.4 * len(data):
            continue
        tol = max(4.5, 0.022 * h)

        def matches(start, delta, tol=tol):
            if not 1 <= start < len(data) - 1 or abs(data[start] - other[start]) > 0.09 * h:
                return False
            votes = 0
            for k in range(start, start + 4 * delta, delta):
                if not 1 <= k < len(data) - 1 or labels[k] not in (OK, NEAR_BASELINE):
                    continue
                # Give near-vertical lines one pixel of horizontal tolerance.
                band = other[k - 1 : k + 2]
                if np.min(abs(data[k] - band)) <= tol:
                    votes += 1
            return votes >= 2

        if matches(a - 1, -1) and matches(b + 1, 1):
            data[seg] = other[seg]
            labels[seg] = OVERLAP


def _smooth(a):
    result = a.copy()
    windows = np.lib.stride_tricks.sliding_window_view(a, 3)
    finite = np.isfinite(windows).all(1)
    result[1:-1][finite] = np.median(windows[finite], axis=1)
    return result


def extract_series(
    rgb: np.ndarray, box: PlotBox, cfg: AxisConfig, step: int = 2, *, allow_overlap=True
) -> dict:
    cfg.validate()
    check_box(box, rgb.shape)
    if not isinstance(step, int) or step < 1:
        raise ValueError("step must be a positive pixel count")
    roi = rgb[box.top : box.bottom + 1, box.left : box.right + 1, :3]
    h, w = roi.shape[:2]
    black, red, legend, stripes = _prepare(roi)
    signals = [255.0 - roi.max(2), roi[:, :, 0].astype(float) - roi[:, :, 1]]
    raw = [_observations(m, val) for m, val in zip([black, red], signals)]
    _recover_fragments(raw[0], raw[1], black)
    for name, row in zip(NAMES, raw):
        if np.isfinite(row).sum() < max(7, w * 0.04) or not (row < h - 1 - max(6, 0.025 * h)).any():
            raise ValueError(f"{name} 有效线段不足，请核对颜色、边界和原图。")
    pairs = [_short_and_edges(row, h, cfg.y_scale == "linear" and cfg.ymin == 0) for row in raw]
    # A fully hidden early/late peak may look like a long tail of zeros.
    # One visible shoulder cannot establish coincidence. Refuse to extend
    # the baseline through a substantial peak visible on the other trace.
    for i, (row, labels) in enumerate(pairs):
        other = pairs[1 - i][0]
        for a, b in runs(labels == EDGE):
            segment = other[a : b + 1]
            high = segment < h - 1 - max(9, 0.055 * h)
            if high.sum() >= max(4, 0.012 * w):
                row[a : b + 1] = np.nan
                labels[a : b + 1] = UNKNOWN
    for i in range(2):
        _coincident(*pairs[i], *pairs[1 - i], h, allow_overlap)
    indices = set(range(0, w, step)) | {w - 1}
    # Downsampling must never erase an unresolved gap or a shared interval.
    for _, lab in pairs:
        for kind in (UNKNOWN, OVERLAP):
            for a, b in runs(lab == kind):
                indices.update((a, b, max(a - 1, 0), min(b + 1, w - 1)))
    ix = np.array(sorted(indices))
    x = np.array([pixel_to_data(box.left + i, box.bottom, box, cfg)[0] for i in ix])
    res = {"x": x, "legend": legend, "n_grid_lines": len(stripes)}
    for name, (row, lab), obs in zip(NAMES, pairs, raw):
        data = _smooth(row)
        y = np.array([pixel_to_data(box.left, box.top + z, box, cfg)[1] for z in data[ix]])
        spans = []
        for tag in (UNKNOWN, OVERLAP, MISSING, EDGE):
            for a, b in runs(lab == tag):
                bounds = [
                    float(pixel_to_data(box.left + q, box.bottom, box, cfg)[0]) for q in (a, b)
                ]
                spans.append(
                    dict(
                        status=tag,
                        start_ms=bounds[0],
                        end_ms=bounds[1],
                        px=[box.left + a, box.left + b],
                        columns=b - a + 1,
                    )
                )
        res[name] = dict(
            y=y,
            status=lab[ix].tolist(),
            spans=spans,
            raw_counts=dict(Counter(lab)),
            observed_px=obs[ix] + box.top,
        )
    return res
