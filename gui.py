#!/usr/bin/env python3
"""bighead-mods 图形操作界面（Vodka 深色紫粉风格，4K 抗锯齿圆角）。"""

import base64
import copy
import ctypes
import hashlib
import io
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

from PIL import Image, ImageDraw, ImageTk

import install as core
import icon_data


BG_DEEP = "#0d0819"
BG_HEADER = "#28124f"
BG_NAV_BOX = "#170b2e"
BG_CARD = "#160e29"
BG_CARD_ALT = "#1b1233"
BG_PILL = "#271b43"
BG_PILL_HOV = "#342556"
BORDER = "#25183f"
PINK = "#f75b9e"
PINK_BRIGHT = "#ff77b4"
TEXT = "#f5f0ff"
MUTED = "#b6a8d8"
MINT = "#8ce8c3"
DIM = "#8d80ad"

TTL = 15 * 60
UI_SCALE = 1.0


def S(v):
    return int(round(v * UI_SCALE))


def enable_dpi_awareness():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def colorref(hex_s: str) -> int:
    hex_s = hex_s.lstrip("#")
    r, g, b = int(hex_s[0:2], 16), int(hex_s[2:4], 16), int(hex_s[4:6], 16)
    return r | (g << 8) | (b << 16)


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


_PILL_IMGS = {}


