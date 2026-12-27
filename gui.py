#!/usr/bin/env python3
"""bighead-mods 图形操作界面（tkinter，仅标准库）。"""

import copy
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import install as core


TTL = 15 * 60  # 在线版本缓存 15 分钟，避免触发 GitHub 限流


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


def pe_versions(paths: list[Path]) -> dict[str, str]:
    """一次 PowerShell 调用批量读取 PE 文件版本号。"""
    if not paths:
        return {}
    ps = "$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + ";".join(
        f"Write-Output ('{i}|' + (Get-Item -LiteralPath '{str(p)}').VersionInfo.FileVersion)"
        for i, p in enumerate(paths)
    )
    r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    out = {}
    for line in r.stdout.splitlines():
        if "|" in line:
            i_s, ver = line.split("|", 1)
            if i_s.strip().isdigit():
                out[int(i_s.strip())] = ver.strip()
    return {i: v for i, v in out.items() if v}


class App(tk.Tk):
    def __init__(self, smoke=False):
        super().__init__()
        self.title("bighead-mods 安装/更新")
        self.geometry("900x640")
        self.minsize(760, 520)
        self.cfg = load_json(cfg_path())
        self.online_cache = load_json(cfg_dir() / "online-cache.json")
        self.local_versions = {}
        self.online_versions = {}
        self.resolved = {}
        self.queue = queue.Queue()
        self.manifest = None
        self.base_dir = Path.cwd()
        self.entries = []
        self.checked = {}
        self.busy = False

        self._build()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(100, self._drain)
        if not smoke:
            self.after(200, self.refresh_manifest)

    def _build(self):
        top = ttk.Frame(self, padding=(10, 10, 10, 4))
        top.pack(fill="x")
        ttk.Label(top, text="安装目录(启动器所在文件夹):").grid(row=0, column=0, sticky="w")
        self.target_var = tk.StringVar(value=self.cfg.get("target", ""))
        e = ttk.Entry(top, textvariable=self.target_var)
        e.grid(row=0, column=1, sticky="ew", padx=6)
        e.bind("<FocusOut>", lambda _e: self._target_changed())
        ttk.Button(top, text="浏览…", command=self.pick_target).grid(row=0, column=2)

        ttk.Label(top, text="代理(可选,如 socks5://127.0.0.1:3067):").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.proxy_var = tk.StringVar(value=self.cfg.get("proxy", ""))
        ttk.Entry(top, textvariable=self.proxy_var).grid(row=1, column=1, sticky="ew", padx=6, pady=(6, 0))
        ttk.Button(top, text="刷新清单/版本", command=self.refresh_manifest).grid(row=1, column=2, pady=(6, 0))
        ttk.Label(top, text="清单地址(留空用官方默认,可填 OSS 直链):").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.manifest_var = tk.StringVar(value=self.cfg.get("manifest_src", ""))
        ttk.Entry(top, textvariable=self.manifest_var).grid(row=2, column=1, columnspan=2, sticky="ew", padx=6, pady=(6, 0))
        top.columnconfigure(1, weight=1)

        bar = ttk.Frame(self, padding=(10, 4))
        bar.pack(fill="x")
        ttk.Button(bar, text="全选", command=lambda: self._set_all(True)).pack(side="left", padx=(0, 4))
        ttk.Button(bar, text="全不选", command=lambda: self._set_all(False)).pack(side="left", padx=4)
        ttk.Button(bar, text="指定本地包…", command=self.pick_local_override).pack(side="left", padx=12)
        ttk.Button(bar, text="清除本地覆盖", command=self.clear_override).pack(side="left", padx=4)
        self.force_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="强制重装", variable=self.force_var).pack(side="right")

        mid = ttk.Frame(self, padding=(10, 0, 10, 4))
        mid.pack(fill="both", expand=False)
        cols = ("check", "name", "local", "online", "status")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="extended", height=12)
        heads = {"check": ("安装", 44), "name": ("Mod 名称", 240), "local": ("本地版本", 120),
                 "online": ("上线版本", 120), "status": ("来源 / 状态", 330)}
        for c, (txt, w) in heads.items():
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor="w" if c in ("name", "status") else "center", minwidth=60)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(mid, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        mid.rowconfigure(0, weight=1)
        mid.columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", self._toggle_click)
        self.tree.bind("<space>", self._toggle_key)

        ttk.Label(self, text="双击或按空格切换勾选。「上线版本」自动从官方 GitHub/Forgejo 查询最新版，勾选安装即安装该最新版。",
                  padding=(10, 0)).pack(anchor="w")

        actions = ttk.Frame(self, padding=(10, 4))
        actions.pack(fill="x")
        self.btn_sel = ttk.Button(actions, text="安装/更新选中", command=lambda: self.run_selected(False))
        self.btn_sel.pack(side="left", padx=(0, 6))
        self.btn_all = ttk.Button(actions, text="安装/更新勾选项", command=lambda: self.run_selected(True))
        self.btn_all.pack(side="left", padx=6)
        self.status_var = tk.StringVar(value="就绪")
        ttk.Label(actions, textvariable=self.status_var).pack(side="right")

        bot = ttk.Frame(self, padding=(10, 0, 10, 10))
        bot.pack(fill="both", expand=True)
        self.log_text = tk.Text(bot, height=12, wrap="word", state="disabled", font=("Consolas", 9))
        lsb = ttk.Scrollbar(bot, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=lsb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        lsb.pack(side="right", fill="y")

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
                    manifest, base_dir = payload
                    self.manifest = manifest
                    self.base_dir = base_dir
                    self._reload_table()
                    self._start_local_scan()
                    self._start_online_fetch()
                elif kind == "online":
                    mid, info = payload
                    self.online_versions[mid] = info["version"]
                    self.online_cache[mid] = {**info, "ts": time.time()}
                    self.resolved[mid] = info
                    self.status_var.set(f"上线版本已查到 {sum(1 for v in self.online_versions.values() if v != '查询中…')}/{len(self.entries)}")
                    self._refresh_status_column()
                elif kind == "local":
                    self.local_versions.update(payload)
                    self._refresh_status_column()
                elif kind == "done":
                    self.busy = False
                    self.btn_sel.configure(state="normal")
                    self.btn_all.configure(state="normal")
                    self.status_var.set(payload)
                    self._start_local_scan()
                elif kind == "error":
                    messagebox.showerror("出错", payload, parent=self)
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

    def _target_changed(self):
        self._save_cfg()
        self._start_local_scan()

    def refresh_manifest(self):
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
                    self.queue.put(("error", f"读取清单失败: {e2}"))

        threading.Thread(target=work, daemon=True).start()

    def _effective_local_entry(self, e: dict) -> dict:
        ov = self.cfg.get("overrides", {}).get(e["id"])
        if ov:
            e = copy.deepcopy(e)
            for k in ("url", "sha256", "repo", "release_api"):
                e.pop(k, None)
            e["path"] = ov
            e.pop("version_online", None)
        return e

    def _reload_table(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        self.entries = core.order_mods(self.manifest.get("mods", []))
        overrides = self.cfg.setdefault("overrides", {})
        self.online_versions = {}
        self.resolved = {}
        for e in self.entries:
            self.checked[e["id"]] = bool(e.get("default_checked", True))
            tag = " ✓本地指定" if e["id"] in overrides else ""
            self.tree.insert("", "end", iid=e["id"], values=("☑" if self.checked[e["id"]] else "☐",
                             (e.get("name") or e["id"]) + tag, "…", "…", ""))
        # 先填上缓存/清单版本, 查询回来再刷新
        for e in self.entries:
            mid = e["id"]
            cached = self.online_cache.get(mid)
            if cached and time.time() - cached.get("ts", 0) < TTL:
                self.online_versions[mid] = cached["version"]
                self.resolved[mid] = cached
            elif e.get("repo") or e.get("release_api"):
                self.online_versions[mid] = "查询中…"
            else:
                self.online_versions[mid] = str(e.get("version", "—")) + ("(本地)" if not e.get("url") else "")
            self.online_versions[mid] = self.online_versions[mid]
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
            save_json(cfg_dir() / "online-cache.json", self.online_cache)
            return

        def work():
            for mid, e in todo:
                try:
                    info = core.latest_release(e, proxy)
                    self.queue.put(("online", (mid, info)))
                except Exception as ex:
                    self.queue.put(("online", (mid, {"version": f"获取失败", "err": str(ex)[:80]})))
                    self.log(f"[版本查询失败] {mid}: {ex}")
            save_json(cfg_dir() / "online-cache.json", self.online_cache)

        threading.Thread(target=work, daemon=True).start()

    def _start_local_scan(self):
        target_s = self.target_var.get().strip().strip('"')
        target = Path(target_s) if target_s else None
        base_dir = self.base_dir
        entries = [self._effective_local_entry(e) for e in self.entries]

        def work():
            res = {}
            state = core.load_state(target) if (target and target.is_dir()) else {}
            pe_todo = {}
            for e in entries:
                mid = e["id"]
                prev = state.get(mid, {}).get("version")
                if prev:
                    res[mid] = str(prev)
                    continue
                det = e.get("detect", [])
                if target and target.is_dir() and det and all((target / r).exists() for r in det):
                    pe = next((target / r for r in det if r.lower().endswith((".asi", ".dll", ".exe"))), None)
                    if pe:
                        pe_todo[mid] = pe
                    else:
                        res[mid] = "已装"
                else:
                    res[mid] = "未安装"
            pe_map = pe_versions(list(pe_todo.values()))
            for idx, mid in enumerate(pe_todo.keys()):
                res[mid] = pe_map.get(idx, "已装")
            self.queue.put(("local", res))

        threading.Thread(target=work, daemon=True).start()

    def _refresh_status_column(self):
        for e in self.entries:
            mid = e["id"]
            if not self.tree.exists(mid):
                continue
            ee = self._effective_local_entry(e)
            loc = self.local_versions.get(mid, "…")
            onl = self.online_versions.get(mid, "…")
            src_s = core.source_state(ee, self.base_dir, None)
            if loc == "未安装":
                st = "未安装"
            elif onl in ("查询中…", "获取失败"):
                st = f"已安装 · {onl if onl == '获取失败' else ''}".strip(" ·") or "已安装"
            elif loc == "已装":
                st = "已安装(本地版本未识别,勾强制重装可更新)"
            elif norm_ver(loc) == norm_ver(onl):
                st = "已是最新"
            else:
                st = f"可更新到 {onl}"
            req = ee.get("requires")
            extra = (" | 依赖: " + ",".join(req)) if req else ""
            vals = list(self.tree.item(mid, "values"))
            self.tree.item(mid, values=("☑" if self.checked.get(mid, False) else "☐", vals[1], loc, onl,
                                        f"{src_s} · {st}{extra}"))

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
            save_json(cfg_path(), self.cfg)
            self._reload_table()
            self._start_local_scan()

    def clear_override(self):
        for mid in self.tree.selection():
            self.cfg.get("overrides", {}).pop(mid, None)
        save_json(cfg_path(), self.cfg)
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
            messagebox.showinfo("提示", "清单还没读取成功，请先点“刷新清单/版本”。", parent=self)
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
        self.btn_sel.configure(state="disabled")
        self.btn_all.configure(state="disabled")
        self.status_var.set("正在执行…")

        def work():
            ok, failed = [], []
            st = core.load_state(target)
            ordered = [base_entries[mid] for mid in [e["id"] for e in core.order_mods(self.entries)] if mid in ids]
            for entry in ordered:
                mid = entry["id"]
                e = copy.deepcopy(entry)
                # 已查得上线版本且未本地覆盖: 直接复用, 不重复打 API
                if (e.get("repo") or e.get("release_api")) and mid not in self.cfg.get("overrides", {}):
                    info = resolved_map.get(mid)
                    try:
                        if not info or "url" not in info:
                            info = core.latest_release(e, proxy)
                    except Exception as ex:
                        self.log(f"[失败] {mid}: 获取线上版本失败 {ex}")
                        failed.append(mid)
                        continue
                    e = copy.deepcopy(e)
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
            if failed:
                self.queue.put(("error", "以下 Mod 未能安装:\n" + "\n".join(failed) + "\n\n详情见下方日志。"))

        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    import sys
    smoke = "--smoke-test" in sys.argv
    app = App(smoke=smoke)
    if smoke:
        app.after(400, app.destroy)
    app.mainloop()
