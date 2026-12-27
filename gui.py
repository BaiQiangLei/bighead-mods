#!/usr/bin/env python3
"""bighead-mods 图形操作界面（无边框一体顶栏 + 黑粉紫渐变 + 4K 抗锯齿）。"""

import base64
import copy
import ctypes
from ctypes import wintypes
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

from PIL import Image, ImageDraw, ImageTk

import install as core
import icon_data


BG_TOP = "#221042"
BG_DEEP = "#120a20"
BG_HEADER = "#221042"
TOP_BG = "#221042"
BG_NAV_BOX = "#170a2e"
BG_CARD = "#1b122e"
TREE_HEAD_BG = "#261a3f"
ENTRY_BG = "#130c22"
LOG_BG = "#150e26"
BOT_BG = "#150d26"
BG_PILL = "#281b44"
BG_PILL_HOV = "#36265a"
PINK = "#f75b9e"
PINK_BRIGHT = "#ff77b4"
TEXT = "#f6f1ff"
MUTED = "#c0b2e0"
MINT = "#8ce8c3"
DIM = "#9a8cc2"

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
        pass


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", _RECT * 3), ("lppos", ctypes.c_void_p)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT),
                ("rcWork", _RECT), ("dwFlags", wintypes.DWORD)]


class _MARGINS(ctypes.Structure):
    _fields_ = [("cxLeftWidth", ctypes.c_int), ("cxRightWidth", ctypes.c_int),
                ("cyTopHeight", ctypes.c_int), ("cyBottomHeight", ctypes.c_int)]


def colorref(hex_s: str) -> int:
    hex_s = hex_s.lstrip("#")
    r, g, b = int(hex_s[0:2], 16), int(hex_s[2:4], 16), int(hex_s[5:7], 16)
    return r | (g << 8) | (b << 16)


def hex_color(r, g, b) -> str:
    return f"#{int(max(0,min(255,r))):02x}{int(max(0,min(255,g))):02x}{int(max(0,min(255,b))):02x}"


def lerp(a, b, t):
    return a + (b - a) * t


def gradient_rgb_at_frac(f: float):
    """f=0 顶部深紫 -> 柔和紫 -> 柔粉紫 -> 深紫 -> 底近黑紫（不发艳不发粉脏）。"""
    stops = [
        (0.0, (34, 16, 66)),
        (0.28, (66, 28, 112)),
        (0.50, (124, 46, 118)),
        (0.78, (56, 24, 84)),
        (1.0, (18, 10, 30)),
    ]
    for i in range(len(stops) - 1):
        f0, c0 = stops[i]
        f1, c1 = stops[i + 1]
        if f0 <= f <= f1:
            t = (f - f0) / max(1e-6, (f1 - f0))
            return (lerp(c0[0], c1[0], t), lerp(c0[1], c1[1], t), lerp(c0[2], c1[2], t))
    return stops[-1][1]