def pill_photo(w: int, h: int, fill_hex: str, bg_hex: str):
    """Pillow 4x 超采样抗锯齿圆角胶囊背景 + 外圈同色打底避免锯齿毛边。"""
    key = (int(w), int(h), fill_hex.lower(), bg_hex.lower())
    if key in _PILL_IMGS:
        return _PILL_IMGS[key]
    ss = 4
    W, H = max(4, w * ss), max(4, h * ss)
    im = Image.new("RGBA", (W, H), bg_hex)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((ss * 1, ss * 1, W - ss - 1, H - ss - 1), radius=max(4, (H - 2 * ss) // 2), fill=fill_hex)
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    ph = ImageTk.PhotoImage(im)
    _PILL_IMGS[key] = ph
    return ph


class PillButton(tk.Canvas):
    def __init__(self, parent, text, command=None, kind="dark", height=36, padx=22, font=None, parent_bg=None):
        self.kind = kind
        self.command = command
        self.f = font or tkfont.Font(family="Microsoft YaHei UI", size=10, weight="bold")
        self.padx = S(padx)
        self.h = S(height)
        self.bg_c = parent_bg or BG_DEEP
        self.enabled = True
        self.hovered = False
        self.txt = text
        self.w = max(self.f.measure(text) + self.padx * 2, self.h)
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
            return ("#ffffff" if not self.hovered else "#ffe4f1"), "#1a1028"
        if self.kind == "pink":
            return (PINK if not self.hovered else PINK_BRIGHT), "#1a1028"
        if self.kind == "nav":
            return ("#2d1e4f" if self.hovered else BG_NAV_BOX), TEXT
        return (BG_PILL_HOV if self.hovered else BG_PILL), TEXT

    def _draw(self):
        self.delete("all")
        fill, fg = self._colors()
        bg = BG_NAV_BOX if self.kind == "nav" else self.bg_c
        ph = pill_photo(self.w, self.h, fill, bg)
        self._ph = ph
        self.create_image(0, 0, anchor="nw", image=ph)
        self.create_text(self.w / 2, self.h / 2 + S(1), text=self.txt, font=self.f, fill=fg)

    def set_text(self, t):
        self.txt = t
        nw = max(self.f.measure(t) + self.padx * 2, self.h)
        self.w = nw
        self.configure(width=nw)
        self._draw()

    def _enter(self, _e):
        self.hovered = True
        self._draw()

    def _leave(self, _e):
        self.hovered = False
        self._draw()

    def _click(self, _e):
        if self.enabled and self.command:
            self.command()

    def configure_state(self, enabled=None, kind=None):
        if enabled is not None:
            self.enabled = enabled
        if kind:
            self.kind = kind
        self.configure(cursor="hand2" if self.enabled else "arrow")
        self._draw()


class Switch(tk.Canvas):
    def __init__(self, parent, label, variable, parent_bg=BG_DEEP):
        super().__init__(parent, width=S(230), height=S(32), bg=parent_bg, highlightthickness=0, bd=0, cursor="hand2")
        self.var = variable
        self.label = label
        self.h = S(22)
        self.track_w = S(44)
        self.track_x = S(10)
        self.bind("<Button-1>", self._toggle)
        self.var.trace_add("write", lambda *_: self.draw())
        self.draw()

    def draw(self):
        self.delete("all")
        on = bool(self.var.get())
        y0 = S(15) - self.h // 2
        fill = PINK if on else "#332358"
        ph = pill_photo(self.track_w, self.h, fill, self.cget("bg"))
        self._ph = ph
        self.create_image(self.track_x, y0, anchor="nw", image=ph)
        d = max(6, self.h - S(8))
        cx = (self.track_x + self.track_w - d // 2 - S(3)) if on else (self.track_x + d // 2 + S(3))
        self.create_oval(cx - d / 2, y0 + (self.h - d) / 2, cx + d / 2, y0 + (self.h + d) / 2,
                         fill="#1c102c" if on else "#d8cdf2", outline="")
        self.create_text(self.track_x + self.track_w + S(10), S(16), text=self.label, anchor="w",
                         font=tkfont.Font(family="Microsoft YaHei UI", size=10), fill=TEXT)

    def _toggle(self, _e):
        self.var.set(not bool(self.var.get()))


class SlimScrollbar(tk.Canvas):
    """细长圆角滚动条：无箭头按钮，悬停变粉，支持拖拽。"""

    def __init__(self, parent, command=None, bg=BG_CARD):
        super().__init__(parent, width=S(10), bg=bg, highlightthickness=0, bd=0)
        self.command = command
        self.first = 0.0
        self.last = 1.0
        self.hovered = False
        self.drag_start = None
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._down)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", self._up)

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.redraw()

    def redraw(self):
        self.delete("all")
        h = self.winfo_height()
        if h <= 2:
            return
        if self.last - self.first >= 0.999:
            return
        top = max(S(4), int(self.first * h))
        bot = min(h - S(4), max(top + S(24), int(self.last * h)))
        if bot > top:
            color = PINK if (self.hovered or self.drag_start is not None) else "#3f2c68"
            ph = pill_photo(S(6), bot - top, color, self.cget("bg"))
            self._ph = ph
            self.create_image(S(2), top, anchor="nw", image=ph)

    def _enter(self, _e):
        self.hovered = True
        self.redraw()

    def _leave(self, _e):
        self.hovered = False
        self.redraw()

    def _down(self, e):
        h = self.winfo_height()
        top = max(S(4), int(self.first * h))
        bot = min(h - S(4), max(top + S(24), int(self.last * h)))
        if top <= e.y <= bot:
            self.drag_start = e.y
        else:
            frac = max(0.0, min(1.0, e.y / max(1, h)))
            if self.command:
                self.command("moveto", str(frac))

    def _move(self, e):
        if self.drag_start is None:
            return
        h = max(1, self.winfo_height())
        delta = (e.y - self.drag_start) / h
        self.drag_start = e.y
        if self.command:
            span = max(0.01, self.last - self.first)
        nf = max(0.0, min(1.0 - span, self.first + delta))
        if self.command:
            self.command("moveto", str(nf))

    def _up(self, _e):
        self.drag_start = None
        self.redraw()


def detect_local_versions(entries: list[dict], target: Path | None, state: dict) -> dict[str, str]:
    res: dict[str, str] = {}
    pe_jobs = []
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
        enable_dpi_awareness()
        super().__init__()
        global UI_SCALE
        try:
            UI_SCALE = max(1.0, min(2.5, float(self.tk.call("tk", "scaling")) / 1.333333))
        except Exception:
            UI_SCALE = 1.0

        self.title("bighead-mods")
        self.geometry(f"{S(1360)}x{S(940)}")
        self.minsize(S(1100), S(780))
        self.configure(bg=BG_DEEP, highlightthickness=0)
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
        self._center_on_screen()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(80, self._apply_dwm)
        self.after(100, self._drain)
        if not smoke:
            self.after(250, self.refresh_manifest)

    def _center_on_screen(self):
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2 - S(20))
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _apply_dwm(self):
        """Win10/11 DWM：把原生标题栏与外框描边染成同色紫，消除白色标题栏和白色外框。"""
        if os.name != "nt":
            return
        try:
            self.update_idletasks()
            hwnd = int(self.wm_frame(), 16) if isinstance(self.wm_frame(), str) else int(self.wm_frame())
            dwm = ctypes.windll.dwmapi
            attrs = [
                (20, 1),                        # 深色模式
                (35, colorref(BG_HEADER)),      # 标题栏背景色 = 顶栏紫
                (36, colorref(TEXT)),           # 标题栏文字白色
                (34, colorref(BG_HEADER)),      # 窗口外框描边色 = 顶栏紫
            ]
            for attr, val in attrs:
                v = ctypes.c_int(val)
                dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attr, ctypes.byref(v), 4)
        except Exception:
            pass

    def _setup_icon(self):
        try:
            ico_path = Path(tempfile.gettempdir()) / "bighead-mods-b.ico"
            ico_path.write_bytes(base64.b64decode(icon_data.ICON_ICO_B64))
            self.iconbitmap(str(ico_path))
        except Exception:
            pass
        try:
            self.logo_small = tk.PhotoImage(data=icon_data.ICON_PNG_64_B64).subsample(2, 2)
        except Exception:
            self.logo_small = None

    def _style_ttk(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("Treeview", background=BG_CARD, fieldbackground=BG_CARD, foreground=TEXT,
                     borderwidth=0, relief="flat", highlightthickness=0, bordercolor=BG_CARD,
                     lightcolor=BG_CARD, darkcolor=BG_CARD, rowheight=S(38),
                     font=("Microsoft YaHei UI", 10))
        st.map("Treeview", background=[("selected", "#3a2158")], foreground=[("selected", "#ffffff")])
        st.configure("Treeview.Heading", background=BG_CARD_ALT, foreground="#efe9ff",
                     borderwidth=0, relief="flat", padding=(6, S(9)),
                     font=("Microsoft YaHei UI", 10, "bold"))
        st.map("Treeview.Heading", background=[("active", "#2b1d49")])

    def _card_frame(self, parent):
        return tk.Frame(parent, bg=BG_CARD, highlightthickness=0, bd=0)

    def _dark_entry(self, parent, var, width_chars=None):
        e = tk.Entry(parent, textvariable=var, bg="#1e1438", fg=TEXT, insertbackground=PINK,
                     relief="flat", highlightthickness=1, highlightbackground="#2c1e4d", highlightcolor=PINK,
                     font=("Microsoft YaHei UI", 11), bd=0)
        return e

    def _build(self):
        # ---- 紫色顶栏（紧贴同色系统标题栏，视觉一体）----
        hdr = tk.Frame(self, bg=BG_HEADER, height=S(64), highlightthickness=0)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        left = tk.Frame(hdr, bg=BG_HEADER)
        left.pack(side="left", padx=S(18))
        if self.logo_small:
            tk.Label(left, image=self.logo_small, bg=BG_HEADER, bd=0).pack(side="left", padx=(0, S(10)))
        tk.Label(left, text="bighead-mods", bg=BG_HEADER, fg=TEXT,
                 font=tkfont.Font(family="Segoe UI", size=15, weight="bold")).pack(side="left")

        # 中央深色胶囊容器包裹页签（同 Vodka 顶栏胶囊组）
        nav_wrap = tk.Canvas(hdr, width=S(330), height=S(48), bg=BG_HEADER, highlightthickness=0, bd=0)
        nav_wrap.pack(side="left", expand=True)
        ph = pill_photo(S(320), S(44), BG_NAV_BOX, BG_HEADER)
        nav_wrap._ph = ph
        nav_wrap.create_image(S(5), S(2), anchor="nw", image=ph)
        inner_nav = tk.Frame(nav_wrap, bg=BG_NAV_BOX)
        inner_nav.place(x=S(8), y=S(5), width=S(304), height=S(38))
        self.nav_mods = PillButton(inner_nav, "模组管理", command=lambda: self._show_tab("mods"),
                                   kind="white", height=36, padx=22, parent_bg=BG_NAV_BOX)
        self.nav_help = PillButton(inner_nav, "使用说明", command=lambda: self._show_tab("help"),
                                   kind="nav", height=36, padx=22, parent_bg=BG_NAV_BOX)
        self.nav_mods.place(x=S(0), y=S(1))
        self.nav_help.place(x=S(140), y=S(1))
        self.nav_help.configure(width=S(164))

        PillButton(hdr, "刷新", command=self.refresh_manifest, kind="dark", height=34, padx=18,
                   parent_bg=BG_HEADER).pack(side="right", padx=S(18))
        tk.Frame(self, bg="#3a1b68", height=2, highlightthickness=0).pack(fill="x")

        self.container = tk.Frame(self, bg=BG_DEEP, highlightthickness=0)
        self.container.pack(fill="both", expand=True)
        self.main_view = tk.Frame(self.container, bg=BG_DEEP, highlightthickness=0)
        self.help_view = tk.Frame(self.container, bg=BG_DEEP, highlightthickness=0)
        self.main_view.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.help_view.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.main_view.lift()

        # ---- 子筛选标签（粉色下划线）----
        self.filter_bar = tk.Canvas(self.main_view, height=S(44), bg=BG_DEEP, highlightthickness=0, bd=0)
        self.filter_bar.pack(fill="x", padx=S(20), pady=(S(8), S(2)))
        self.filter_bar.bind("<Button-1>", self._filter_click)
        self.filter_items = ["全部", "已勾选", "可更新"]

        # ---- 路径设置卡片（无浅色外框）----
        card = self._card_frame(self.main_view)
        card.pack(fill="x", padx=S(20), pady=S(6))
        card.columnconfigure(1, weight=1)
        self.target_var = tk.StringVar(value=self.cfg.get("target", ""))
        self.proxy_var = tk.StringVar(value=self.cfg.get("proxy", ""))
        self.manifest_var = tk.StringVar(value=self.cfg.get("manifest_src", ""))
        tk.Label(card, text="安装目录", bg=BG_CARD, fg=TEXT, anchor="w",
                 font=("Microsoft YaHei UI", 11)).grid(row=0, column=0, sticky="w", padx=(S(16), S(10)), pady=S(10))
        e0 = self._dark_entry(card, self.target_var)
        e0.grid(row=0, column=1, sticky="ew", ipady=S(6))
        PillButton(card, "浏览…", command=self.pick_target, kind="dark", height=34,
                   parent_bg=BG_CARD).grid(row=0, column=2, padx=(S(8), S(16)))
        self.proxy_var.trace_add("write", lambda *_: None)
        r1 = tk.Frame(card, bg=BG_CARD)
        r1.grid(row=1, column=1, sticky="ew", pady=(0, S(8)))
        r1.columnconfigure(2, weight=1)
        tk.Entry(r1, textvariable=self.proxy_var, bg="#1e1438", fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground="#2c1e4d",
                 font=("Microsoft YaHei UI", 11), width=24).grid(row=0, column=0, sticky="ew", ipady=S(6))
        tk.Label(r1, text="   清单地址  ", bg=BG_CARD, fg=TEXT, font=("Microsoft YaHei UI", 11)).grid(row=0, column=1)
        tk.Entry(r1, textvariable=self.manifest_var, bg="#1e1438", fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground="#2c1e4d",
                 font=("Microsoft YaHei UI", 11)).grid(row=0, column=2, sticky="ew", ipady=S(6))
        r1.columnconfigure(0, weight=1)
        r1.columnconfigure(2, weight=3)
        tk.Label(card, text="代理(可选)", bg=BG_CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 11)).grid(row=1, column=0, sticky="w", padx=(S(16), S(10)), pady=S(6))
        PillButton(card, "刷新版本", command=self.refresh_manifest, kind="pink", height=34,
                   parent_bg=BG_CARD).grid(row=1, column=2, padx=(S(8), S(16)), pady=S(6))

        # ---- 胶囊工具行 ----
        bar = tk.Frame(self.main_view, bg=BG_DEEP)
        bar.pack(fill="x", padx=S(20), pady=(S(8), S(4)))
        for txt, cmd in (("全选", lambda: self._set_all(True)), ("全不选", lambda: self._set_all(False)),
                         ("指定本地包…", self.pick_local_override), ("清除覆盖", self.clear_override)):
            PillButton(bar, txt, command=cmd, kind="dark", height=34, parent_bg=BG_DEEP).pack(side="left", padx=(0, S(10)))
        self.force_var = tk.BooleanVar(value=False)
        Switch(bar, "强制重装", self.force_var, parent_bg=BG_DEEP).pack(side="right")

        # ---- 底部栏先占位 ----
        bot = tk.Frame(self.main_view, bg="#1a0f32", height=S(76), highlightthickness=0)
        bot.pack(side="bottom", fill="x")
        bot.pack_propagate(False)
        tk.Label(bot, text="v0.4", bg="#1a0f32", fg=MUTED,
                 font=tkfont.Font(family="Segoe UI", size=10, weight="bold")).pack(side="left", padx=(S(22), S(10)), pady=S(24))
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(bot, textvariable=self.status_var, bg="#1a0f32", fg=TEXT,
                 font=tkfont.Font(family="Microsoft YaHei UI", size=10, weight="bold")).pack(side="left", pady=S(24))
        self.btn_main = PillButton(bot, "▶  安装/更新选中", command=lambda: self.run_selected(False),
                                   kind="pink", height=48, padx=34, parent_bg="#1a0f32")
        self.btn_main.pack(side="right", padx=(S(10), S(20)), pady=S(14))
        self.btn_all = PillButton(bot, "安装勾选项", command=lambda: self.run_selected(True),
                                  kind="dark", height=48, padx=26, parent_bg="#1a0f32")
        self.btn_all.pack(side="right", padx=S(8), pady=S(14))

        # ---- 日志区（底栏上方）----
        logc = self._card_frame(self.main_view)
        logc.pack(side="bottom", fill="x", padx=S(20), pady=(S(2), S(8)))
        self.log_text = tk.Text(logc, height=4, wrap="word", state="disabled", bg="#0f0a20", fg="#d9cff2",
                                insertbackground=PINK, relief="flat", highlightthickness=0,
                                font=("Consolas", 10), padx=S(12), pady=S(8))
        self.log_text.pack(side="left", fill="both", expand=True)

        # ---- Mod 列表（剩余空间）----
        mid = self._card_frame(self.main_view)
        mid.pack(fill="both", expand=True, padx=S(20), pady=(S(2), S(4)))
        self.tree = ttk.Treeview(mid, columns=("check", "name", "local", "online", "src", "status"),
                                 show="headings", selectmode="extended", height=10)
        heads = {"check": ("安装", S(64)), "name": ("Mod 名称", S(340)), "local": ("本地版本", S(130)),
                 "online": ("上线版本", S(130)), "src": ("来源", S(130)), "status": ("状态", S(150))}
        for c, (txt, w) in heads.items():
            self.tree.heading(c, text=txt, anchor="center")
            self.tree.column(c, width=w, anchor="w" if c == "name" else "center", minwidth=S(50), stretch=(c in ("name",)))
        self.tree.tag_configure("ok", foreground=MINT)
        self.tree.tag_configure("upd", foreground=PINK_BRIGHT)
        self.tree.tag_configure("dim", foreground=DIM)
        sb = SlimScrollbar(mid, command=self.tree.yview, bg=BG_CARD)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(S(4), 0), pady=S(4))
        sb.pack(side="right", fill="y", padx=(0, S(2)), pady=S(6))
        self.tree.bind("<Double-1>", self._toggle_click)
        self.tree.bind("<space>", self._toggle_key)

        # ---- 帮助页 ----
        hc = self._card_frame(self.help_view)
        hc.pack(fill="both", expand=True, padx=S(20), pady=S(16))
        ht = tk.Text(hc, bg=BG_CARD, fg=TEXT, relief="flat", wrap="char", padx=S(20), pady=S(18),
                     highlightthickness=0, font=("Microsoft YaHei UI", 11), spacing3=8)
        ht.pack(fill="both", expand=True)
        ht.insert("1.0",
                  "bighead-mods 使用说明\n\n"
                  "1. 安装目录：选择你的启动器所在文件夹（如 C:\\game\\gta6\\vodka-continued-win64-1.0.2）。\n\n"
                  "2. 列表操作：双击或按空格勾选/取消勾选；上方子标签「全部 / 已勾选 / 可更新」可快速筛选。\n\n"
                  "3. 本地版本：直接读取本机文件里的真实版本号（PE 版本、配置 json、安装报告、日志或官方哈希比对），中文语言包显示翻译条数。\n\n"
                  "4. 上线版本：自动查询官方 GitHub Releases 或官方 Forgejo 最新版（缓存 15 分钟）；勾选安装时直接拉官方最新包并校验 SHA-256。\n\n"
                  "5. 本地包缺失时：先在列表里单击选中一行，再点上方「指定本地包…」选择 zip 或文件夹（会记住路径）。\n\n"
                  "6. 清单地址：留空默认使用 GitHub 官方清单；也可以填对象存储（OSS / R2）上的 manifest.json 直链。\n\n"
                  "7. 代理：GitHub 直连超时时，可填 http://127.0.0.1:端口 或 socks5://127.0.0.1:端口。")
        ht.configure(state="disabled")
        self._draw_filter_tabs()

    def _show_tab(self, tab: str):
        if tab == "mods":
            self.main_view.lift()
            self.nav_mods.configure_state(kind="white")
            self.nav_help.configure_state(kind="nav")
        else:
            self.help_view.lift()
            self.nav_mods.configure_state(kind="nav")
            self.nav_help.configure_state(kind="white")

    def _draw_filter_tabs(self):
        c = self.filter_bar
        c.delete("all")
        x = S(8)
        f = tkfont.Font(family="Microsoft YaHei UI", size=11, weight="bold")
        fm = tkfont.Font(family="Microsoft YaHei UI", size=11)
        self._filter_boxes = []
        for name in self.filter_items:
            active = name == self.filter_mode
            font = f if active else fm
            tw = font.measure(name)
            c.create_text(x + S(12), S(20), text=name, anchor="w", font=font, fill=TEXT if active else MUTED)
            if active:
                c.create_rectangle(x + S(4), S(36), x + S(4) + tw + S(16), S(39), fill=PINK, outline="")
            box = (x, x + tw + S(32), name)
            self._filter_boxes.append(box)
            x += tw + S(36)
        c.create_oval(x - S(4), S(16), x + S(6), S(26), fill=PINK, outline="")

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
            in_tree = mid in self.tree.get_children("")
            if show and not in_tree:
                self.tree.insert("", "end", iid=mid)
            elif not show and in_tree:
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
                    self._apply_dwm()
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

        def work():
            res = detect_local_versions(entries, target, core.load_state(target) if target and target.is_dir() else {})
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

            if self.tree.exists(mid):
                vals = list(self.tree.item(mid, "values"))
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
        app.after(600, app.destroy)
    app.mainloop()
