"""Standalone, editable SVG calculated only from sampled arrays and calibration."""

from __future__ import annotations

import math

from .trace import EDGE, MISSING, NAMES, OVERLAP


def ticks(a, b, scale):
    if scale == "log":
        lo = math.ceil(math.log10(a) - 1e-9)
        hi = math.floor(math.log10(b) + 1e-9)
        return (
            [10.0**i for i in range(lo, hi + 1, max(1, math.ceil((hi - lo) / 7)))]
            if hi - lo >= 1
            else [a, b]
        )
    raw = (b - a) / 6
    mag = 10 ** math.floor(math.log10(raw))
    step = min([1, 2, 2.5, 3, 4, 5, 10], key=lambda n: abs(raw - mag * n)) * mag
    return [step * i for i in range(math.ceil(a / step - 1e-9), math.floor(b / step + 1e-9) + 1)]


def write_plot(series, cfg, filename):
    l, r, t, b = 94, 733, 55, 359

    def fraction(v, v0, v1, scale):
        if scale == "log":
            v, v0, v1 = map(math.log10, (v, v0, v1))
        return (v - v0) / (v1 - v0)

    def X(v):
        return l + (r - l) * fraction(v, cfg.xmin, cfg.xmax, cfg.x_scale)

    def Y(v):
        return b - (b - t) * fraction(v, cfg.ymin, cfg.ymax, cfg.y_scale)

    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="430" viewBox="0 0 760 430">',
        "<title>T₂ 谱读图复绘（近似值）</title>",
        '<rect width="760" height="430" fill="#ffffff"/>',
        '<g font-family="Microsoft YaHei, Noto Sans CJK SC, Arial, sans-serif" fill="#21333b" font-size="15">',
    ]

    def text(x, y, value, anchor="middle"):
        svg.append(f'<text text-anchor="{anchor}" x="{x:.2f}" y="{y:.2f}">{value}</text>')

    def line(x1, y1, x2, y2, c, w=1, extra=""):
        svg.append(
            f'<path d="M{x1:.2f} {y1:.2f}L{x2:.2f} {y2:.2f}" stroke="{c}" stroke-width="{w}" {extra}/>'
        )

    for v in ticks(cfg.ymin, cfg.ymax, cfg.y_scale):
        y = Y(v)
        line(l - 5, y, r, y, "#e4ebed")
        text(l - 10, y + 5, f"{v:g}", "end")
    for v in ticks(cfg.xmin, cfg.xmax, cfg.x_scale):
        x = X(v)
        line(x, b, x, b + 5, "#364a4e")
        text(x, b + 24, f"{v:g}")
    line(l, t, l, b, "#384a50", 1.4)
    line(l, b, r, b, "#384a50", 1.4)
    text((l + r) / 2, 414, "横向弛豫时间 T₂ / ms")
    svg.append(
        '<text text-anchor="middle" transform="translate(21 207) rotate(-90)">信号幅度</text>'
    )
    styles = [
        ("#1a2b37", "初始黑线", ""),
        ("#cf3344", "结束红线", ""),
        ("#b46104", "估计与插值", 'stroke-dasharray="6 4"'),
    ]
    for i, (c, s, extra) in enumerate(styles):
        x = l + 165 * i
        line(x, 26, x + 31, 26, c, 2.8, extra)
        text(x + 39, 31, s, "start")
    text(r, 31, "读图近似值", "end")
    xs = [X(v) for v in series["x"]]
    paths = [[], [], []]
    for j, key in enumerate(NAMES):
        last = None
        previous = False
        oldstyle = -1
        for x, y, status in zip(xs, series[key]["y"], series[key]["status"]):
            if not math.isfinite(y):
                last = None
                continue
            here = f"{x:.2f} {Y(y):.2f}"
            uncertain = status in (OVERLAP, MISSING, EDGE)
            if last is not None:
                style = 2 if uncertain or previous else j
                if style != oldstyle:
                    paths[style].append("M" + last)
                paths[style].append("L" + here)
                oldstyle = style
            else:
                oldstyle = -1
            last, previous = here, uncertain
    for (c, _, extra), path in zip(styles, paths):
        if path:
            svg.append(
                f'<path d="{" ".join(path)}" stroke="{c}" stroke-width="2.4" '
                f'stroke-linecap="round" stroke-linejoin="round" fill="none" {extra}/>'
            )
    svg.append("</g></svg>")
    filename.write_text("\n".join(svg), encoding="utf8")
