"""Local review page; paired views remain usable without Javascript."""

from html import escape
from pathlib import Path

from .batch import QC
from .trace import LABEL, NAMES, OVERLAP, UNKNOWN

CSS = """
*{box-sizing:border-box}body{margin:0;color:#1a333a;font:15px/1.6 "Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1150px;margin:auto;padding:30px 36px 46px}h1,h2,h3,p,figure{margin:0}h1{font-size:28px;letter-spacing:.04em}
header,nav,.row{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header{border-top:3px solid #105d63;padding-top:16px;margin-bottom:10px}a{color:#0a676a;text-underline-offset:4px}
nav a:first-child{padding:6px 13px;background:#095d5e;color:white;text-decoration:none;border-radius:4px}
small,.note{font-size:13px;color:#52686c}.legend{margin:15px 0 23px;padding:10px 0;border-block:1px solid #cedbdb;display:flex;gap:14px 22px;flex-wrap:wrap;align-items:center}
i{display:inline-block;width:22px;height:3px;vertical-align:middle;margin-right:7px}
.plates{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:26px 36px}article:only-child{grid-column:1/-1;max-width:865px;width:100%;margin:auto}
h2{font-size:17px;overflow-wrap:anywhere}h3{font-size:18px;margin:28px 0 8px}.data strong{font-size:22px;vertical-align:middle}
.warning{color:#9b4808}.ok{color:#116860}.view{display:block;position:relative;margin:8px auto 12px;cursor:pointer;text-align:right}
.view input{position:absolute;opacity:0}.view span{font-size:13px;color:#0c6263;background:#eff6f5;padding:4px 9px;border-radius:4px}
.view input:focus-visible+span{outline:2px solid #0c6263}.view input:checked+span:before{content:'显示原图'}
.view input:not(:checked)+span:before{content:'显示叠加'}.view img{margin-top:6px;width:100%;height:auto;display:block}
.view input:checked~.raw,.view input:not(:checked)~.over{display:none}
.data{margin:4px 0 8px;padding:7px 0;border-block:1px solid #dce4e4}.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:14px;white-space:nowrap}th,td{padding:9px 10px;text-align:right;border-bottom:1px solid #dae4e4}
th{background:#edf5f4}td:first-child,th:first-child{text-align:left}.gap{margin:6px 0 0;color:#95440c}
footer{margin-top:22px;font-size:13px;color:#51676b}footer p{margin-top:5px}
@media(max-width:760px){main{padding:16px}.plates{grid-template-columns:1fr}header{gap:7px}h1{font-size:24px}}
@media print{article{break-inside:avoid}nav,.view span{display:none}main{padding:0}}
"""


def fmt(val, places=2):
    return "—" if val is None else f"{val:.{places}f}".replace("-", "−")


