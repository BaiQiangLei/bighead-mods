#!/usr/bin/env python3
"""bighead-mods 图形操作界面（Vodka 深色紫粉风格，tkinter 仅标准库 + 内嵌图标）。"""

import base64
import ctypes
import copy
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

import install as core
import icon_data


# ---- Vodka Continued 风格色板 ----
BG_DEEP = "#0c0817"
BG_HEADER = "#26124b"
BG_CARD = "#150e26"
BG_CARD_ALT = "#1b1232"
BG_PILL = "#251a3e"
BG_PILL_HOV = "#31234f"
BORDER = "#2d1f4b"
PINK = "#f75b9e"
PINK_BRIGHT = "#ff77b4"
PINK_DARK = "#c93d7d"
TEXT = "#f4f0ff"
MUTED = "#b4a7d4"
MINT = "#8ce8c3"
DIM = "#8d80ad"

TTL = 15 * 60


def cfg_dir() -> Path:
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "bighead-mods"


def cfg_path() -> Path:
    return cfg_dir() / "config.json"


def load_json(p: Path) -> dict:
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_json(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def norm_ver(s) -> str:
    s = str(s or "").strip().lstrip("vV")
    if s.endswith("-compat"):
        s = s[:-7]
    return s


def paint_round_rect(c, x1, y1, x2, y2, r, fill):
    r = max(1, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    c.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline="", width=0)
    c.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, outline="", width=0)
    for x0, y0, start in ((x1, y1, 90), (x2 - 2 * r, y1, 0), (x2 - 2 * r, y2 - 2 * r, 270), (x1, y2 - 2 * r, 180)):
        c.create_arc(x0, y0, x0 + 2 * r, y0 + 2 * r, start=start, extent=90, style="pieslice", fill=fill, outline="", width=0)


