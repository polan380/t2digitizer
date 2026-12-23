"""Tk desktop launcher for the offline digitizer."""

from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from argparse import ArgumentTypeError
from datetime import datetime
from pathlib import Path
from tkinter import filedialog as fd
from tkinter import messagebox as mb
from tkinter import ttk

from .batch import Options, collect, run_batch
from .cli import numbers, parse_box


class Window:
    def __init__(self, win, paths=()):
        self.win = win
        win.title("T₂ 谱读点与分区核算    ·    0.2")
        win.configure(bg="#f7faf9")
        win.minsize(760, 588)
        win.option_add("*Font", ("Microsoft YaHei UI", 10))
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            ".", font=("Microsoft YaHei UI", 10), background="#f7faf9", foreground="#18363c"
        )
        style.configure("TButton", background="#e5efed", borderwidth=0, padding=(11, 7))
        style.map("TButton", background=[("active", "#d6e7e4")])
        style.configure("Go.TButton", background="#08615e", foreground="white", padding=(23, 9))
        style.map("Go.TButton", background=[("disabled", "#789592"), ("active", "#054d50")])
        style.configure("TEntry", padding=5, fieldbackground="white")
        style.configure("TProgressbar", background="#167971", troughcolor="#dfe9e7", borderwidth=0)
        style.configure("Note.TLabel", foreground="#4a666d", font=("Microsoft YaHei UI", 9))
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 16, "bold"))
        self.paths = []
        self.folder = tk.StringVar()
        self.feedback = tk.StringVar(value="选取文件或文件夹后点击开始处理。")
        self.strict = tk.BooleanVar()
        self.auto_open = tk.BooleanVar(value=True)
        self.fields = {k: tk.StringVar() for k in ("xmin", "xmax", "ymax", "cuts", "boxes")}
        self.fields["cuts"].set("5,10,100")
        self.events = queue.Queue()
        pane = ttk.Frame(win, padding=(24, 16, 24, 18))
        pane.pack(fill="both", expand=True)
        pane.columnconfigure(0, weight=1)
        pane.rowconfigure(2, weight=1)
        top = ttk.Frame(pane)
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="T₂ 谱读点与分区核算", style="Title.TLabel").pack(side="left")
        ttk.Label(top, text="离线处理  /  黑线为初始谱，红线为结束谱", style="Note.TLabel").pack(
            side="right"
        )
        bar = ttk.Frame(pane)
        bar.grid(row=1, column=0, sticky="ew", pady=(13, 6))
        for label, cmd in [
            ("选择图片", self.pick),
            ("选择文件夹", self.pick_dir),
            ("清空", self.clear),
        ]:
            ttk.Button(bar, text=label, command=cmd).pack(side="left", padx=(0, 8))
        self.counter = ttk.Label(bar, text="0 张图片")
        self.counter.pack(side="right")
        panel = ttk.Frame(pane)
        panel.grid(row=2, column=0, sticky="nsew", pady=(0, 11))
        self.listbox = tk.Listbox(
            panel,
            height=4,
            borderwidth=0,
            highlightthickness=1,
            highlightbackground="#d2e2df",
            background="white",
            activestyle="none",
            foreground="#18363c",
            selectbackground="#d8efea",
            selectforeground="#13353c",
        )
        scroll = ttk.Scrollbar(panel, orient="vertical", command=self.listbox.yview)
        scroll.pack(side="right", fill="y")
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        ttk.Label(
            pane,
            text="自动识别对数横轴与从零开始的线性纵轴。量程留空时按每幅图的刻度推断。",
            style="Note.TLabel",
        ).grid(row=3, column=0, sticky="w")
        axes = ttk.Frame(pane)
        axes.grid(row=4, column=0, sticky="ew", pady=(7, 7))
        for j, (k, title) in enumerate(
            [
                ("xmin", "横轴下限 / ms"),
                ("xmax", "横轴上限 / ms"),
                ("ymax", "纵轴上限（可逐图）"),
                ("cuts", "分界值 / ms"),
            ]
        ):
            axes.columnconfigure(j, weight=1)
            ttk.Label(axes, text=title).grid(row=0, column=j, sticky="w")
            ttk.Entry(axes, textvariable=self.fields[k], width=16).grid(
                row=1, column=j, sticky="ew", padx=(0, 9 if j != 3 else 0)
            )
        ttk.Label(
            pane,
            text="纵轴可填一个通用值，或按分图顺序填 240,160。手动参数应用于所选全部图片。",
            style="Note.TLabel",
        ).grid(row=5, column=0, sticky="w")
        controls = ttk.Frame(pane)
        controls.grid(row=6, column=0, sticky="ew", pady=(10, 8))
        controls.columnconfigure(1, weight=1)
        ttk.Label(controls, text="手动设框").grid(row=0, column=0, sticky="w", padx=(0, 9))
        ttk.Entry(controls, textvariable=self.fields["boxes"]).grid(row=0, column=1, sticky="ew")
        ttk.Label(controls, text="  可留空。左,上,右,下，多框以 | 分隔", style="Note.TLabel").grid(
            row=0, column=2
        )
        ttk.Label(controls, text="结果位置").grid(row=1, column=0, sticky="w", pady=6)
        ttk.Entry(controls, textvariable=self.folder).grid(row=1, column=1, sticky="ew", pady=6)
        ttk.Button(controls, text="更换位置", command=self.set_dir).grid(
            row=1, column=2, sticky="e"
        )
        toggles = ttk.Frame(pane)
        toggles.grid(row=7, column=0, sticky="ew")
        ttk.Checkbutton(
            toggles, text="严格模式 · 重合峰留空，不借用另一条曲线", variable=self.strict
        ).pack(side="left")
        ttk.Checkbutton(toggles, text="完成后打开核验页", variable=self.auto_open).pack(
            side="right"
        )
        self.progress = ttk.Progressbar(pane, mode="determinate", length=520)
        self.progress.grid(row=8, column=0, sticky="ew", pady=(16, 10))
        bottom = ttk.Frame(pane)
        bottom.grid(row=9, column=0, sticky="ew")
        self.go = ttk.Button(bottom, text="开始处理", style="Go.TButton", command=self.begin)
        self.go.pack(side="right")
        self.open = ttk.Button(bottom, text="查看结果", command=self.open_result, state="disabled")
        self.open.pack(side="right", padx=9)
        ttk.Label(bottom, textvariable=self.feedback, wraplength=436).pack(side="left")
        self.add(paths)
        self.active = False
        win.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if self.active:
            mb.showinfo("正在处理", "请等当前批次导出完成。")
        else:
            self.win.destroy()

    def add(self, paths):
        for p in collect(paths):
            if p not in self.paths:
                self.paths.append(p)
                self.listbox.insert(
                    "end", f"  {len(self.paths):03d}     {p.name}      ·      {p.parent}"
                )
        if self.paths and not self.folder.get():
            self.folder.set(str(self.paths[0].parent))
        self.counter.configure(text=f"{len(self.paths)} 张图片")

    def pick(self):
        self.add(
            fd.askopenfilenames(
                title="选择 T₂ 谱原图",
                filetypes=[("图像", "*.png *.jpeg *.jpg *.tif *.tiff *.webp *.bmp")],
            )
        )

    def pick_dir(self):
        path = fd.askdirectory(title="选取图片所在目录（仅读取当前层）")
        if path:
            self.add([path])

    def set_dir(self):
        path = fd.askdirectory(title="选择结果保存位置")
        if path:
            self.folder.set(path)

    def clear(self):
        self.listbox.delete(0, "end")
        self.paths.clear()
        self.folder.set("")
        self.counter.configure(text="0 张图片")

    def options(self):
        f = {k: t.get().strip() for k, t in self.fields.items()}
        o = Options(
            xmin=float(f["xmin"]) if f["xmin"] else None,
            xmax=float(f["xmax"]) if f["xmax"] else None,
            ymax=numbers(f["ymax"]),
            cuts=numbers(f["cuts"]),
            strict=self.strict.get(),
            boxes=tuple(parse_box(b) for b in f["boxes"].split("|") if b.strip()),
        )
        o.validate()
        return o

    def begin(self):
        if not self.paths or not self.folder.get().strip():
            return mb.showwarning("请补充输入", "请选择原图和结果位置。")
        try:
            opts = self.options()
        except (ValueError, TypeError, ArgumentTypeError) as e:
            return mb.showerror("参数有误", str(e))
        dest = Path(self.folder.get()) / datetime.now().strftime("T2结果_%Y%m%d_%H%M%S")
        files = self.paths.copy()
        self.go.configure(state="disabled")
        self.active = True
        self.progress.configure(value=0, maximum=len(files))
        self.feedback.set("正在读取图片…")

        def task():
            try:
                result = run_batch(
                    files, dest, opts, lambda i, n, f: self.events.put(("step", (i, n, f)))
                )
                self.events.put(("done", result))
            except Exception as e:  # noqa: BLE001 - relay worker errors to the main UI
                self.events.put(("error", str(e)))

        threading.Thread(target=task, daemon=True).start()
        self.win.after(100, self.poll)

    def poll(self):
        while not self.events.empty():
            kind, data = self.events.get()
            if kind == "step":
                i, n, f = data
                self.feedback.set(f"正在处理 {i} / {n}　{f[:22]}")
                self.progress.configure(value=i - 1)
            else:
                self.go.configure(state="normal")
                self.active = False
                if kind == "error":
                    self.feedback.set("未完成，请检查输入和输出位置。")
                    mb.showerror("导出失败", data)
                else:
                    self.result, summaries = data
                    self.progress.configure(value=self.progress["maximum"])
                    review = sum(s["qc"] != "digitized" for s in summaries)
                    self.feedback.set(
                        f"导出 {len(summaries)} 条记录，{review} 条需核对。请查看核验页和 Excel。"
                    )
                    self.open.configure(state="normal")
                    if self.auto_open.get():
                        webbrowser.open((self.result.resolve() / "index.html").as_uri())
                return
        self.win.after(100, self.poll)

    def open_result(self):
        if os.name == "nt":
            os.startfile(self.result)
        else:
            webbrowser.open(self.result.resolve().as_uri())


def launch(paths=()):
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.SetProcessDPIAware()
    win = tk.Tk()
    Window(win, paths)
    win.mainloop()


if __name__ == "__main__":
    launch(sys.argv[1:])