def plate(root, s):
    status = s["qc"]
    head = f"{s['file_index']:02d}　{escape(s['source'])}"
    if s["panel"]:
        head += f"　·　分图 {s['panel']}"
    warn = "ok" if status == "digitized" else "warning"
    folder = s.get("folder", ".")
    src = folder + "/source.png"
    html = f'<article><div class="row"><h2>{head}</h2><b class="{warn}">{QC[status]}</b></div>'
    if "axis" in s:
        ax = s["axis"]
        auto = s["calibration"]
        xl = "对数" if ax["x_scale"] == "log" else "线性"
        yl = "对数" if ax["y_scale"] == "log" else "线性"
        where = lambda k: "刻度推断" if auto[k + "_source"] == "ticks" else "给定"
        html += f"<small>横轴 {ax['xmin']:g}–{ax['xmax']:g} ms（{xl} · {where('x')}）　纵轴 {ax['ymin']:g}–{ax['ymax']:g}（{yl} · {where('y')}）</small>"
        html += f'<label class="view"><input type="checkbox" checked aria-label="切换原图和叠加图"><span></span><img class="raw" src="{src}" alt="原图"><img class="over" src="{folder}/overlay.png" alt="追踪叠加图"></label>'
        change = fmt(s["decrease_pct"]) + ("%" if s["decrease_pct"] is not None else "")
        html += f'<div class="row data"><span>谱面积　{fmt(s["area_baseline"])} → {fmt(s["area_post_process"])}</span><span>减少比例 <strong>{change}</strong></span></div>'
        for j, k in enumerate(NAMES):
            for v in s["spans"][k]:
                if v["status"] in (OVERLAP, UNKNOWN):
                    html += f'<p class="gap">{"黑红"[j]}线 {v["start_ms"]:.3g}–{v["end_ms"]:.3g} ms　{LABEL[v["status"]]} · {v["columns"]} 列</p>'
        html += f'<small>每条曲线 {s["n_points"]} 点　<a href="{folder}/extracted.csv">读点 CSV</a>　<a href="{folder}/summary.json">校准与标记</a></small>'
        html += f'<details style="margin:9px 0"><summary style="color:#095d5e;cursor:pointer">查看数据复绘</summary><a href="{folder}/redrawn.svg" download="T2_{s["file_index"]}_{s["panel"]}.svg">下载矢量图 SVG</a><img style="width:100%" src="{folder}/redrawn.svg" alt="按提取数据重新绘制"></details>'
    elif "folder" in s and (root / src).is_file():
        html += f'<img src="{src}" alt="待核分图" style="width:100%">'
    for w in s["warnings"]:
        html += '<p class="warning">' + escape(w) + "</p>"
    return html + "</article>"


def render(root: Path, summaries):
    num = len({s["file_index"] for s in summaries})
    review = sum(s["qc"] != "digitized" for s in summaries)
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>T₂ 谱读点与复核</title><style>{CSS}</style><main><header><h1>T₂ 谱读点与复核</h1><nav>
<a href="T2_results.xlsx" download>下载 Excel</a><a href="points.csv" download>逐点表</a>
<a href="overview.csv" download>汇总表</a><a href="batch.json">全部记录</a></nav></header>
<p>{num} 张图片，共 {len(summaries)} 条处理记录，其中 {review} 条需要复核或补充条件。点击图像可切换原图与叠加图。</p>
<div class="legend"><span><i style="background:#0090b7"></i>初始黑线</span><span><i style="background:#bf1da3"></i>结束红线</span>
<span><i style="border-top:3px dashed #d87600"></i>重合估计或短缺口插值</span><small>请先核对图例、坐标范围及量纲。</small></div>
<section class="plates">"""
    html += "".join(plate(root, s) for s in summaries)
    html += '</section><h3>按弛豫时间分区核算</h3><div class="scroll"><table><thead><tr>'
    for h in [
        "图序 / 分图",
        "区间 / ms",
        "初始面积",
        "结束面积",
        "面积差",
        "区内减少比例 / %",
        "全谱贡献 / 百分点",
        "区间复核",
    ]:
        html += f"<th>{h}</th>"
    html += "</tr></thead><tbody>"
    for s in summaries:
        for r in s.get("regions", []):
            vals = [
                f"{s['file_index']:02d} / {s['panel']:02d}",
                f"{r['start_ms']:g}–{r['end_ms']:g}",
            ] + [fmt(r[k]) for k in ["initial", "final", "delta", "local_pct", "contribution_pp"]]
            html += "<tr>" + "".join("<td>" + v + "</td>" for v in vals)
            html += '<td class="warning">' + r["quality"] + "</td></tr>"
    html += """</tbody></table></div><footer><p>减少比例 = (1 − 结束谱面积 / 初始谱面积) × 100%。对数横轴使用 log₁₀(T₂/ms) 积分，线性横轴使用 T₂ 积分。分区按时间划分。</p>
<p>区内减少比例以该区初始面积为分母。全谱贡献以初始全谱面积为分母。破折号表示缺少数据或分母为零。估计点、短缺口和基线处理详见逐点表。</p>
<p>本页采用图像数字化近似值。谱面积变化不能单独确定实际采收率。保存或转发本页时请保留整个结果文件夹。</p></footer></main></html>"""
    (root / "index.html").write_text(html, encoding="utf8")