def rounded_points(x1, y1, x2, y2, r):
    r = max(1, min(r, (x2 - x1) // 2, (y2 - y1) // 2))
    return [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
            x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]


class PillButton(tk.Canvas):
    """自绘圆角胶囊按钮（支持 white / pink / dark 三种风格）。"""

    def __init__(self, parent, text, command=None, kind="dark", height=34, padx=20, font=None, parent_bg=None):
        self.kind = kind
        self.command = command
        self.text = text
        self.f = font or tkfont.Font(family="Microsoft YaHei UI", size=10, weight="bold")
        self.padx = padx
        self.h = height
        self.bg_c = parent_bg or BG_DEEP
        self.enabled = True
        self.hovered = False
        self.w = max(self.f.measure(text) + padx * 2, height)
        super().__init__(parent, width=self.w, height=self.h, bg=self.bg_c, highlightthickness=0, bd=0,
                         cursor="hand2")
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self._draw()

    def _colors(self):
        if not self.enabled:
            return "#2a223d", "#7a6f95"
        if self.kind == "white":
            return ("#ffffff" if not self.hovered else "#ffe6f2"), "#1a1028"
        if self.kind == "pink":
            return (PINK if not self.hovered else PINK_BRIGHT), "#1a1028"
        return (BG_PILL_HOV if self.hovered else BG_PILL), TEXT

    def _draw(self):
        self.delete("all")
        fill, fg = self._colors()
        paint_round_rect(self, 1, 1, self.w - 1, self.h - 1, self.h // 2 - 1, fill)
        self.create_text(self.w / 2, self.h / 2, text=self.text, font=self.f, fill=fg)

    def _enter(self, _e):
        self.hovered = True
        self._draw()

    def _leave(self, _e):
        self.hovered = False
        self._draw()

    def _click(self, _e):
        if self.enabled and self.command:
            self.command()

    def configure_state(self, enabled=True, kind=None):
        self.enabled = enabled
        if kind:
            self.kind = kind
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()


class Switch(tk.Canvas):
    """自绘粉色开关（参照图 1 右侧粉色 Toggle）。"""

    def __init__(self, parent, label, variable, parent_bg=BG_DEEP):
        super().__init__(parent, width=220, height=30, bg=parent_bg, highlightthickness=0, bd=0, cursor="hand2")
        self.var = variable
        self.label = label
        self.h = 24
        self.track_w = 44
        self.track_x = 12
        self.bind("<Button-1>", self._toggle)
        self.var.trace_add("write", lambda *_: self.draw())
        self.draw()

    def draw(self):
        self.delete("all")
        on = bool(self.var.get())
        y0 = (30 - self.h) // 2
        ty0 = y0 + 2
        th = self.h - 4
        fill = PINK if on else "#33245a"
        paint_round_rect(self, self.track_x, ty0, self.track_x + self.track_w, ty0 + th, th // 2 - 1, fill)
        r = th // 2 - 2
        cx = self.track_x + self.track_w - r - 3 if on else self.track_x + r + 3
        self.create_oval(cx - r, ty0 + 1, cx + r, ty0 + th - 1, fill="#1c102c" if on else "#cbbde6", outline="")
        self.create_text(self.track_x + self.track_w + 10, 15, text=self.label, anchor="w",
                         font=tkfont.Font(family="Microsoft YaHei UI", size=10), fill=TEXT)

    def _toggle(self, _e):
        self.var.set(not bool(self.var.get()))


def detect_local_versions(entries: list[dict], target: Path | None, state: dict) -> dict[str, str]:
    """按清单 local_rules 取真实版本号，绝不返回「已装」。"""
    res: dict[str, str] = {}
    pe_jobs = []  # (mid, path)
    for e in entries:
        mid = e["id"]
        if target and target.is_dir() and state.get(mid, {}).get("version"):
            res[mid] = str(state[mid]["version"])
            continue
        found = None
        if target and target.is_dir():
            for rule in e.get("local_rules", []):
                p = target / rule["path"]
                kind = rule["kind"]
                try:
                    if kind == "pe":
                        if p.is_file():
                            pe_jobs.append((mid, p))
                            break
                    elif kind == "json":
                        if p.is_file():
                            v = json.loads(p.read_text(encoding="utf-8", errors="replace")).get(rule["key"])
                            if v:
                                found = str(v)
                                break
                    elif kind == "text_re":
                        if p.is_file():
                            m = re.search(rule["pattern"], p.read_text(encoding="utf-8", errors="replace"), re.M)
                            if m:
                                found = m.group(1).strip()
                                break
                    elif kind == "bin_re":
                        if p.is_file():
                            m = re.search(rule["pattern"].encode("latin-1"), p.read_bytes())
                            if m:
                                found = m.group(1).decode("ascii")
                                break
                    elif kind == "tsv_count":
                        if p.is_file():
                            n = sum(1 for l in p.read_text(encoding="utf-8", errors="replace").splitlines()
                                    if "\t" in l and not l.startswith("#"))
                            found = f"{n} 条"
                            break
                    elif kind == "sha_map":
                        if p.is_file():
                            h = hashlib.sha256(p.read_bytes()).hexdigest()
                            v = rule["map"].get(h)
                            if v:
                                found = v
                                break
                except Exception:
                    continue
            if found is None:
                det = e.get("detect", [])
                if det and all((target / r).exists() for r in det):
                    found = "未知版本"
        res[mid] = found or "未安装"

    if pe_jobs:
        # 去重路径批量查 PowerShell
        uniq_paths = list(dict.fromkeys(p for _, p in pe_jobs))
        ps = "$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + ";".join(
            f"Write-Output ('{i}|' + (Get-Item -LiteralPath '{str(p).replace(chr(39), chr(39)*2)}').VersionInfo.FileVersion)"
            for i, p in enumerate(uniq_paths)
        )
        out_map = {}
        try:
            r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            for line in r.stdout.splitlines():
                if "|" in line:
                    a, b = line.split("|", 1)
                    if a.strip().isdigit():
                        out_map[uniq_paths[int(a.strip())]] = b.strip()
        except Exception:
            pass
        for mid, p in pe_jobs:
            v = out_map.get(p, "")
            res[mid] = v if v else "未知版本"
    return res


class App(tk.Tk):
    def __init__(self, smoke=False):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        super().__init__()
        self.title("bighead-mods")
        self.geometry("1060x880")
        self.minsize(920, 680)
        self.configure(bg=BG_DEEP)
        self._setup_icon()
        self.cfg = load_json(cfg_path())
        self.online_cache = load_json(cfg_dir() / "online-cache.json")
        self.local_versions = {}
        self.online_versions = {}
        self.online_err = {}
        self.resolved = {}
        self.queue = queue.Queue()
        self.manifest = None
        self.base_dir = Path.cwd()
        self.entries = []
        self.checked = {}
        self.busy = False
        self.filter_mode = "全部"

        self._style_ttk()
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(100, self._drain)
        if not smoke:
            self.after(200, self.refresh_manifest)

    def _setup_icon(self):
        try:
            ico_path = Path(tempfile.gettempdir()) / "bighead-mods-b.ico"
            ico_path.write_bytes(base64.b64decode(icon_data.ICON_ICO_B64))
            self.iconbitmap(str(ico_path))
        except Exception:
            pass
        try:
            self.logo_img = tk.PhotoImage(data=base64.b64encode(base64.b64decode(icon_data.ICON_PNG_B64)))
            self.logo_small = tk.PhotoImage(data=icon_data.ICON_PNG_64_B64).subsample(2, 2)  # 32x32
        except Exception:
            self.logo_small = None

    def _style_ttk(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("Treeview", background=BG_CARD, fieldbackground=BG_CARD, foreground=TEXT,
                     borderwidth=0, relief="flat", rowheight=32,
                     font=("Microsoft YaHei UI", 10))
        st.map("Treeview", background=[("selected", "#3a2154")], foreground=[("selected", "#ffffff")])
        st.configure("Treeview.Heading", background="#1f1438", foreground="#efe9ff",
                     borderwidth=0, relief="flat", padding=(4, 7),
                     font=("Microsoft YaHei UI", 10, "bold"))
        st.map("Treeview.Heading", background=[("active", "#2d1d4b")])
        st.configure("TScrollbar", background="#2b1d4a", troughcolor=BG_DEEP, bordercolor=BG_DEEP,
                     arrowcolor=MUTED, darkcolor="#2b1d4a", lightcolor="#2b1d4a")
        st.map("TScrollbar", background=[("active", "#4a326f")])

    def _card_frame(self, parent):
        return tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, bd=0)

    def _entry_row(self, parent, row, label, var, placeholder_btn=None):
        tk.Label(parent, text=label, bg=BG_CARD, fg=TEXT, anchor="w",
                 font=tkfont.Font(family="Microsoft YaHei UI", size=10)).grid(row=row, column=0, sticky="w",
                                                                            padx=(12, 8), pady=6)
        e = tk.Entry(parent, textvariable=var, bg="#1d1435", fg=TEXT, insertbackground=PINK,
                     relief="flat", highlightthickness=1, highlightbackground=BORDER,
                     highlightcolor=PINK, font=tkfont.Font(family="Microsoft YaHei UI", size=10))
        e.grid(row=row, column=1, sticky="ew", padx=4, pady=6, ipady=5)
        return e

    def _build(self):
        # ---- 顶部紫色导航栏（图标 + 标题 + 中央胶囊页签）----
        hdr = tk.Frame(self, bg=BG_HEADER, height=66)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        left = tk.Frame(hdr, bg=BG_HEADER)
        left.pack(side="left", padx=18)
        if self.logo_small:
            tk.Label(left, image=self.logo_small, bg=BG_HEADER, bd=0).pack(side="left", padx=(0, 10))
        tk.Label(left, text="bighead-mods", bg=BG_HEADER, fg=TEXT,
                 font=tkfont.Font(family="Segoe UI", size=15, weight="bold")).pack(side="left")

        nav = tk.Frame(hdr, bg=BG_HEADER)
        nav.pack(side="left", expand=True)
        self.nav_mods = PillButton(nav, "模组管理", command=lambda: self._show_tab("mods"), kind="white", height=36, parent_bg=BG_HEADER)
        self.nav_help = PillButton(nav, "使用说明", command=lambda: self._show_tab("help"), kind="dark", height=36, parent_bg=BG_HEADER)
        self.nav_mods.pack(side="left", padx=8)
        self.nav_help.pack(side="left", padx=8)

        # 顶部右侧极客小胶囊
        PillButton(hdr, "刷新", command=self.refresh_manifest, kind="dark", height=30, padx=14, parent_bg=BG_HEADER).pack(side="right", padx=18)
        tk.Frame(self, bg="#3b1d68", height=2).pack(fill="x")

        # ---- 内容容器：主视图 / 帮助视图 ----
        self.container = tk.Frame(self, bg=BG_DEEP)
        self.container.pack(fill="both", expand=True)
        self.main_view = tk.Frame(self.container, bg=BG_DEEP)
        self.help_view = tk.Frame(self.container, bg=BG_DEEP)
        self.main_view.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.help_view.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.main_view.lift()

        # ---- 主视图：子导航（粉色下划线筛选）----
        self.filter_bar = tk.Canvas(self.main_view, height=42, bg=BG_DEEP, highlightthickness=0, bd=0)
        self.filter_bar.pack(fill="x", padx=16, pady=(6, 2))
        self.filter_bar.bind("<Button-1>", self._filter_click)
        self.filter_items = ["全部", "已勾选", "可更新"]

        # ---- 路径与设置卡片（两行紧凑布局）----
        card = self._card_frame(self.main_view)
        card.pack(fill="x", padx=14, pady=4)
        card.columnconfigure(1, weight=1)
        self.target_var = tk.StringVar(value=self.cfg.get("target", ""))
        self.proxy_var = tk.StringVar(value=self.cfg.get("proxy", ""))
        self.manifest_var = tk.StringVar(value=self.cfg.get("manifest_src", ""))
        self._entry_row(card, 0, "安装目录", self.target_var)
        tk.Label(card, text="代理(可选)", bg=BG_CARD, fg=TEXT,
                 font=tkfont.Font(family="Microsoft YaHei UI", size=10)).grid(row=1, column=0, sticky="w", padx=(12, 8), pady=6)
        row1 = tk.Frame(card, bg=BG_CARD)
        row1.grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        row1.columnconfigure(1, weight=1)
        tk.Entry(row1, textvariable=self.proxy_var, bg="#1d1435", fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground=BORDER,
                 highlightcolor=PINK, font=("Microsoft YaHei UI", 10), width=20).grid(row=0, column=0, sticky="w", ipady=4)
        tk.Label(row1, text="   清单地址", bg=BG_CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 10)).grid(row=0, column=1, sticky="w")
        # 第二行分两段: 代理(左) + 清单地址(右占满)
        tk.Label(card, text="  ", bg=BG_CARD).grid(row=1, column=2, padx=12)

        # 更简洁的两行: 用嵌套子框实现行1=代理+清单地址并排
        row1.destroy()
        r1 = tk.Frame(card, bg=BG_CARD)
        r1.grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        r1.columnconfigure(2, weight=1)
        tk.Entry(r1, textvariable=self.proxy_var, bg="#1d1435", fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground=BORDER,
                 highlightcolor=PINK, font=("Microsoft YaHei UI", 10)).grid(row=0, column=0, sticky="ew", ipady=4, ipadx=6)
        tk.Label(r1, text="   清单地址 ", bg=BG_CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 10)).grid(row=0, column=1, sticky="w")
        tk.Entry(r1, textvariable=self.manifest_var, bg="#1d1435", fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground=BORDER,
                 highlightcolor=PINK, font=("Microsoft YaHei UI", 10)).grid(row=0, column=2, sticky="ew", ipady=4)
        r1.columnconfigure(0, minsize=170)
        r1.columnconfigure(0, weight=1)
        r1.columnconfigure(2, weight=3)
        PillButton(card, "浏览…", command=self.pick_target, kind="dark", height=30, parent_bg=BG_CARD).grid(row=0, column=2, padx=(4, 12))
        PillButton(card, "刷新版本", command=self.refresh_manifest, kind="pink", height=30, parent_bg=BG_CARD).grid(row=1, column=2, padx=(4, 12))

        # ---- 胶囊工具行 ----
        bar = tk.Frame(self.main_view, bg=BG_DEEP)
        bar.pack(fill="x", padx=14, pady=(8, 4))
        PillButton(bar, "全选", command=lambda: self._set_all(True), kind="dark", height=30).pack(side="left", padx=(0, 6))
        PillButton(bar, "全不选", command=lambda: self._set_all(False), kind="dark", height=30).pack(side="left", padx=6)
        PillButton(bar, "指定本地包…", command=self.pick_local_override, kind="dark", height=30).pack(side="left", padx=6)
        PillButton(bar, "清除覆盖", command=self.clear_override, kind="dark", height=30).pack(side="left", padx=6)
        self.force_var = tk.BooleanVar(value=False)
        Switch(bar, "强制重装", self.force_var, parent_bg=BG_DEEP).pack(side="right")

        # ---- 底部粉色主按钮条（先占位在底部）----
        bot = tk.Frame(self.main_view, bg="#1b1033", height=64)
        bot.pack(side="bottom", fill="x")
        bot.pack_propagate(False)
        tk.Label(bot, text="v0.4", bg="#1b1033", fg=MUTED,
                 font=tkfont.Font(family="Segoe UI", size=10, weight="bold")).pack(side="left", padx=(20, 8))
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(bot, textvariable=self.status_var, bg="#1b1033", fg=TEXT,
                 font=tkfont.Font(family="Microsoft YaHei UI", size=10, weight="bold")).pack(side="left")
        self.btn_main = PillButton(bot, "▶  安装/更新选中", command=lambda: self.run_selected(False),
                                   kind="pink", height=42, padx=30, parent_bg="#1b1033")
        self.btn_main.pack(side="right", padx=(8, 18), pady=11)
        self.btn_all = PillButton(bot, "安装勾选项", command=lambda: self.run_selected(True),
                                  kind="dark", height=42, padx=22, parent_bg="#1b1033")
        self.btn_all.pack(side="right", padx=8, pady=11)

        # ---- 日志区（底部栏上方）----
        logc = self._card_frame(self.main_view)
        logc.pack(side="bottom", fill="x", padx=14, pady=(2, 6))
        self.log_text = tk.Text(logc, height=4, wrap="word", state="disabled", bg="#0e0920", fg="#d9cff2",
                                insertbackground=PINK, relief="flat", highlightthickness=0,
                                font=("Consolas", 9), padx=10, pady=6)
        self.log_text.pack(side="left", fill="both", expand=True)

        # ---- Mod 列表（占据剩余空间）----
        mid = self._card_frame(self.main_view)
        mid.pack(fill="both", expand=True, padx=14, pady=(2, 4))
        inner = tk.Frame(mid, bg=BG_CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        inner.rowconfigure(0, weight=1)
        inner.columnconfigure(0, weight=1)
        cols = ("check", "name", "local", "online", "src", "status")
        self.tree = ttk.Treeview(inner, columns=cols, show="headings", selectmode="extended", height=10)
        heads = {"check": ("安装", 56), "name": ("Mod 名称", 270), "local": ("本地版本", 96),
                 "online": ("上线版本", 96), "src": ("来源", 110), "status": ("状态", 100)}
        for c, (txt, w) in heads.items():
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor="center" if c != "name" else "w", minwidth=40, stretch=False)
        self.tree.column("name", stretch=True)
        self.tree.tag_configure("ok", foreground=MINT)
        self.tree.tag_configure("upd", foreground=PINK_BRIGHT)
        self.tree.tag_configure("dim", foreground=DIM)
        sb = ttk.Scrollbar(inner, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<Double-1>", self._toggle_click)
        self.tree.bind("<space>", self._toggle_key)

        # ---- 帮助视图 ----
        hc = self._card_frame(self.help_view)
        hc.pack(fill="both", expand=True, padx=16, pady=14)
        ht = tk.Text(hc, bg=BG_CARD, fg=TEXT, relief="flat", wrap="char", padx=18, pady=16,
                     font=tkfont.Font(family="Microsoft YaHei UI", size=10), spacing3=6)
        ht.pack(fill="both", expand=True)
        ht.insert("1.0",
                  "bighead-mods 使用说明\n\n"
                  "1. 安装目录：选择你的启动器所在文件夹（如 C:\\game\\gta6\\vodka-continued-win64-1.0.2）。\n\n"
                  "2. 列表操作：双击或按空格勾选/取消勾选；上方子标签「全部 / 已勾选 / 可更新」可快速筛选。\n\n"
                  "3. 本地版本：直接读取本机文件里的真实版本号（如 PE 版本、清单 json、更新报告、日志行数等），不显示笼统的“已装”。\n\n"
                  "4. 上线版本：自动查询官方 GitHub Releases 或官方 Forgejo 最新版（缓存 15 分钟）；勾选的 Mod 安装时直接拉官方最新包并校验 SHA-256。\n\n"
                  "5. 本地包缺失时：先在列表中单击选中一行，再点上方「指定本地包…」，选择 zip 或文件夹（会记住路径）。\n\n"
                  "6. 清单地址：留空默认使用 GitHub 上的官方清单；也可以填对象存储（OSS / R2）上的 manifest.json 直链。\n\n"
                  "7. 代理：如果 GitHub 直连超时，可在此填 http://127.0.0.1:端口 或 socks5://127.0.0.1:端口。")
        ht.configure(state="disabled")
        self._draw_filter_tabs()

    def _show_tab(self, tab: str):
        if tab == "mods":
            self.main_view.lift()
            self.nav_mods.configure_state(kind="white")
            self.nav_help.configure_state(kind="dark")
        else:
            self.help_view.lift()
            self.nav_mods.configure_state(kind="dark")
            self.nav_help.configure_state(kind="white")

    def _draw_filter_tabs(self):
        c = self.filter_bar
        c.delete("all")
        x = 8
        f = tkfont.Font(family="Microsoft YaHei UI", size=11, weight="bold")
        fm = tkfont.Font(family="Microsoft YaHei UI", size=10)
        self._filter_boxes = []
        for name in self.filter_items:
            active = name == self.filter_mode
            txt = name
            font = f if active else fm
            w = font.measure(txt) + 24
            c.create_text(x + 12, 18, text=txt, anchor="w", font=font, fill=TEXT if active else MUTED)
            if active:
                c.create_rectangle(x + 4, 34, x + 4 + font.measure(txt) + 16, 37, fill=PINK, outline="")
            self._filter_boxes.append((x, x + w + 8, name))
            x += w + 18
        # 右侧小圆点计数
        c.create_oval(x - 4, 15, x + 6, 25, fill=PINK, outline="")

    def _filter_click(self, event):
        for x1, x2, name in getattr(self, "_filter_boxes", []):
            if x1 <= event.x <= x2:
                self.filter_mode = name
                self._draw_filter_tabs()
                self._apply_filter()
                return

    def _apply_filter(self):
        for e in self.entries:
            mid = e["id"]
            if not self.tree.exists(mid):
                continue
            loc = self.local_versions.get(mid, "…")
            onl = self.online_versions.get(mid, "…")
            show = True
            if self.filter_mode == "已勾选":
                show = self.checked.get(mid, False)
            elif self.filter_mode == "可更新":
                show = (loc not in ("未安装", "…") and onl not in ("查询中…", "获取失败", "…")
                        and not loc.endswith("条") and loc != "未知版本"
                        and norm_ver(loc) != norm_ver(onl))
            if show:
                if not self.tree.exists(mid) or mid not in self.tree.get_children(""):
                    self.tree.insert("", "end", iid=mid)
            else:
                if self.tree.exists(mid):
                    self.tree.delete(mid)

    def log(self, msg: str):
        self.queue.put(("log", msg))

    def _drain(self):
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "log":
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", payload + "\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
                elif kind == "manifest":
                    self.manifest, self.base_dir = payload
                    self._reload_table()
                    self._start_local_scan()
                    self._start_online_fetch()
                elif kind == "online":
                    mid, info = payload
                    self.online_versions[mid] = info["version"]
                    if "url" in info:
                        self.online_err.pop(mid, None)
                        self.online_cache[mid] = {**info, "ts": time.time()}
                        self.resolved[mid] = info
                    else:
                        self.online_err[mid] = info.get("err", "查询失败")
                    self._refresh_status_column()
                elif kind == "local":
                    self.local_versions = payload
                    self._refresh_status_column()
                elif kind == "done":
                    self.busy = False
                    self.btn_main.configure_state(True)
                    self.btn_all.configure_state(True)
                    self.status_var.set(payload)
                    self._start_local_scan()
        except queue.Empty:
            pass
        self.after(100, self._drain)

    def _save_cfg(self):
        self.cfg["target"] = self.target_var.get().strip()
        self.cfg["proxy"] = self.proxy_var.get().strip()
        self.cfg["manifest_src"] = self.manifest_var.get().strip()
        save_json(cfg_path(), self.cfg)

    def _close(self):
        self._save_cfg()
        save_json(cfg_dir() / "online-cache.json", self.online_cache)
        self.destroy()

    def pick_target(self):
        d = filedialog.askdirectory(title="选择 VODKA 启动器所在文件夹")
        if d:
            self.target_var.set(d)
            self._save_cfg()
            self._start_local_scan()

    def refresh_manifest(self):
        self._save_cfg()
        proxy = self.proxy_var.get().strip()
        src = self.manifest_var.get().strip() or core.default_manifest_source()
        self.status_var.set("正在读取清单…")

        def work():
            try:
                manifest, base_dir = core.load_manifest(src, proxy)
                self.queue.put(("manifest", (manifest, base_dir)))
            except Exception:
                try:
                    manifest, base_dir = core.load_manifest(str(Path(__file__).resolve().parent / "manifest.json"), "")
                    self.queue.put(("manifest", (manifest, base_dir)))
                except Exception as e2:
                    self.queue.put(("log", f"[清单读取失败] {e2}"))
                    self.queue.put(("done", "清单读取失败"))

        threading.Thread(target=work, daemon=True).start()

    def _effective_local_entry(self, e: dict) -> dict:
        ov = self.cfg.get("overrides", {}).get(e["id"])
        if ov:
            e = copy.deepcopy(e)
            for k in ("url", "sha256", "repo", "release_api"):
                e.pop(k, None)
            e["path"] = ov
        return e

    def _reload_table(self):
        for i in self.tree.get_children(""):
            self.tree.delete(i)
        self.entries = core.order_mods(self.manifest.get("mods", []))
        overrides = self.cfg.setdefault("overrides", {})
        self.online_versions = {}
        self.online_err = {}
        self.resolved = {}
        for e in self.entries:
            self.checked[e["id"]] = bool(e.get("default_checked", True))
            tag = " ✓" if e["id"] in overrides else ""
            self.tree.insert("", "end", iid=e["id"], values=("☑" if self.checked[e["id"]] else "☐",
                             (e.get("name") or e["id"]) + tag, "…", "…", "", ""))
        for e in self.entries:
            mid = e["id"]
            cached = self.online_cache.get(mid)
            if mid in overrides:
                self.online_versions[mid] = str(e.get("version", "—"))
            elif cached and time.time() - cached.get("ts", 0) < TTL:
                self.online_versions[mid] = cached["version"]
                self.resolved[mid] = cached
            elif e.get("repo") or e.get("release_api"):
                self.online_versions[mid] = "查询中…"
            else:
                self.online_versions[mid] = str(e.get("version", "—"))
        self._apply_filter()
        self._refresh_status_column()

    def _start_online_fetch(self):
        proxy = self.proxy_var.get().strip()
        todo = []
        for e in self.entries:
            mid = e["id"]
            if not (e.get("repo") or e.get("release_api")) or mid in self.cfg.get("overrides", {}):
                continue
            cached = self.online_cache.get(mid)
            if cached and time.time() - cached.get("ts", 0) < TTL:
                continue
            todo.append((mid, dict(e)))
        if not todo:
            return

        def work():
            for mid, e in todo:
                try:
                    info = core.latest_release(e, proxy)
                    self.queue.put(("online", (mid, info)))
                except Exception as ex:
                    self.queue.put(("online", (mid, {"version": "获取失败", "err": str(ex)[:60]})))
                    self.log(f"[上线版本获取失败] {mid}: {ex}")
            save_json(cfg_dir() / "online-cache.json", self.online_cache)

        threading.Thread(target=work, daemon=True).start()

    def _start_local_scan(self):
        target_s = self.target_var.get().strip().strip('"')
        target = Path(target_s) if target_s else None
        entries = [self._effective_local_entry(e) for e in self.entries]
        # 本地覆盖过的条目 detect 可能仍指向原路径, 对覆盖项按 path 存在性简化
        for e in entries:
            if "path" in e and not e.get("detect"):
                p = Path(e["path"])
                e["detect"] = [str(p)] if p.is_absolute() else []

        def work():
            res = detect_local_versions(entries, target, core.load_state(target) if target and target.is_dir() else {})
            # 本地覆盖项: 源文件存在视为已指定包, 不作为本机已装判定; 仍按 detect/state 来
            self.queue.put(("local", res))

        threading.Thread(target=work, daemon=True).start()

    def _refresh_status_column(self):
        for e in self.entries:
            mid = e["id"]
            ee = self._effective_local_entry(e)
            loc = self.local_versions.get(mid, "…")
            onl = self.online_versions.get(mid, "…")
            if mid in self.cfg.get("overrides", {}):
                src_s = "本地指定"
            elif ee.get("url") or ee.get("repo") or ee.get("release_api"):
                src_s = "在线下载"
            else:
                src_s = core.source_state(ee, self.base_dir, None)

            tag = ""
            if loc == "未安装":
                st = "未安装"
                tag = "dim"
            elif onl in ("查询中…", "获取失败"):
                st = "查询中" if onl == "查询中…" else "已安装"
            elif loc.endswith("条") or loc == "未知版本":
                st = "已安装"
            elif norm_ver(loc) == norm_ver(onl):
                st = "已是最新"
                tag = "ok"
            else:
                st = "可更新"
                tag = "upd"

            vals = list(self.tree.item(mid, "values")) if self.tree.exists(mid) else ["", e.get("name", mid), "", "", "", ""]
            if self.tree.exists(mid):
                self.tree.item(mid, values=("☑" if self.checked.get(mid, False) else "☐", vals[1],
                                            loc, onl, src_s, st), tags=(tag,) if tag else ())

    def _set_all(self, val: bool):
        for e in self.entries:
            self.checked[e["id"]] = val
        self._refresh_status_column()

    def _toggle_iids(self, iids):
        for iid in iids:
            self.checked[iid] = not self.checked.get(iid, True)
        self._refresh_status_column()

    def _toggle_click(self, event):
        iid = self.tree.identify_row(event.y)
        if iid:
            self._toggle_iids([iid])

    def _toggle_key(self, _event):
        self._toggle_iids(self.tree.selection())

    def pick_local_override(self):
        sels = self.tree.selection()
        if not sels:
            messagebox.showinfo("提示", "先在列表里点击选中一行（再双击勾选）。", parent=self)
            return
        mid = sels[0]
        if messagebox.askyesno("本地包类型", "选【是】选择压缩包 .zip，选【否】选择本地文件夹。", parent=self):
            p = filedialog.askopenfilename(title="选择 mod 压缩包", filetypes=[("ZIP", "*.zip"), ("所有文件", "*.*")])
        else:
            p = filedialog.askdirectory(title="选择 mod 文件夹")
        if p:
            self.cfg.setdefault("overrides", {})[mid] = p
            self._save_cfg()
            self._reload_table()
            self._start_local_scan()

    def clear_override(self):
        for mid in self.tree.selection():
            self.cfg.get("overrides", {}).pop(mid, None)
        self._save_cfg()
        self._reload_table()
        self._start_local_scan()

    def run_selected(self, all_checked: bool):
        if self.busy:
            return
        target_s = self.target_var.get().strip().strip('"')
        target = Path(target_s)
        if not target_s or not target.is_dir():
            messagebox.showwarning("目录无效", "请先选择正确的 VODKA 安装文件夹。", parent=self)
            return
        if not self.manifest:
            messagebox.showinfo("提示", "清单还没读取成功，请先点“刷新版本”。", parent=self)
            return
        if all_checked:
            ids = [e["id"] for e in self.entries if self.checked.get(e["id"], False)]
        else:
            sels = list(self.tree.selection())
            ids = sels if sels else [e["id"] for e in self.entries if self.checked.get(e["id"], False)]
        if not ids:
            messagebox.showinfo("提示", "没有勾选任何 Mod。", parent=self)
            return

        base_entries = {e["id"]: self._effective_local_entry(e) for e in self.entries}
        resolved_map = dict(self.resolved)
        proxy = self.proxy_var.get().strip()
        force = self.force_var.get()
        self._save_cfg()
        self.busy = True
        self.btn_main.configure_state(False)
        self.btn_all.configure_state(False)
        self.status_var.set("正在执行…")

        def work():
            ok, failed = [], []
            st = core.load_state(target)
            ordered_ids = [e["id"] for e in core.order_mods(self.entries)]
            for mid in [m for m in ordered_ids if m in ids]:
                e = copy.deepcopy(base_entries[mid])
                if (e.get("repo") or e.get("release_api")) and mid not in self.cfg.get("overrides", {}):
                    info = resolved_map.get(mid)
                    try:
                        if not info or "url" not in info:
                            info = core.latest_release(e, proxy)
                    except Exception as ex:
                        self.log(f"[失败] {mid}: 获取线上版本失败 {ex}")
                        failed.append(mid)
                        continue
                    e["version"] = info["version"]
                    e["url"] = info["url"]
                    if info.get("sha256"):
                        e["sha256"] = info["sha256"]
                    for k in ("repo", "release_api", "asset", "asset_regex"):
                        e.pop(k, None)
                try:
                    core.install_one(e, target, st, self.base_dir, None, proxy,
                                     log=lambda s: self.log(s), force=force)
                    ok.append(mid)
                except Exception as ex:
                    self.log(f"[失败] {mid}: {ex}")
                    failed.append(mid)
            self.log(f"== 汇总: 成功 {len(ok)} 项 ({', '.join(ok) or '无'}); 失败 {len(failed)} 项 ({', '.join(failed) or '无'}) ==")
            self.queue.put(("done", f"完成 (成功 {len(ok)} / 失败 {len(failed)})"))

        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    smoke = "--smoke-test" in sys.argv
    app = App(smoke=smoke)
    if smoke:
        app.after(500, app.destroy)
    app.mainloop()