def gradient_hex_at_frac(f: float) -> str:
    return hex_color(*gradient_rgb_at_frac(f))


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
    """4x 超采样抗锯齿圆角胶囊（带纯色外底，圆边完全贴合父背景）。"""
    key = (int(w), int(h), fill_hex.lower(), bg_hex.lower())
    if key in _PILL_IMGS:
        return _PILL_IMGS[key]
    ss = 4
    W, H = max(4, w * ss), max(4, h * ss)
    im = Image.new("RGBA", (W, H), bg_hex)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((ss, ss, W - ss - 1, H - ss - 1), radius=max(4, (H - 2 * ss) // 2), fill=fill_hex)
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    ph = ImageTk.PhotoImage(im)
    _PILL_IMGS[key] = ph
    return ph


def center_text(canvas, x, y, text, font, fill):
    """按文字真实渲染包围盒精确居中，解决中文/图标上下偏移。"""
    t = canvas.create_text(0, 0, text=text, font=font, fill=fill, anchor="center")
    b = canvas.bbox(t)
    if b:
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        canvas.move(t, x - cx, y - cy)
    else:
        canvas.coords(t, x, y)
    return t


_PILL_RGBA_IMGS = {}


def pill_photo_rgba(w: int, h: int, fill_hex: str):
    key = (int(w), int(h), fill_hex.lower())
    if key in _PILL_RGBA_IMGS:
        return _PILL_RGBA_IMGS[key]
    ss = 4
    W, H = max(4, w * ss), max(4, h * ss)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((ss, ss, W - ss - 1, H - ss - 1), radius=max(4, (H - 2 * ss) // 2), fill=fill_hex)
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    ph = ImageTk.PhotoImage(im)
    _PILL_RGBA_IMGS[key] = ph
    return ph


class CanvasPill:
    def __init__(self, canvas, text, command, kind="dark", height=34, padx=22):
        self.canvas = canvas
        self.txt = text
        self.command = command
        self.kind = kind
        self.h = S(height)
        self.f = tkfont.Font(family="Microsoft YaHei UI", size=10, weight="bold")
        self.w = max(self.f.measure(text) + S(padx) * 2, self.h)
        self.hovered = False
        self.tag = f"cpill_{id(self)}"
        self.x = 0
        self.y = 0

    def place(self, x, y):
        self.x, self.y = x, y

    def draw(self):
        self.canvas.delete(self.tag)
        fill = (PINK_BRIGHT if self.hovered else PINK) if self.kind == "pink" else ("#3d2a68" if self.hovered else BG_PILL)
        fg = "#1a1028" if self.kind == "pink" else TEXT
        ph = pill_photo_rgba(self.w, self.h, fill)
        self.canvas.create_image(self.x, self.y, anchor="nw", image=ph, tags=(self.tag, "tool_overlay"))
        t = self.canvas.create_text(self.x + self.w / 2, self.y + self.h / 2, text=self.txt,
                                    font=self.f, fill=fg, anchor="center", tags=(self.tag, "tool_overlay"))
        b = self.canvas.bbox(t)
        if b:
            self.canvas.move(t, (self.x + self.w / 2) - (b[0] + b[2]) / 2, (self.y + self.h / 2) - (b[1] + b[3]) / 2)
        self._ph = ph

    def bind_all(self):
        for mode, fn in (("<Enter>", self._enter), ("<Leave>", self._leave), ("<Button-1>", self._click)):
            self.canvas.tag_bind(self.tag, mode, fn)

    def _enter(self, _e):
        if self.hovered:
            return "break"
        self.hovered = True
        self.canvas.after_idle(self.draw)
        return "break"

    def _leave(self, _e):
        if not self.hovered:
            return "break"
        self.hovered = False
        self.canvas.after_idle(self.draw)
        return "break"

    def _click(self, _e):
        self.command()
        return "break"


class CanvasSwitch:
    def __init__(self, canvas, label, variable):
        self.canvas = canvas
        self.label = label
        self.var = variable
        self.x = 0
        self.y = 0
        self.tag = f"csw_{id(self)}"
        self.track_w = S(44)
        self.h = S(22)
        self.f = tkfont.Font(family="Microsoft YaHei UI", size=10)
        self.tw = self.f.measure(label)
        self.w = self.track_w + S(12) + self.tw

    def place(self, x, y):
        self.x, self.y = x, y

    def draw(self):
        self.canvas.delete(self.tag)
        on = bool(self.var.get())
        fill = PINK if on else "#34245a"
        ph = pill_photo_rgba(self.track_w, self.h, fill)
        y0 = self.y
        self.canvas.create_image(self.x, y0, anchor="nw", image=ph, tags=(self.tag, "tool_overlay"))
        d = self.h - S(8)
        cx = (self.x + self.track_w - d / 2 - S(3)) if on else (self.x + d / 2 + S(3))
        self.canvas.create_oval(cx - d / 2, y0 + (self.h - d) / 2, cx + d / 2, y0 + (self.h + d) / 2,
                                fill="#1c102c" if on else "#e0d6f5", outline="", tags=(self.tag, "tool_overlay"))
        self.canvas.create_text(self.x + self.track_w + S(10), y0 + self.h / 2, text=self.label,
                                font=self.f, fill=TEXT, anchor="w", tags=(self.tag, "tool_overlay"))
        self._ph = ph

    def bind_all(self):
        self.canvas.tag_bind(self.tag, "<Button-1>", self._toggle)

    def _toggle(self, _e):
        self.var.set(not bool(self.var.get()))
        return "break"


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
            return ("#2b1c4c" if self.hovered else BG_NAV_BOX), TEXT
        return (BG_PILL_HOV if self.hovered else BG_PILL), TEXT

    def _draw(self):
        self.delete("all")
        fill, fg = self._colors()
        bg = self.bg_c
        ph = pill_photo(self.w, self.h, fill, bg)
        self._ph = ph
        self.create_image(0, 0, anchor="nw", image=ph)
        center_text(self, self.w / 2, self.h / 2, self.txt, self.f, fg)

    def set_text(self, t):
        self.txt = t
        nw = max(self.f.measure(t) + self.padx * 2, self.h)
        self.w = nw
        self.configure(width=nw)
        self._draw()

    def set_parent_bg(self, hex_c):
        self.bg_c = hex_c
        self.configure(bg=hex_c)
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
    def __init__(self, parent, label, variable, parent_bg=None):
        bg = parent_bg or BG_DEEP
        super().__init__(parent, width=S(230), height=S(34), bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.var = variable
        self.label = label
        self.h = S(22)
        self.track_w = S(44)
        self.track_x = S(8)
        self.bind("<Button-1>", self._toggle)
        self.var.trace_add("write", lambda *_: self.draw())
        self.draw()

    def draw(self):
        self.delete("all")
        on = bool(self.var.get())
        y0 = (S(34) - self.h) / 2
        fill = PINK if on else "#332358"
        ph = pill_photo(self.track_w, self.h, fill, self.cget("bg"))
        self._ph = ph
        self.create_image(self.track_x, y0, anchor="nw", image=ph)
        d = self.h - S(8)
        cx = (self.track_x + self.track_w - d / 2 - S(3)) if on else (self.track_x + d / 2 + S(3))
        self.create_oval(cx - d / 2, y0 + (self.h - d) / 2, cx + d / 2, y0 + (self.h + d) / 2,
                         fill="#1c102c" if on else "#e0d6f5", outline="")
        # 文本用 canvas 精确垂直居中
        center_text(self, self.track_x + self.track_w + S(12) + self.f_measure() / 2, S(17),
                    self.label, tkfont.Font(family="Microsoft YaHei UI", size=10), TEXT)

    def f_measure(self):
        return tkfont.Font(family="Microsoft YaHei UI", size=10).measure(self.label)

    def _toggle(self, _e):
        self.var.set(not bool(self.var.get()))


class SlimScrollbar(tk.Canvas):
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
        if h <= 2 or self.last - self.first >= 0.999:
            return
        top = max(S(4), int(self.first * h))
        bot = min(h - S(4), max(top + S(24), int(self.last * h)))
        color = PINK if (self.hovered or self.drag_start is not None) else "#3f2c68"
        ph = pill_photo(S(6), max(8, bot - top), color, self.cget("bg"))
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
        elif self.command:
            self.command("moveto", str(max(0.0, min(1.0, e.y / max(1, h)))))

    def _move(self, e):
        if self.drag_start is None:
            return
        h = max(1, self.winfo_height())
        delta = (e.y - self.drag_start) / h
        self.drag_start = e.y
        span = max(0.01, self.last - self.first)
        if self.command:
            self.command("moveto", str(max(0.0, min(1.0 - span, self.first + delta))))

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


class TransparentTree:
    """直接画在背景 Canvas 上的透明表格：行不画背景矩形，文字直接浮在渐变上；选中/表头用半透明 RGBA 圆角层。"""

    TAG = "ct_tree"

    def __init__(self, canvas, app):
        self.c = canvas
        self.app = app
        self.heads = {}
        self.cols = {}
        self.tags = {}
        self.rows = {}
        self.order = []
        self._sel = []
        self._hover = None
        self.scroll = 0
        self.x0 = self.y0 = self.w = self.h = 0
        self._visible = False
        self.yscrollcommand = None
        self._cb_dbl = None
        self._cb_space = None
        self._redraw_after = None
        self._sb_drag = None

        self.header_h = S(42)
        self.row_h = S(38)
        self.f_row = tkfont.Font(family="Microsoft YaHei UI", size=10)
        self.f_head = tkfont.Font(family="Microsoft YaHei UI", size=10, weight="bold")

        self.c.bind("<Button-1>", self._on_click, add="+")
        self.c.bind("<Double-1>", self._on_dbl, add="+")
        self.c.bind("<Motion>", self._on_motion, add="+")
        self.c.bind("<MouseWheel>", self._on_wheel, add="+")
        self.c.bind("<ButtonRelease-1>", self._on_release, add="+")
        self.c.bind("<B1-Motion>", self._on_b1_motion, add="+")
        self.app.bind("<space>", self._on_space, add="+")

    # ---- ttk.Treeview compatible API ----
    def heading(self, c, text="", anchor="center", **_kw):
        self.heads[c] = text

    def column(self, c, width=100, anchor="w", minwidth=50, stretch=False, **_kw):
        self.cols[c] = {"width": width, "anchor": anchor, "minwidth": minwidth, "stretch": stretch}

    def tag_configure(self, tag, foreground=TEXT, **_kw):
        self.tags[tag] = foreground

    def configure(self, **kw):
        if "yscrollcommand" in kw:
            self.yscrollcommand = kw["yscrollcommand"]

    configure_state = configure

    def pack(self, *a, **kw):
        pass

    def lift(self):
        self.redraw()

    def place(self, x=0, y=0, width=100, height=100, **_kw):
        self.x0, self.y0, self.w, self.h = int(x), int(y), int(width), int(height)
        self._visible = True
        self.redraw()

    def place_forget(self):
        self._visible = False
        self.c.delete(self.TAG)

    def insert(self, _parent="", index="end", iid=None, values=(), tags=(), **_kw):
        key = str(iid)
        if key not in self.rows:
            self.order.append(key)
        elif isinstance(index, int) and 0 <= index <= len(self.order):
            self.order.remove(key)
            self.order.insert(index, key)
        self.rows[key] = {"values": tuple(values), "tags": tuple(tags) if isinstance(tags, (list, tuple)) else (tags,)}
        self._schedule()

    def delete(self, iid):
        keys = [iid] if isinstance(iid, str) else list(iid)
        for k in keys:
            k = str(k)
            self.rows.pop(k, None)
            if k in self.order:
                self.order.remove(k)
            if k in self._sel:
                self._sel.remove(k)
        self._clamp_scroll()
        self._schedule()

    def exists(self, iid):
        return str(iid) in self.rows

    def set_order(self, iids):
        self.order = [str(k) for k in iids if str(k) in self.rows]
        self._clamp_scroll()
        self._schedule()

    def clear(self):
        self.rows.clear()
        self.order.clear()
        self._sel.clear()
        self.scroll = 0
        self._schedule()

    def get_children(self, _item=""):
        return list(self.order)

    def item(self, iid, option=None, **kw):
        r = self.rows.get(str(iid))
        if r is None:
            return "" if option == "values" else {}
        if option == "values":
            return r["values"]
        if "values" in kw:
            r["values"] = tuple(kw["values"])
            self._schedule()
        if "tags" in kw:
            t = kw["tags"]
            r["tags"] = tuple(t) if isinstance(t, (list, tuple)) else (t,)
            self._schedule()
        return None

    def selection(self):
        return [k for k in self._sel if k in self.rows]

    def identify_row(self, y):
        rel = y - (self.y0 + self.header_h) + self.scroll * self.row_h
        if rel < 0 or y < self.y0 or y > self.y0 + self.h:
            return ""
        idx = int(rel // self.row_h)
        if 0 <= idx < len(self.order):
            return self.order[idx]
        return ""

    def yview(self, *args):
        max_scroll = self._max_scroll()
        if not args:
            return
        if args[0] == "moveto":
            frac = float(args[1])
            self.scroll = int(round(frac * max_scroll))
        elif args[0] == "scroll":
            self.scroll += int(args[1])
        self._clamp_scroll()
        self._schedule()

    # ---- layout & geometry ----
    def _col_keys(self):
        keys = list(self.heads.keys())
        fixed = sum(self.cols.get(k, {}).get("width", 100) for k in keys if not self.cols.get(k, {}).get("stretch"))
        avail = max(80, self.w - S(28) - fixed)
        widths = []
        for k in keys:
            info = self.cols.get(k, {})
            w = avail if info.get("stretch") else info.get("width", 100)
            widths.append(max(info.get("minwidth", 50), w))
        # re-normalize overflow onto stretch column
        total = sum(widths)
        max_w = max(80, self.w - S(28))
        if total > max_w and keys:
            for i, k in enumerate(keys):
                if self.cols.get(k, {}).get("stretch"):
                    widths[i] = max(self.cols[k].get("minwidth", 50), widths[i] - (total - max_w))
        xs = []
        cur = self.x0 + S(10)
        for w in widths:
            xs.append((cur, w))
            cur += w
        return keys, xs

    def _max_scroll(self):
        vis = max(1, int((self.h - self.header_h - S(8)) // self.row_h))
        return max(0, len(self.order) - vis)

    def _clamp_scroll(self):
        self.scroll = max(0, min(self._max_scroll(), self.scroll))

    def _schedule(self):
        if self._redraw_after is None:
            self._redraw_after = self.c.after_idle(self.redraw)

    # ---- drawing ----
    def _rgba_pill(self, w, h, rgb, alpha):
        w, h = max(4, int(w)), max(4, int(h))
        key = (w, h, rgb, alpha)
        cache = getattr(self, "_pill_cache", None)
        if cache is None:
            cache = self._pill_cache = {}
        if key not in cache:
            from PIL import Image, ImageDraw
            ss = 4
            im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=min(w, h) * ss // 4, fill=(*rgb, alpha))
            cache[key] = ImageTk.PhotoImage(im.resize((w, h), Image.Resampling.LANCZOS))
        return cache[key]

    def redraw(self):
        if self._redraw_after is not None:
            try:
                self.c.after_cancel(self._redraw_after)
            except Exception:
                pass
            self._redraw_after = None
        self.c.delete(self.TAG)
        if not self._visible or self.w < 40 or self.h < 40:
            return

        self._clamp_scroll()
        keys, xs = self._col_keys()
        hb_y = self.y0 + S(2)
        hb_h = self.header_h - S(4)

        # header: translucent rounded bar over gradient
        self.c.create_image(self.x0 + S(4), hb_y, anchor="nw",
                            image=self._rgba_pill(self.w - S(22), hb_h, (22, 12, 40), 150), tags=(self.TAG,))
        for k, (cx, cw) in zip(keys, xs):
            if self.cols.get(k, {}).get("anchor") == "w":
                tx, anc = cx + S(4), "w"
            else:
                tx, anc = cx + cw / 2, "center"
            self.c.create_text(tx, hb_y + hb_h / 2, text=self.heads.get(k, ""), anchor=anc,
                               font=self.f_head, fill="#f6f1ff", tags=(self.TAG,))

        list_top = self.y0 + self.header_h
        list_bottom = self.y0 + self.h - S(4)
        vis_count = max(1, int((list_bottom - list_top) // self.row_h))

        for r in range(vis_count):
            idx = self.scroll + r
            if idx >= len(self.order):
                break
            iid = self.order[idx]
            row = self.rows[iid]
            vals = row["values"]
            ry = list_top + r * self.row_h
            row_mid = ry + self.row_h / 2

            if iid in self._sel:
                self.c.create_image(self.x0 + S(4), ry + S(1), anchor="nw",
                                    image=self._rgba_pill(self.w - S(22), self.row_h - S(2), (247, 91, 158), 70), tags=(self.TAG,))
            elif iid == self._hover:
                self.c.create_image(self.x0 + S(4), ry + S(1), anchor="nw",
                                    image=self._rgba_pill(self.w - S(22), self.row_h - S(2), (255, 255, 255), 26), tags=(self.TAG,))

            tag_fg = None
            for t in row["tags"]:
                if t in self.tags:
                    tag_fg = self.tags[t]
                    break

            for ci, (k, (cx, cw)) in enumerate(zip(keys, xs)):
                if ci == 0:
                    # vector checkbox
                    bx = cx + cw / 2
                    s = S(14)
                    checked = (str(vals[0]) == "☑") if vals else False
                    x1, y1 = bx - s / 2, row_mid - s / 2
                    self.c.create_rectangle(x1, y1, x1 + s, y1 + s,
                                            outline=PINK_BRIGHT if checked else "#b8a6e0", width=2, tags=(self.TAG,))
                    if checked:
                        self.c.create_line(x1 + s * 0.22, y1 + s * 0.55, x1 + s * 0.44, y1 + s * 0.78,
                                           x1 + s * 0.82, y1 + s * 0.25, fill=PINK_BRIGHT, width=2, smooth=True, tags=(self.TAG,))
                    continue

                txt = str(vals[ci]) if ci < len(vals) else ""
                if k == "status" and tag_fg:
                    col = tag_fg
                elif k == "check":
                    col = TEXT
                else:
                    col = "#f5efff" if k == "name" else "#e8ddfa"
                anchor = "w" if self.cols.get(k, {}).get("anchor") == "w" else "center"
                tx = cx + S(4) if anchor == "w" else cx + cw / 2
                self.c.create_text(tx, row_mid, text=txt, anchor=anchor, font=self.f_row, fill=col, tags=(self.TAG,))

            # subtle row divider (very faint, lets gradient through)
            self.c.create_line(self.x0 + S(12), ry + self.row_h, self.x0 + self.w - S(24), ry + self.row_h,
                               fill="#55327a", width=1, tags=(self.TAG,))

        # slim floating scrollbar thumb (transparent rounded bar)
        max_s = self._max_scroll()
        track_top = list_top + S(4)
        track_h = max(20, (list_bottom - S(6)) - track_top)
        if max_s > 0:
            thumb_h = max(S(30), int(track_h * vis_count / (vis_count + max_s)))
            ty = track_top + (track_h - thumb_h) * (self.scroll / max_s)
            self._sb_rect = (self.x0 + self.w - S(16), ty, thumb_h)
            self.c.create_image(self.x0 + self.w - S(16), ty, anchor="nw",
                                image=self._rgba_pill(S(5), thumb_h, (235, 190, 255), 175), tags=(self.TAG,))
        else:
            self._sb_rect = None

        if self.yscrollcommand:
            try:
                first = self.scroll / max(1, len(self.order))
                last = min(1.0, (self.scroll + vis_count) / max(1, len(self.order)))
                self.yscrollcommand(first, last)
            except Exception:
                pass

    # ---- mouse interaction ----
    def _in_list(self, event):
        return self._visible and (self.x0 <= event.x <= self.x0 + self.w and self.y0 <= event.y <= self.y0 + self.h)

    def _on_click(self, event):
        if not self._in_list(event):
            return None
        if self._sb_rect is not None and event.x >= self.x0 + self.w - S(24):
            self._sb_drag = event.y
            return "break"
        iid = self.identify_row(event.y)
        # click on checkbox column toggles immediately
        keys, xs = self._col_keys()
        if iid and xs and event.x < xs[0][0] + xs[0][1]:
            self.app._toggle_iids([iid])
            return "break"
        if iid:
            if event.state & 0x0004:  # Ctrl multi-select
                if iid in self._sel:
                    self._sel.remove(iid)
                else:
                    self._sel.append(iid)
            else:
                self._sel = [iid]
            self.redraw()
        else:
            self._sel = []
            self.redraw()
        return "break"

    def _on_dbl(self, event):
        if not self._in_list(event):
            return None
        if self.identify_row(event.y) and self._cb_dbl:
            self._cb_dbl(event)
            return "break"
        return None

    def _on_motion(self, event):
        if not self._visible:
            return
        iid = self.identify_row(event.y) if self._in_list(event) else None
        if iid != self._hover:
            self._hover = iid
            self._schedule()

    def _on_wheel(self, event):
        if not self._in_list(event):
            return None
        self.scroll += -3 if event.delta > 0 else 3
        self._clamp_scroll()
        self.redraw()
        return "break"

    def _on_b1_motion(self, event):
        if self._sb_drag is None:
            return None
        track_h = max(1, self.h - self.header_h - S(14))
        delta = (event.y - self._sb_drag) / track_h
        self._sb_drag = event.y
        self.yview("moveto", str((self.scroll / max(1, self._max_scroll())) + delta))
        self.redraw()
        return "break"

    def _on_release(self, _event):
        if self._sb_drag is not None:
            self._sb_drag = None
            return "break"
        return None

    def _on_space(self, event):
        if not self._visible or getattr(self.app, "_tab", "mods") != "mods":
            return None
        try:
            if isinstance(self.app.focus_get(), (tk.Entry, tk.Text)):
                return None
        except Exception:
            pass
        if self._cb_space and self.selection():
            self._cb_space(event)
            return "break"
        return None

    def bind(self, seq, fn):
        if seq == "<Double-1>":
            self._cb_dbl = fn
        elif seq == "<space>":
            self._cb_space = fn


class App(tk.Tk):
    def __init__(self, smoke=False):
        enable_dpi_awareness()
        super().__init__()
        self.withdraw()
        global UI_SCALE
        try:
            UI_SCALE = max(1.0, min(2.5, float(self.tk.call("tk", "scaling")) / 1.333333))
        except Exception:
            UI_SCALE = 1.0

        self.title("bighead-mods")
        self.geometry(f"{S(1360)}x{S(960)}")
        self.minsize(S(1080), S(780))
        self.configure(bg=BG_TOP, highlightthickness=0, bd=0)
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
        self._bg_img_ref = None
        self._last_bg_size = (0, 0)
        self._grad_after = None
        self._maxed = False
        self._restore_geom = None

        self._style_ttk()
        self.bind("<Configure>", self._on_configure)

        self._build()
        self._make_frameless()
        self._center_on_screen()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.update_idletasks()
        self._draw_gradient()
        self.deiconify()
        self.lift()
        self.after(120, self._draw_gradient)
        self.after(400, self._draw_gradient)
        self.after(100, self._drain)
        if not smoke:
            self.after(300, self.refresh_manifest)

    def _center_on_screen(self):
        self.update_idletasks()
        w = max(self.winfo_width(), S(1360)) if self.winfo_width() > 100 else S(1360)
        h = max(self.winfo_height(), S(960)) if self.winfo_height() > 100 else S(960)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2 - S(20))
        self.geometry(f"{int(w)}x{int(h)}+{int(x)}+{int(y)}")
        self.update_idletasks()

    def _setup_u32(self, u32):
        u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
        u32.GetWindowRect.restype = wintypes.BOOL
        u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u32.SetWindowPos.restype = wintypes.BOOL
        u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.ShowWindow.restype = wintypes.BOOL
        u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
        u32.SendMessageW.restype = ctypes.c_ssize_t
        u32.ReleaseCapture.argtypes = []
        u32.ReleaseCapture.restype = wintypes.BOOL
        u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u32.MonitorFromWindow.restype = wintypes.HANDLE
        u32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
        u32.GetMonitorInfoW.restype = wintypes.BOOL
        u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.GetWindowLongW.restype = ctypes.c_long
        u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        u32.SetWindowLongW.restype = ctypes.c_long

    def _make_frameless(self):
        """纯 Tk overrideredirect(WS_POPUP) 无边框：无原生标题栏/黑边、不装 WndProc 钩子，避免子类回调死锁。"""
        if os.name != "nt":
            return
        try:
            self.update_idletasks()
            u32 = ctypes.windll.user32
            self._setup_u32(u32)
            self._u32 = u32

            # 纯 WS_POPUP 无边框；加 WS_EX_APPWINDOW 保证任务栏图标与 Alt+Tab 正常
            self.overrideredirect(True)
            hwnd = int(self.wm_frame(), 16)
            GWL_EXSTYLE = -20
            WS_EX_APPWINDOW = 0x00040000
            WS_EX_TOOLWINDOW = 0x00000080
            ex = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ex = (ex & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW
            u32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)

            dwm = ctypes.windll.dwmapi
            dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            for attr, val in ((20, 1), (33, 2)):
                v = ctypes.c_int(val)
                dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), 4)

            # SWP_FRAMECHANGED 生效且不激活窗口
            u32.SetWindowPos(wintypes.HWND(hwnd), None, 0, 0, 0, 0, 0x0020 | 0x0002 | 0x0001 | 0x0004 | 0x0010 | 0x0040)
            self._maxed = False
            self._restore_rect = None
            self.bind("<Map>", self._on_map, add="+")
        except Exception as e:
            print("frameless fallback:", e)

    def _hwnd(self):
        return int(self.wm_frame(), 16)

    def _work_area(self):
        u32 = self._u32
        hwnd = self._hwnd()
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        mon = u32.MonitorFromWindow(wintypes.HWND(hwnd), 2)
        if u32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return (mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom)
        return (0, 0, self.winfo_screenwidth(), self.winfo_screenheight())

    def _set_rect(self, x, y, w, h):
        self.geometry(f"{int(w)}x{int(h)}+{int(x)}+{int(y)}")

    def _toggle_max(self):
        u32 = getattr(self, "_u32", None)
        if not u32 or self._maxed:
            if self._maxed and u32:
                self._maxed = False
                x, y, w, h = self._restore_rect or (100, 100, S(1360), S(960))
                self._set_rect(x, y, w, h)
            return
        hwnd = self._hwnd()
        rc = _RECT()
        u32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rc))
        self._restore_rect = (rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)
        wl, wt, wr, wb = self._work_area()
        self._set_rect(wl, wt, wr - wl, wb - wt)
        self._maxed = True

    def _minimize(self):
        u32 = getattr(self, "_u32", None)
        if u32:
            u32.ShowWindow(wintypes.HWND(self._hwnd()), 6)  # SW_MINIMIZE

    def _on_map(self, _e):
        # overrideredirect 窗口最小化后点击任务栏还原时，确保尺寸位置正确重绘
        if self.winfo_ismapped() and self._maxed and self._restore_rect:
            pass

    def _start_drag(self, e):
        u32 = getattr(self, "_u32", None)
        if not u32:
            return
        hwnd = self._hwnd()
        if self._maxed:
            frac = max(0.15, min(0.85, (e.x_root - self.winfo_rootx()) / max(1, self.winfo_width())))
            rw, rh = (self._restore_rect[2], self._restore_rect[3]) if self._restore_rect else (S(1360), S(960))
            rx = int(e.x_root - rw * frac)
            ry = max(0, int(e.y_root - S(24)))
            self._maxed = False
            self._set_rect(rx, ry, rw, rh)
            self._drag_off = (e.x_root - rx, e.y_root - ry)
        else:
            rc = _RECT()
            u32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rc))
            self._drag_off = (e.x_root - rc.left, e.y_root - rc.top)
        self._dragging = True
        self._drag_target = None
        self._move_after = None

    def _do_drag(self, e):
        if not getattr(self, "_dragging", False):
            return
        self._drag_target = (int(e.x_root - self._drag_off[0]), int(e.y_root - self._drag_off[1]))
        if not self._move_after:
            self._move_after = self.after(8, self._flush_move)

    def _flush_move(self):
        self._move_after = None
        t = getattr(self, "_drag_target", None)
        if not t:
            return
        self._drag_target = None
        # Use Tk's own geometry API to move: keeps Tk's internal position cache in sync
        self.geometry(f"+{int(t[0])}+{int(t[1])}")

    def _end_drag(self, _e):
        if getattr(self, "_move_after", None):
            self.after_cancel(self._move_after)
            self._move_after = None
        self._flush_move()
        self._dragging = False

    def _start_resize(self, e):
        if self._maxed:
            return "break"
        self._rs = (e.x_root, e.y_root, self.winfo_width(), self.winfo_height())
        return "break"

    def _do_resize(self, e):
        if not getattr(self, "_rs", None) or self._maxed:
            return
        x0, y0, w0, h0 = self._rs
        nw = max(self.minsize()[0], w0 + (e.x_root - x0))
        nh = max(self.minsize()[1], h0 + (e.y_root - y0))
        self.geometry(f"{int(nw)}x{int(nh)}")

    def _on_configure(self, e=None):
        w, h = self.winfo_width(), self.winfo_height()
        ws = (w, h)
        if ws != getattr(self, "_last_win_size", None):
            self._last_win_size = ws
            if hasattr(self, "card_frame"):
                self._layout_main()
            if not self._grad_after:
                self._grad_after = self.after(40, self._draw_gradient)

    def _draw_gradient(self):
        self._grad_after = None
        w, h = self.bg_canvas.winfo_width(), self.bg_canvas.winfo_height()
        if w < 10 or h < 10 or (w, h) == self._last_bg_size:
            return
        self._last_bg_size = (w, h)
        band = S(76)
        top_rgb = (34, 16, 66)
        strip = Image.new("RGB", (4, h))
        px = strip.load()
        for y in range(h):
            if y < band:
                rgb = top_rgb
            else:
                f = (y - band) / max(1, h - 1 - band)
                rgb = gradient_rgb_at_frac(min(1.0, max(0.0, f)))
            r, g, bl = int(rgb[0]), int(rgb[1]), int(rgb[2])
            for x in range(4):
                px[x, y] = (r, g, bl)
        im = strip.resize((w, h), Image.Resampling.BILINEAR)
        from PIL import ImageTk
        self._bg_img_ref = ImageTk.PhotoImage(im)
        c = self.bg_canvas
        c.delete("bg_image")
        c.create_image(0, 0, anchor="nw", image=self._bg_img_ref, tags=("bg_image",))
        c.tag_lower("bg_image")
        for w in (self.card_frame, self.log_card, self.bot_bar, self.help_view):
            if w.winfo_ismapped():
                w.lift()
        if hasattr(self, "tree") and self._tab == "mods":
            self.tree.redraw()
        self._draw_bg_overlays()

    def _layout_main(self):
        c = self.bg_canvas
        W = max(200, c.winfo_width() or self.winfo_width())
        H = max(200, c.winfo_height() or self.winfo_height())
        if getattr(self, "_tab", "mods") != "mods":
            return
        pad = S(24)
        inner_w = max(100, W - 2 * pad)
        top_h = S(76)
        card_h = S(118)
        card_y = top_h + S(44)
        self._hdr.place_configure(width=W)
        self._hdr.lift()
        self.card_frame.place(x=pad, y=card_y, width=inner_w, height=card_h)

        tool_y = card_y + card_h + S(10)
        self._tool_y = tool_y

        bot_h = S(62)
        bot_y = H - bot_h
        self.bot_bar.place(x=0, y=bot_y, width=W, height=bot_h)

        log_h = S(74)
        log_y = bot_y - log_h - S(10)
        self.log_card.place(x=pad, y=log_y, width=inner_w, height=log_h)

        mid_y = tool_y + S(44)
        mid_h = max(S(120), log_y - S(10) - mid_y)
        self.tree.place(x=pad, y=mid_y, width=inner_w, height=mid_h)

    def _draw_bg_overlays(self):
        c = self.bg_canvas
        c.delete("flt_overlay")
        c.delete("tool_overlay")
        self._overlay_keep = []
        self._overlay_cps = []
        self._overlay_sw = None
        if getattr(self, "_tab", "mods") != "mods" or not hasattr(self, "card_frame"):
            return
        self.update_idletasks()
        self._layout_main()

        fy = S(80)
        self._flt_y_range = (fy, fy + S(38))
        fx = S(28)
        f = tkfont.Font(family="Microsoft YaHei UI", size=11, weight="bold")
        fm = tkfont.Font(family="Microsoft YaHei UI", size=11)
        self._filter_boxes = []
        for name in self.filter_items:
            active = name == self.filter_mode
            font = f if active else fm
            tw = font.measure(name)
            c.create_text(fx + S(10), fy + S(17), text=name, anchor="w", font=font,
                          fill=TEXT if active else "#e4d8f6", tags=("flt_overlay",))
            self._filter_boxes.append((fx, fx + tw + S(26), name))
            if active:
                c.create_rectangle(fx + S(4), fy + S(31), fx + S(4) + tw + S(12), fy + S(34),
                                   fill=PINK, outline="", tags=("flt_overlay",))
            fx += tw + S(32)

        # 「刷新清单」放在筛选行最右侧
        W = max(200, c.winfo_width())
        rp = CanvasPill(c, "刷新清单", self.refresh_manifest, kind="dark", height=32, padx=20)
        rp.place(max(fx + S(10), W - S(28) - rp.w), fy + S(1))
        rp.draw()
        rp.bind_all()
        self._overlay_cps.append(rp)
        self._overlay_keep.append(rp)

        # 工具行按钮
        top_y = getattr(self, "_tool_y", S(250))
        bx = S(26)
        specs = (("全选", lambda: self._set_all(True)), ("全不选", lambda: self._set_all(False)),
                 ("指定本地包…", self.pick_local_override), ("清除覆盖", self.clear_override))
        for txt, cmd in specs:
            cp = CanvasPill(c, txt, cmd, kind="dark", height=34)
            cp.place(bx, top_y)
            cp.draw()
            cp.bind_all()
            self._overlay_keep.append(cp)
            self._overlay_cps.append(cp)
            bx += cp.w + S(10)

        if getattr(self, "force_var", None) is not None:
            sw = CanvasSwitch(c, "强制重装", self.force_var)
            sw.place(max(bx + S(20), W - S(44) - sw.w), top_y + (S(34) - sw.h) // 2)
            sw.draw()
            sw.bind_all()
            self._overlay_sw = sw

        if not getattr(self, "_bg_click_bound", False):
            c.bind("<Button-1>", self._bg_filter_click)
            self._bg_click_bound = True

    def _bg_filter_click(self, event):
        y0, y1 = getattr(self, "_flt_y_range", (S(80), S(118)))
        for x1, x2, name in getattr(self, "_filter_boxes", []):
            if x1 <= event.x <= x2 and y0 - S(4) <= event.y <= y1 + S(4):
                self.filter_mode = name
                self._draw_bg_overlays()
                self._apply_filter()
                return "break"
        return None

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
        self._tree_style = st
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("Treeview", background=BG_CARD, fieldbackground=BG_CARD, foreground=TEXT,
                     borderwidth=0, relief="flat", bordercolor=BG_CARD, lightcolor=BG_CARD, darkcolor=BG_CARD,
                     rowheight=S(38), font=("Microsoft YaHei UI", 10))
        st.map("Treeview", background=[("selected", "#3a2158")], foreground=[("selected", "#ffffff")])
        st.configure("Treeview.Heading", background=TREE_HEAD_BG, foreground="#efe9ff",
                     borderwidth=0, relief="flat", padding=(6, S(10)), font=("Microsoft YaHei UI", 10, "bold"))
        st.map("Treeview.Heading", background=[("active", "#322350")])

    def _card_frame(self, parent):
        return tk.Frame(parent, bg=BG_CARD, highlightthickness=0, bd=0)

    def _build(self):
        self._tab = "mods"
        # 整窗共用一张背景画布铺在最底层，无独立顶栏底色块、无分隔线
        self.bg_canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=TOP_BG)
        self.bg_canvas.place(x=0, y=0, relwidth=1, relheight=1)

        # 整行顶栏容器（底色与顶部色带完全一致，视觉隐形，整行空白均可拖动）
        hdr = tk.Frame(self.bg_canvas, bg=TOP_BG, highlightthickness=0, bd=0)
        self._hdr = hdr
        hdr.place(x=0, y=0, width=max(200, self.winfo_width()), height=S(72))
        left = tk.Frame(hdr, bg=TOP_BG, highlightthickness=0, bd=0)
        left.place(x=S(24), y=S(14), height=S(44))
        logo_lbl = None
        if self.logo_small:
            logo_lbl = tk.Label(left, image=self.logo_small, bg=TOP_BG, bd=0)
            logo_lbl.pack(side="left")
        tlabel = tk.Label(left, text="bighead-mods", bg=TOP_BG, fg=TEXT,
                          font=tkfont.Font(family="Segoe UI", size=15, weight="bold"))
        tlabel.pack(side="left", padx=(S(12), 0))
        # 右上窗口控制键（只有 — □ ×，纯文字 hover 无方块底）
        ctrl = tk.Frame(hdr, bg=TOP_BG, highlightthickness=0, bd=0)
        ctrl.place(relx=1.0, x=S(-22), y=S(22), anchor="ne")
        self._hdr_ctrl = ctrl
        for sym, cmd in (("—", self._minimize), ("□", self._toggle_max), ("✕", self._close)):
            b = tk.Label(ctrl, text=sym, bg=TOP_BG, fg="#e6dcff", width=3, height=1,
                         font=("Segoe UI", 11, "bold"), cursor="hand2")
            b.pack(side="left", padx=S(2))
            b.bind("<Enter>", lambda _e, w=b, last=(sym == "✕"): w.configure(fg=PINK_BRIGHT if last else "#ffffff"))
            b.bind("<Leave>", lambda _e, w=b: w.configure(fg="#e6dcff"))
            b.bind("<Button-1>", lambda _e, fn=cmd: (fn(), "break")[1])

        # 正中央胶囊导航
        self.nav_canvas = tk.Canvas(hdr, width=S(330), height=S(44), bg=TOP_BG, highlightthickness=0, bd=0)
        self.nav_canvas.place(relx=0.5, y=S(14), anchor="n")
        self.nav_buttons = {}
        self._layout_nav()
        for w in (hdr, left, tlabel, logo_lbl, self.nav_canvas):
            if w is not None:
                w.bind("<ButtonPress-1>", self._start_drag)
                w.bind("<B1-Motion>", self._do_drag)
                w.bind("<ButtonRelease-1>", self._end_drag)
                w.bind("<Double-Button-1>", lambda _e: (self._toggle_max(), "break")[1])

        self.filter_items = ["全部", "已勾选", "可更新"]
        self.force_var = tk.BooleanVar(value=False)

        # 安装目录面板（干净深紫实色）
        card = self._card_frame(self.bg_canvas)
        self.card_frame = card
        card.columnconfigure(1, weight=1)
        self.target_var = tk.StringVar(value=self.cfg.get("target", ""))
        self.proxy_var = tk.StringVar(value=self.cfg.get("proxy", ""))
        self.manifest_var = tk.StringVar(value=self.cfg.get("manifest_src", ""))
        tk.Label(card, text="安装目录", bg=BG_CARD, fg=TEXT, font=("Microsoft YaHei UI", 11)).grid(
            row=0, column=0, sticky="w", padx=(S(16), S(10)), pady=(S(12), S(6)))
        tk.Entry(card, textvariable=self.target_var, bg=ENTRY_BG, fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground="#2b1d47", highlightcolor=PINK,
                 font=("Microsoft YaHei UI", 11)).grid(row=0, column=1, sticky="ew", ipady=S(6), pady=(S(12), S(6)), padx=(0, S(8)))
        PillButton(card, "浏览…", command=self.pick_target, kind="dark", height=34,
                   parent_bg=BG_CARD).grid(row=0, column=2, padx=(0, S(14)), pady=(S(12), S(6)))

        tk.Label(card, text="代理(可选)", bg=BG_CARD, fg=TEXT, font=("Microsoft YaHei UI", 11)).grid(
            row=1, column=0, sticky="w", padx=(S(16), S(10)), pady=(S(6), S(12)))
        r1 = tk.Frame(card, bg=BG_CARD)
        r1.grid(row=1, column=1, sticky="ew", pady=(S(6), S(12)), padx=(0, S(8)))
        r1.columnconfigure(2, weight=1)
        tk.Entry(r1, textvariable=self.proxy_var, bg=ENTRY_BG, fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground="#2b1d47", highlightcolor=PINK,
                 font=("Microsoft YaHei UI", 11)).grid(row=0, column=0, sticky="ew", ipady=S(6))
        tk.Label(r1, text="  清单地址  ", bg=BG_CARD, fg=TEXT, font=("Microsoft YaHei UI", 11)).grid(row=0, column=1)
        tk.Entry(r1, textvariable=self.manifest_var, bg=ENTRY_BG, fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground="#2b1d47", highlightcolor=PINK,
                 font=("Microsoft YaHei UI", 11)).grid(row=0, column=2, sticky="ew", ipady=S(6))
        r1.columnconfigure(0, weight=1)
        r1.columnconfigure(2, weight=3)
        PillButton(card, "刷新版本", command=self.refresh_manifest, kind="pink", height=34,
                   parent_bg=BG_CARD).grid(row=1, column=2, padx=(0, S(14)), pady=(S(6), S(12)))

        # 底部栏
        bot = tk.Frame(self.bg_canvas, bg=BOT_BG, height=S(62), highlightthickness=0, bd=0)
        bot.pack_propagate(False)
        tk.Label(bot, text="v0.6", bg=BOT_BG, fg=MUTED,
                 font=tkfont.Font(family="Segoe UI", size=10, weight="bold")).pack(side="left", padx=(S(24), S(10)), pady=S(20))
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(bot, textvariable=self.status_var, bg=BOT_BG, fg=TEXT,
                 font=tkfont.Font(family="Microsoft YaHei UI", size=10, weight="bold")).pack(side="left", pady=S(20))
        self.btn_main = PillButton(bot, "▶  安装/更新选中", command=lambda: self.run_selected(False),
                                   kind="pink", height=42, padx=30, parent_bg=BOT_BG)
        self.btn_main.pack(side="right", padx=(S(10), S(24)), pady=S(10))
        self.btn_all = PillButton(bot, "安装勾选项", command=lambda: self.run_selected(True),
                                  kind="dark", height=42, padx=24, parent_bg=BOT_BG)
        self.btn_all.pack(side="right", padx=S(8), pady=S(10))
        grip = tk.Label(bot, text="◢", bg=BOT_BG, fg="#7b6aa8", cursor="size_nw_se", font=("Segoe UI", 10))
        grip.place(relx=1.0, x=S(-2), rely=1.0, y=S(0), anchor="se")
        grip.bind("<ButtonPress-1>", self._start_resize)
        grip.bind("<B1-Motion>", self._do_resize)
        self.bot_bar = bot

        # 日志框
        logc = self._card_frame(self.bg_canvas)
        self.log_card = logc
        self.log_text = tk.Text(logc, height=3, wrap="word", state="disabled", bg=LOG_BG, fg="#d9cff2",
                                insertbackground=PINK, relief="flat", highlightthickness=0,
                                font=("Consolas", 10), padx=S(12), pady=S(8))
        self.log_text.pack(fill="both", expand=True, padx=S(4), pady=S(4))

        # Mod 列表（直接绘制在背景画布上的透明列表，无实色底块）
        self.tree = TransparentTree(self.bg_canvas, self)
        heads = {"check": ("安装", S(64)), "name": ("Mod 名称", S(360)), "local": ("本地版本", S(130)),
                 "online": ("上线版本", S(130)), "src": ("来源", S(130)), "status": ("状态", S(160))}
        for c, (txt, w) in heads.items():
            self.tree.heading(c, text=txt, anchor="center")
            self.tree.column(c, width=w, anchor="w" if c == "name" else "center", minwidth=S(50), stretch=(c == "name"))
        self.tree.tag_configure("ok", foreground=MINT)
        self.tree.tag_configure("upd", foreground=PINK_BRIGHT)
        self.tree.tag_configure("dim", foreground=DIM)
        self.tree.bind("<Double-1>", self._toggle_click)
        self.tree.bind("<space>", self._toggle_key)

        # 帮助页面板（默认隐藏）
        self.help_view = self._card_frame(self.bg_canvas)
        hc = self.help_view
        self.help_card = hc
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
        self.help_text = ht
        ht.configure(state="disabled")

        self.tk.call("lower", str(self.bg_canvas))
        self._layout_main()
        self._draw_bg_overlays()

    def _layout_nav(self):
        self.nav_canvas.delete("all")
        b1 = PillButton(self.nav_canvas, "模组管理", command=lambda: self._show_tab("mods"),
                        kind="white", height=34, padx=24, parent_bg=BG_NAV_BOX)
        b2 = PillButton(self.nav_canvas, "使用说明", command=lambda: self._show_tab("help"),
                        kind="nav", height=34, padx=24, parent_bg=BG_NAV_BOX)
        gap = S(6)
        total_w = b1.w + b2.w + gap + S(12)
        h = S(44)
        self.nav_canvas.configure(width=total_w, height=h)
        ph = pill_photo(total_w, h, BG_NAV_BOX, TOP_BG)
        self.nav_canvas._ph = ph
        self.nav_canvas.create_image(0, 0, anchor="nw", image=ph)
        b1.place(in_=self.nav_canvas, x=S(6), y=(h - b1.h) // 2)
        b2.place(in_=self.nav_canvas, x=S(6) + b1.w + gap, y=(h - b2.h) // 2)
        self.nav_buttons = {"mods": b1, "help": b2}

    def _show_tab(self, tab: str):
        self._tab = tab
        b1, b2 = self.nav_buttons["mods"], self.nav_buttons["help"]
        W = max(200, self.bg_canvas.winfo_width() or self.winfo_width())
        H = max(200, self.bg_canvas.winfo_height() or self.winfo_height())
        if tab == "mods":
            self.help_view.place_forget()
            self._layout_main()
            self.card_frame.lift()
            self.tree.redraw()
            self.log_card.lift()
            self.bot_bar.lift()
            b1.configure_state(kind="white")
            b2.configure_state(kind="nav")
        else:
            self.tree.place_forget()
            for w in (self.card_frame, self.log_card, self.bot_bar):
                w.place_forget()
            top_h = S(76)
            pad = S(24)
            self.help_view.place(x=pad, y=top_h + S(24), width=max(100, W - 2 * pad), height=max(100, H - top_h - S(44)))
            self.help_view.lift()
            b1.configure_state(kind="nav")
            b2.configure_state(kind="white")
        self._draw_bg_overlays()

    def _apply_filter(self):
        visible = []
        for e in self.entries:
            mid = e["id"]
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
                visible.append(mid)
        self.tree.set_order(visible)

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
        self.tree.clear()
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
        app.after(800, app.destroy)
    app.mainloop()
