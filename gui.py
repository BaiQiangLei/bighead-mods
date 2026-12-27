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


BG_TOP = "#2a1054"
BG_DEEP = "#0d0718"
BG_HEADER = BG_TOP
BG_NAV_BOX = "#170a2e"
BG_CARD = "#150c28"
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
    """f=0 是顶部(紫), f=1 是底部(黑)。插值: 顶部紫 -> 上粉紫 -> 中亮粉 -> 下暗粉 -> 底黑。"""
    stops = [
        (0.0, (42, 16, 84)),
        (0.22, (88, 28, 138)),
        (0.46, (236, 72, 150)),
        (0.72, (95, 22, 82)),
        (1.0, (9, 6, 15)),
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
        self.hovered = True
        self.draw()
        return "break"

    def _leave(self, _e):
        self.hovered = False
        self.draw()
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
        self.after(120, self._draw_gradient)
        self.after(400, self._draw_gradient)
        self.after(100, self._drain)
        if not smoke:
            self.after(300, self.refresh_manifest)

    def _center_on_screen(self):
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2 - S(20))
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _make_frameless(self):
        """Windows 无边框窗口：WM_NCCALCSIZE 清零非客户区(无顶部/四周黑边)，原生 HTCAPTION 拖动与边缘缩放。"""
        if os.name != "nt":
            return
        try:
            self.update_idletasks()
            hwnd = self._hwnd()
            u32 = ctypes.windll.user32
            dwm = ctypes.windll.dwmapi
            self._u32 = u32

            u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            u32.GetWindowLongW.restype = ctypes.c_long
            u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
            u32.SetWindowLongW.restype = ctypes.c_long
            u32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
            u32.GetWindowLongPtrW.restype = ctypes.c_void_p
            u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            u32.SetWindowLongPtrW.restype = ctypes.c_void_p
            u32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
            u32.CallWindowProcW.restype = ctypes.c_ssize_t
            u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
            u32.SendMessageW.restype = ctypes.c_ssize_t
            u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
            u32.SetWindowPos.restype = wintypes.BOOL
            u32.IsZoomed.argtypes = [wintypes.HWND]
            u32.IsZoomed.restype = wintypes.BOOL
            u32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(_POINT)]
            u32.ScreenToClient.restype = wintypes.BOOL
            u32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
            u32.GetClientRect.restype = wintypes.BOOL
            u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            u32.MonitorFromWindow.restype = wintypes.HANDLE
            u32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
            u32.GetMonitorInfoW.restype = wintypes.BOOL
            dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            dwm.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.POINTER(_MARGINS)]

            GWL_STYLE = -16
            WS_CAPTION = 0x00C00000
            WS_THICKFRAME = 0x00040000
            style = u32.GetWindowLongW(hwnd, GWL_STYLE)
            style = (style & ~WS_CAPTION) | WS_THICKFRAME
            u32.SetWindowLongW(hwnd, GWL_STYLE, style)

            for attr, val in ((20, 1), (33, 2), (34, 0xFFFFFFFE)):
                v = ctypes.c_int(val)
                dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), 4)
            m = _MARGINS(1, 1, 1, 1)
            dwm.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(m))

            self._nc_excl = []
            self._nc_hdr_h = S(66)

            def wnd_proc(h, msg, wp, lp):
                try:
                    if msg == 0x0083:  # WM_NCCALCSIZE
                        if wp:
                            if u32.IsZoomed(h):
                                params = ctypes.cast(lp, ctypes.POINTER(_NCCALCSIZE_PARAMS)).contents
                                mi = _MONITORINFO()
                                mi.cbSize = ctypes.sizeof(_MONITORINFO)
                                mon = u32.MonitorFromWindow(h, 2)
                                if u32.GetMonitorInfoW(mon, ctypes.byref(mi)):
                                    rc = params.rgrc[0]
                                    rc.left, rc.top = mi.rcWork.left, mi.rcWork.top
                                    rc.right, rc.bottom = mi.rcWork.right, mi.rcWork.bottom
                            return 0
                    elif msg == 0x0084:  # WM_NCHITTEST
                        sx = ctypes.c_short(lp & 0xFFFF).value
                        sy = ctypes.c_short((lp >> 16) & 0xFFFF).value
                        pt = _POINT(sx, sy)
                        u32.ScreenToClient(h, ctypes.byref(pt))
                        rc = _RECT()
                        u32.GetClientRect(h, ctypes.byref(rc))
                        if not u32.IsZoomed(h):
                            b = max(6, S(8))
                            lft, rgt = pt.x < b, pt.x >= rc.right - b
                            top, bot = pt.y < b, pt.y >= rc.bottom - b
                            if top and lft:
                                return 13
                            if top and rgt:
                                return 14
                            if bot and lft:
                                return 16
                            if bot and rgt:
                                return 17
                            if lft:
                                return 10
                            if rgt:
                                return 11
                            if top:
                                return 12
                            if bot:
                                return 15
                        if pt.y < self._nc_hdr_h:
                            for x0, y0, x1, y1 in self._nc_excl:
                                if x0 <= pt.x <= x1 and y0 <= pt.y <= y1:
                                    return 1  # HTCLIENT
                            return 2  # HTCAPTION
                        return 1  # HTCLIENT
                except Exception:
                    pass
                return u32.CallWindowProcW(self._old_wndproc, h, msg, wp, lp)

            self._wndproc_cb = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)(wnd_proc)
            cb_ptr = ctypes.cast(self._wndproc_cb, ctypes.c_void_p)
            self._old_wndproc = u32.SetWindowLongPtrW(wintypes.HWND(hwnd), -4, cb_ptr)
            u32.SetWindowPos(wintypes.HWND(hwnd), None, 0, 0, 0, 0, 0x0020 | 0x0002 | 0x0001 | 0x0004)
            self.after(150, self._update_nc_exclude)
        except Exception as e:
            print("frameless fallback:", e)

    def _hwnd(self):
        try:
            return int(self.wm_frame(), 16)
        except Exception:
            return self.winfo_id()

    def _toggle_max(self):
        u32 = getattr(self, "_u32", None)
        if not u32:
            return
        hwnd = self._hwnd()
        sc = 0xF120 if u32.IsZoomed(hwnd) else 0xF030
        u32.SendMessageW(wintypes.HWND(hwnd), 0x0112, sc, 0)

    def _minimize(self):
        u32 = getattr(self, "_u32", None)
        if not u32:
            return
        u32.SendMessageW(wintypes.HWND(self._hwnd()), 0x0112, 0xF020, 0)

    def _update_nc_exclude(self):
        try:
            if self.winfo_width() < 20:
                return
            bx, by = self.winfo_rootx(), self.winfo_rooty()
            rects = []
            for w in (self._hdr_ctrl, self.nav_canvas):
                x0, y0 = w.winfo_rootx() - bx - S(6), w.winfo_rooty() - by - S(6)
                rects.append((x0, y0, x0 + w.winfo_width() + S(12), y0 + w.winfo_height() + S(12)))
            self._nc_excl = rects
            self._nc_hdr_h = max(S(66), self._hdr.winfo_rooty() - by + self._hdr.winfo_height())
        except Exception:
            pass

    def _on_configure(self, e=None):
        w, h = self.winfo_width(), self.winfo_height()
        ws = (w, h)
        if ws != getattr(self, "_last_win_size", None) and not self._grad_after:
            self._last_win_size = ws
            self._grad_after = self.after(30, self._draw_gradient)
        self._update_nc_exclude()

    def _draw_gradient(self):
        self._grad_after = None
        w, h = self.bg_canvas.winfo_width(), self.bg_canvas.winfo_height()
        if w < 10 or h < 10 or (w, h) == self._last_bg_size:
            return
        self._last_bg_size = (w, h)
        # 用 1 像素宽竖条生成渐变再横向拉伸到窗口宽，极快
        strip = Image.new("RGB", (4, h))
        px = strip.load()
        for y in range(h):
            rgb = gradient_rgb_at_frac(y / max(1, h - 1))
            for x in range(4):
                px[x, y] = tuple(int(c) for c in rgb)
        im = strip.resize((w, h), Image.Resampling.BILINEAR)
        from PIL import ImageTk
        self._bg_img_ref = ImageTk.PhotoImage(im)
        self.bg_canvas.delete("all")
        self.bg_canvas.create_image(0, 0, anchor="nw", image=self._bg_img_ref)
        self._draw_bg_overlays()
        self._refresh_panel_colors()

    def _grad_frac_of_widget(self, widget):
        wy = widget.winfo_rooty() + widget.winfo_height() / 2 - self.bg_canvas.winfo_rooty()
        h = max(1, self.winfo_height())
        return max(0.0, min(1.0, wy / h))

    def _glass_hex(self, widget, lift=0):
        bh = max(1, self.bg_canvas.winfo_height())
        wy = widget.winfo_rooty() + widget.winfo_height() / 2 - self.bg_canvas.winfo_rooty()
        frac = max(0.0, min(1.0, wy / bh))
        gr, gg, gb = gradient_rgb_at_frac(frac)
        r = int(24 * 0.80 + gr * 0.20) + lift
        g = int(15 * 0.80 + gg * 0.20) + int(lift * 0.85)
        b = int(42 * 0.80 + gb * 0.20) + int(lift * 1.1)
        return hex_color(r, g, b)

    def _tint_frame(self, root, bg_hex, entry_hex=None):
        if isinstance(root, (tk.Frame, tk.Label)) or (isinstance(root, tk.Canvas) and not isinstance(root, PillButton)):
            try:
                root.configure(bg=bg_hex)
            except Exception:
                pass
        for w in root.winfo_children():
            try:
                if isinstance(w, PillButton):
                    w.set_parent_bg(bg_hex)
                elif isinstance(w, tk.Entry):
                    w.configure(bg=entry_hex or bg_hex, highlightbackground=bg_hex, highlightcolor=PINK)
                elif isinstance(w, SlimScrollbar):
                    w.configure(bg=bg_hex)
                    w.redraw()
                else:
                    self._tint_frame(w, bg_hex, entry_hex)
            except Exception:
                pass

    def _refresh_panel_colors(self):
        if not hasattr(self, "card_frame"):
            return
        try:
            self.update_idletasks()
            base_hex = self._glass_hex(self.mid_frame)
            panel_hex = base_hex
            entry_hex = self._glass_hex(self.mid_frame, lift=-8)
            self._tint_frame(self.card_frame, panel_hex, entry_hex)

            mid_hex = base_hex
            head_hex = self._glass_hex(self.mid_frame, lift=12)
            self.mid_frame.configure(bg=mid_hex)
            st = self._tree_style
            st.configure("Treeview", background=mid_hex, fieldbackground=mid_hex, foreground=TEXT,
                         bordercolor=mid_hex, lightcolor=mid_hex, darkcolor=mid_hex)
            st.configure("Treeview.Heading", background=head_hex, foreground=TEXT)

            log_hex = base_hex
            self._tint_frame(self.log_card, log_hex, log_hex)
            self.log_text.configure(bg=log_hex)

            bot_hex = base_hex
            self._tint_frame(self.bot_bar, bot_hex, bot_hex)

            help_hex = base_hex
            self.help_card.configure(bg=help_hex)
            self.help_text.configure(bg=help_hex)
        except Exception:
            pass

    def _draw_bg_overlays(self):
        c = self.bg_canvas
        c.delete("flt_overlay")
        c.delete("tool_overlay")
        self._overlay_keep = []
        self._overlay_cps = []
        self._overlay_sw = None

        fx = S(26)
        fy = S(6)
        f = tkfont.Font(family="Microsoft YaHei UI", size=11, weight="bold")
        fm = tkfont.Font(family="Microsoft YaHei UI", size=11)
        self._filter_boxes = []
        for name in self.filter_items:
            active = name == self.filter_mode
            font = f if active else fm
            tw = font.measure(name)
            c.create_text(fx + S(12), fy + S(18), text=name, anchor="w", font=font,
                          fill=TEXT if active else "#e4d8f6", tags=("flt_overlay",))
            self._filter_boxes.append((fx, fx + tw + S(30), name))
            if active:
                c.create_rectangle(fx + S(4), fy + S(33), fx + S(4) + tw + S(16), fy + S(36),
                                   fill=PINK, outline="", tags=("flt_overlay",))
            fx += tw + S(34)
        c.create_oval(fx - S(4), fy + S(14), fx + S(6), fy + S(24), fill=PINK, outline="", tags=("flt_overlay",))

        if not hasattr(self, "mid_frame"):
            return
        self.update_idletasks()
        top_y = self.mid_frame.winfo_y() - S(44)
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

        sw = CanvasSwitch(c, "强制重装", self.force_var)
        sw.place(max(bx + S(20), self.winfo_width() - S(50) - sw.w), top_y + (S(34) - sw.h) // 2)
        sw.draw()
        sw.bind_all()
        self._overlay_sw = sw

        if not getattr(self, "_bg_click_bound", False):
            c.bind("<Button-1>", self._bg_filter_click)
            self._bg_click_bound = True

    def _bg_filter_click(self, event):
        for x1, x2, name in getattr(self, "_filter_boxes", []):
            if x1 <= event.x <= x2 and 0 <= event.y <= S(50):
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
        st.configure("Treeview.Heading", background="#1e1237", foreground="#efe9ff",
                     borderwidth=0, relief="flat", padding=(6, S(10)), font=("Microsoft YaHei UI", 10, "bold"))
        st.map("Treeview.Heading", background=[("active", "#2b1d49")])

    def _card_frame(self, parent):
        return tk.Frame(parent, bg=BG_CARD, highlightthickness=0, bd=0)

    def _build(self):
        # ================= 单行一体顶栏 =================
        hdr = tk.Frame(self, bg=BG_HEADER, height=S(64), highlightthickness=0, bd=0)
        self._hdr = hdr
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        left = tk.Frame(hdr, bg=BG_HEADER)
        left.pack(side="left", padx=S(20))
        if self.logo_small:
            tk.Label(left, image=self.logo_small, bg=BG_HEADER, bd=0).pack(side="left", padx=(0, S(12)))
        tlabel = tk.Label(left, text="bighead-mods", bg=BG_HEADER, fg=TEXT,
                          font=tkfont.Font(family="Segoe UI", size=15, weight="bold"))
        tlabel.pack(side="left")

        # 右侧窗口控制键 — □ × 和刷新胶囊（同一行）
        ctrl = tk.Frame(hdr, bg=BG_HEADER)
        self._hdr_ctrl = ctrl
        ctrl.pack(side="right", padx=S(14))
        self._win_ctrl_btns = []
        for sym, cmd in (("—", self._minimize), ("□", self._toggle_max), ("✕", self._close)):
            b = tk.Label(ctrl, text=sym, bg=BG_HEADER, fg="#e6dcff", width=3, height=1,
                         font=("Segoe UI", 11, "bold"), cursor="hand2")
            b.pack(side="left", padx=S(2), pady=S(14))
            b.bind("<Enter>", lambda _e, w=b, last=(sym == "✕"): (w.configure(bg="#e0436f" if last else "#3d2270", fg="#ffffff")))
            b.bind("<Leave>", lambda _e, w=b: w.configure(bg=BG_HEADER, fg="#e6dcff"))
            b.bind("<Button-1>", lambda _e, fn=cmd: fn())

        PillButton(ctrl, "刷新", command=self.refresh_manifest, kind="dark", height=32, padx=16,
                   parent_bg=BG_HEADER).pack(side="left", padx=(0, S(12)))

        # 正中央胶囊导航（画在单一圆角底 Canvas 上，无方形 Frame 露角）
        self.nav_canvas = tk.Canvas(hdr, width=S(330), height=S(48), bg=BG_HEADER, highlightthickness=0, bd=0)
        self.nav_canvas.pack(side="left", expand=True)
        self.nav_buttons = {}
        self._layout_nav()

        tk.Frame(self, bg="#4b1d82", height=2, highlightthickness=0).pack(fill="x")

        # ================= 主视图（内部铺黑粉紫渐变底画布）/ 帮助页 =================
        self.main_view = tk.Frame(self, bg=BG_TOP, highlightthickness=0)
        self.help_view = tk.Frame(self, bg=BG_DEEP, highlightthickness=0)
        self.main_view.place(x=0, y=S(66), relwidth=1, relheight=1, height=-S(66))
        self.help_view.place(x=0, y=S(66), relwidth=1, relheight=1, height=-S(66))
        self.bg_canvas = tk.Canvas(self.main_view, highlightthickness=0, bd=0, bg=BG_TOP)
        self.bg_canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.main_view.lift()

        # 顶部筛选标签行放在透明/渐变层上：用 Canvas 画背景 + 标签
        self.filter_items = ["全部", "已勾选", "可更新"]
        card = self._card_frame(self.main_view)
        self.card_frame = card
        card.pack(fill="x", padx=S(24), pady=(S(50), S(8)))
        card.columnconfigure(1, weight=1)
        self.target_var = tk.StringVar(value=self.cfg.get("target", ""))
        self.proxy_var = tk.StringVar(value=self.cfg.get("proxy", ""))
        self.manifest_var = tk.StringVar(value=self.cfg.get("manifest_src", ""))
        tk.Label(card, text="安装目录", bg=BG_CARD, fg=TEXT, font=("Microsoft YaHei UI", 11)).grid(
            row=0, column=0, sticky="w", padx=(S(16), S(10)), pady=S(10))
        tk.Entry(card, textvariable=self.target_var, bg="#1e1438", fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground="#2c1e4d", highlightcolor=PINK,
                 font=("Microsoft YaHei UI", 11)).grid(row=0, column=1, sticky="ew", ipady=S(6))
        PillButton(card, "浏览…", command=self.pick_target, kind="dark", height=34,
                   parent_bg=BG_CARD).grid(row=0, column=2, padx=(S(8), S(16)))

        tk.Label(card, text="代理(可选)", bg=BG_CARD, fg=TEXT, font=("Microsoft YaHei UI", 11)).grid(
            row=1, column=0, sticky="w", padx=(S(16), S(10)), pady=S(8))
        r1 = tk.Frame(card, bg=BG_CARD)
        r1.grid(row=1, column=1, sticky="ew", pady=S(4))
        r1.columnconfigure(2, weight=1)
        tk.Entry(r1, textvariable=self.proxy_var, bg="#1e1438", fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground="#2c1e4d",
                 font=("Microsoft YaHei UI", 11)).grid(row=0, column=0, sticky="ew", ipady=S(6))
        tk.Label(r1, text="   清单地址  ", bg=BG_CARD, fg=TEXT, font=("Microsoft YaHei UI", 11)).grid(row=0, column=1)
        tk.Entry(r1, textvariable=self.manifest_var, bg="#1e1438", fg=TEXT, insertbackground=PINK,
                 relief="flat", highlightthickness=1, highlightbackground="#2c1e4d",
                 font=("Microsoft YaHei UI", 11)).grid(row=0, column=2, sticky="ew", ipady=S(6))
        r1.columnconfigure(0, weight=1)
        r1.columnconfigure(2, weight=3)
        PillButton(card, "刷新版本", command=self.refresh_manifest, kind="pink", height=34,
                   parent_bg=BG_CARD).grid(row=1, column=2, padx=(S(8), S(16)), pady=S(6))

        # 工具行放在渐变上（直接铺在渐变 Canvas 上方，Frame 底色随渐变该高度颜色设置）
        self.force_var = tk.BooleanVar(value=False)

        # 底部栏放在最底部（深紫半透明感用深紫黑）
        bot = tk.Frame(self.main_view, bg="#140b2a", height=S(76), highlightthickness=0)
        bot.pack(side="bottom", fill="x")
        bot.pack_propagate(False)
        tk.Label(bot, text="v0.6", bg="#140b2a", fg=MUTED,
                 font=tkfont.Font(family="Segoe UI", size=10, weight="bold")).pack(side="left", padx=(S(22), S(10)), pady=S(24))
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(bot, textvariable=self.status_var, bg="#140b2a", fg=TEXT,
                 font=tkfont.Font(family="Microsoft YaHei UI", size=10, weight="bold")).pack(side="left", pady=S(24))

        self.btn_main = PillButton(bot, "▶  安装/更新选中", command=lambda: self.run_selected(False),
                                   kind="pink", height=48, padx=34, parent_bg="#140b2a")
        self.btn_main.pack(side="right", padx=(S(10), S(40)), pady=S(14))
        self.btn_all = PillButton(bot, "安装勾选项", command=lambda: self.run_selected(True),
                                  kind="dark", height=48, padx=26, parent_bg="#140b2a")
        self.btn_all.pack(side="right", padx=S(8), pady=S(14))

        self.bot_bar = bot

        logc = self._card_frame(self.main_view)
        self.log_card = logc
        logc.pack(side="bottom", fill="x", padx=S(24), pady=(S(2), S(10)))
        self.log_text = tk.Text(logc, height=4, wrap="word", state="disabled", bg="#0f0921", fg="#d9cff2",
                                insertbackground=PINK, relief="flat", highlightthickness=0,
                                font=("Consolas", 10), padx=S(12), pady=S(8))
        self.log_text.pack(fill="both", expand=True)

        mid = self._card_frame(self.main_view)
        self.mid_frame = mid
        mid.pack(fill="both", expand=True, padx=S(24), pady=(S(54), S(8)))
        self.tree = ttk.Treeview(mid, columns=("check", "name", "local", "online", "src", "status"),
                                 show="headings", selectmode="extended", height=10)
        heads = {"check": ("安装", S(64)), "name": ("Mod 名称", S(360)), "local": ("本地版本", S(130)),
                 "online": ("上线版本", S(130)), "src": ("来源", S(130)), "status": ("状态", S(160))}
        for c, (txt, w) in heads.items():
            self.tree.heading(c, text=txt, anchor="center")
            self.tree.column(c, width=w, anchor="w" if c == "name" else "center", minwidth=S(50), stretch=(c == "name"))
        self.tree.tag_configure("ok", foreground=MINT)
        self.tree.tag_configure("upd", foreground=PINK_BRIGHT)
        self.tree.tag_configure("dim", foreground=DIM)
        sb = SlimScrollbar(mid, command=self.tree.yview, bg=BG_CARD)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(S(6), 0), pady=S(6))
        sb.pack(side="right", fill="y", padx=(0, S(4)), pady=S(8))
        self.tree.bind("<Double-1>", self._toggle_click)
        self.tree.bind("<space>", self._toggle_key)

        # 帮助页背景跟随深紫卡片 + 深底
        hc = self._card_frame(self.help_view)
        self.help_card = hc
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
        self.help_text = ht
        ht.configure(state="disabled")
        self._draw_bg_overlays()
        self.tk.call("lower", str(self.bg_canvas))

    def _layout_nav(self):
        self.nav_canvas.delete("all")
        b1 = PillButton(self.nav_canvas, "模组管理", command=lambda: self._show_tab("mods"),
                        kind="white", height=34, padx=22, parent_bg=BG_NAV_BOX)
        b2 = PillButton(self.nav_canvas, "使用说明", command=lambda: self._show_tab("help"),
                        kind="nav", height=34, padx=22, parent_bg=BG_NAV_BOX)
        gap = S(6)
        total_w = b1.w + b2.w + gap + S(12)
        h = S(44)
        self.nav_canvas.configure(width=total_w, height=h)
        ph = pill_photo(total_w, h, BG_NAV_BOX, BG_HEADER)
        self.nav_canvas._ph = ph
        self.nav_canvas.create_image(0, 0, anchor="nw", image=ph)
        # 直接把按钮放在底图上，不套方形 Frame
        b1.place(in_=self.nav_canvas, x=S(6), y=(h - b1.h) // 2)
        b2.place(in_=self.nav_canvas, x=S(6) + b1.w + gap, y=(h - b2.h) // 2)
        self.nav_buttons = {"mods": b1, "help": b2}

    def _show_tab(self, tab: str):
        b1, b2 = self.nav_buttons["mods"], self.nav_buttons["help"]
        if tab == "mods":
            self.main_view.lift()
            b1.configure_state(kind="white")
            b2.configure_state(kind="nav")
        else:
            self.help_view.lift()
            b1.configure_state(kind="nav")
            b2.configure_state(kind="white")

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
        try:
            if getattr(self, "_old_wndproc", None) and os.name == "nt":
                ctypes.windll.user32.SetWindowLongPtrW(wintypes.HWND(self._hwnd()), -4, ctypes.c_void_p(self._old_wndproc))
                self._old_wndproc = None
        except Exception:
            pass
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
        app.after(800, app.destroy)
    app.mainloop()
