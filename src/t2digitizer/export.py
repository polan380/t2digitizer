"""Batch outputs consumed by Excel, by the offline T2 reader and by a browser."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .batch import QC
from .report import render
from .trace import LABEL, NAMES

HEADERS = [
    [
        "来源图",
        "序号",
        "分图",
        "核验状态",
        "横轴下限 / ms",
        "横轴上限 / ms",
        "纵轴上限",
        "初始谱面积",
        "结束谱面积",
        "结束 / 初始",
        "谱面积减少比例",
        "重合估计列数",
        "未决列数",
        "提示",
    ],
    [
        "来源图",
        "序号",
        "分图",
        "核验状态",
        "起点 / ms",
        "终点 / ms",
        "初始谱面积",
        "结束谱面积",
        "面积差",
        "区内减少比例",
        "全谱贡献 / 百分点",
        "区间复核",
    ],
    [
        "来源图",
        "序号",
        "分图",
        "曲线",
        "判定",
        "起点 / ms",
        "终点 / ms",
        "首列 / px",
        "末列 / px",
        "列数",
    ],
    [
        "来源图",
        "序号",
        "分图",
        "T₂ / ms",
        "初始幅度",
        "初始点状态",
        "结束幅度",
        "结束点状态",
        "初始观测行 / px",
        "结束观测行 / px",
    ],
    [
        "来源图",
        "序号",
        "分图",
        "坐标框来源",
        "左 / px",
        "上 / px",
        "右 / px",
        "下 / px",
        "横轴",
        "横轴来源",
        "纵轴",
        "纵轴来源",
        "纵轴下限",
        "每隔像素",
        "严格模式",
        "SHA-256",
    ],
    ["项目", "读表说明"],
]
WIDTHS = [
    [30, 9, 9, 15, 17, 17, 15, 17, 17, 16, 19, 18, 15, 55],
    [30, 9, 9, 15, 16, 16, 17, 17, 17, 19, 24, 19],
    [30, 9, 9, 16, 21, 16, 16, 13, 13, 11],
    [30, 9, 9, 15, 16, 22, 16, 22, 22, 22],
    [30, 9, 9, 15, 11, 11, 11, 11, 12, 15, 12, 15, 15, 12, 12, 70],
    [23, 105],
]
ROLE = ["初始黑线", "结束红线"]
LONG = [
    "数据组",
    "曲线编号",
    "曲线",
    "T2_ms",
    "信号幅度",
    "标记",
    "断段起点",
    "像素X",
    "像素Y",
    "颜色",
    "基准",
    "A",
    "B",
    "横轴",
    "积分",
    "来源",
    "原状态",
    "近似读图",
    "核验状态",
]


def safe(s):
    s = "".join(c for c in str(s) if c >= " ")
    return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s


def number(v):
    return float(v) if v is not None and np.isfinite(v) else None


def fraction(v):
    return v / 100 if v is not None else None


def export_batch(root: Path, entries):
    book = Workbook(write_only=True)
    tabs = []
    headfill = PatternFill("solid", fgColor="155B60")
    headfont = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
    reg = Font(name="Microsoft YaHei", size=10, color="1B3339")
    warn = Font(name="Microsoft YaHei", size=10, color="A04B09", bold=True)

    def add(i, vals, header=False):
        row = []
        for j, v in enumerate(vals):
            c = WriteOnlyCell(tabs[i], value=v)
            if isinstance(v, str):
                c.data_type = "s"
            if header:
                c.fill = headfill
                c.font = headfont
                c.alignment = Alignment(vertical="center")
            else:
                c.font = (
                    warn
                    if v in ("需复核", "缺口待核", "待校准", "未提取", "缺失待定", "重合轨迹估计")
                    else reg
                )
                if isinstance(v, float):
                    if (i == 0 and j in (9, 10)) or (i == 1 and j == 9):
                        c.number_format = "0.00%;[Red]-0.00%;0.00%"
                    else:
                        c.number_format = "0.0000##"
            row.append(c)
        tabs[i].append(row)

    for i, title in enumerate(
        ["全谱汇总", "分区核算", "估计与缺口", "逐点读数", "校准记录", "读表说明"]
    ):
        sheet = book.create_sheet(title)
        tabs.append(sheet)
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = "D2" if i != 5 else "B2"
        sheet.sheet_format.defaultRowHeight = 19
        sheet.row_dimensions[1].height = 28
        for j, w in enumerate(WIDTHS[i], 1):
            sheet.column_dimensions[get_column_letter(j)].width = w
        add(i, HEADERS[i], True)

    for k, v in [
        (
            "数据来源",
            "从图像数字化得到的近似值。黑线默认初始谱，红线默认结束谱，请对照原图图例与量程。",
        ),
        (
            "核验状态",
            "读图估算也可能含基线估计或短缺口插值。需复核的结果应先查看叠加图与估计区间。",
        ),
        ("谱面积", "对数横轴按 log₁₀(T₂/ms) 积分，线性横轴按 T₂ 积分。分界端点在积分坐标内插值。"),
        ("减少比例", "(初始谱面积 − 结束谱面积) / 初始谱面积。出现长缺口时全谱减少比例留空。"),
        ("分区贡献", "区间面积差 / 初始全谱面积 × 100，单位为百分点。分区按输入的时间界限划分。"),
        ("区内减少比例", "区间面积差 / 该区间初始面积。分母为零时留空。"),
        (
            "像素与空值",
            "观测行从图像顶端按零起点计，为平滑前的候选中心。缺少观测时留空，曲线幅度列保留有标记的估计。",
        ),
        ("用途限制", "谱面积变化不能单独确定实际采收率。时间分界不能直接对应固定的孔径等级。"),
        ("结果文件", "本表是导出时的数值快照。参数修改后需重新运行，严格模式禁止长段共轨估计。"),
    ]:
        add(5, [k, v])
    counts = [1] * 5
    with (
        (root / "points.csv").open("w", encoding="utf-8-sig", newline="") as f,
        (root / "overview.csv").open("w", encoding="utf-8-sig", newline="") as g,
    ):
        csvout = csv.writer(f)
        csvout.writerow(LONG)
        totals = csv.writer(g)
        totals.writerow(HEADERS[0][:9] + ["结束 / 初始", "谱面积减少比例 / %"] + HEADERS[0][11:])
        for s, d in entries:
            key = [safe(s["source"]), s["file_index"], s["panel"]]
            head = key + [QC[s["qc"]]]
            ax = s.get("axis", {})
            counts[0] += 1

            def ncols(tag, s=s, d=d):
                return sum(v.get(tag, 0) for v in s["pixel_counts"].values()) if d else None

            line = head + [
                ax.get("xmin"),
                ax.get("xmax"),
                ax.get("ymax"),
                s.get("area_baseline"),
                s.get("area_post_process"),
                s.get("area_ratio_post_over_baseline"),
                fraction(s.get("decrease_pct")),
                ncols("overlap_estimate"),
                ncols("unresolved"),
                safe(" · ".join(s["warnings"])),
            ]
            add(0, line)
            totals.writerow(line[:10] + [s.get("decrease_pct")] + line[11:])
            box = s.get("plot_box_px", {})
            cal = s.get("calibration", {})
            origin = dict(manual="给定", detection="自动检测", ticks="刻度推断")
            add(
                4,
                key
                + [origin[s["box_source"]]]
                + [box.get(k) for k in ("left", "top", "right", "bottom")]
                + [
                    ax.get("x_scale"),
                    origin.get(cal.get("x_source")),
                    ax.get("y_scale"),
                    origin.get(cal.get("y_source")),
                    ax.get("ymin"),
                    s["step_px"],
                    "是" if s["strict"] else "否",
                    s.get("sha256"),
                ],
            )
            counts[4] += 1
            if d is None:
                continue
            for r in s["regions"]:
                add(
                    1,
                    head
                    + [
                        r["start_ms"],
                        r["end_ms"],
                        r["initial"],
                        r["final"],
                        r["delta"],
                        fraction(r["local_pct"]),
                        r["contribution_pp"],
                        r["quality"],
                    ],
                )
                counts[1] += 1
            for j, k in enumerate(NAMES):
                for v in sorted(s["spans"][k], key=lambda z: z["start_ms"]):
                    add(
                        2,
                        key
                        + [
                            ROLE[j],
                            LABEL[v["status"]],
                            v["start_ms"],
                            v["end_ms"],
                            *v["px"],
                            v["columns"],
                        ],
                    )
                    counts[2] += 1
            for i, x in enumerate(d["x"]):
                y0, y1 = [number(d[k]["y"][i]) for k in NAMES]
                t0, t1 = [LABEL[d[k]["status"][i]] for k in NAMES]
                add(
                    3,
                    key
                    + [float(x), y0, t0, y1, t1]
                    + [number(d[k]["observed_px"][i]) for k in NAMES],
                )
                counts[3] += 1
            for j, k in enumerate(NAMES):
                gap = 0
                for i, x in enumerate(d["x"]):
                    status = d[k]["status"][i]
                    y = number(d[k]["y"][i])
                    xv = (
                        np.log10([ax["xmin"], x, ax["xmax"]])
                        if ax["x_scale"] == "log"
                        else [ax["xmin"], x, ax["xmax"]]
                    )
                    px = box["left"] + (box["right"] - box["left"]) * (xv[1] - xv[0]) / (
                        xv[2] - xv[0]
                    )
                    csvout.writerow(
                        [
                            f"{s['file_index']:03d} / {key[0]} / P{s['panel']:02d}",
                            j + 1,
                            ROLE[j],
                            float(x),
                            y,
                            LABEL[status],
                            gap,
                            round(float(px), 4),
                            number(d[k]["observed_px"][i]),
                            ["#172935", "#de3645"][j],
                            1 - j,
                            1 - j,
                            j,
                            ax["x_scale"],
                            ax["x_scale"],
                            key[0],
                            status,
                            "是",
                            head[-1],
                        ]
                    )
                    gap = int(y is None)
    for t, n, labels in zip(tabs, counts, HEADERS):
        t.auto_filter.ref = f"A1:{get_column_letter(len(labels))}{n}"
    book.save(root / "T2_results.xlsx")
    summaries = [s for s, _ in entries]
    (root / "batch.json").write_text(
        json.dumps(summaries, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf8"
    )
    render(root, summaries)
