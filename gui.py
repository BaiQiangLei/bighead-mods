#!/usr/bin/env python3
"""bighead-mods 图形操作界面（tkinter，仅标准库）。"""

import copy
import json
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import install as core


def cfg_path() -> Path:
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "bighead-mods" / "config.json"


def load_cfg() -> dict:
    p = cfg_path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_cfg(cfg: dict) -> None:
    p = cfg_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


class App(tk.Tk):
    def __init__(self, smoke=False):
        super().__init__()
        self.title("bighead-mods 安装/更新")
        self.geometry("860x620")
        self.minsize(720, 500)
        self.cfg = load_cfg()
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
            self.after(200, lambda: self.refresh_manifest(initial=True))

    def _build(self):
        top = ttk.Frame(self, padding=(10, 10, 10, 4))
        top.pack(fill="x")
        ttk.Label(top, text="安装目录(启动器所在文件夹):").grid(row=0, column=0, sticky="w")
        self.target_var = tk.StringVar(value=self.cfg.get("target", ""))
        ttk.Entry(top, textvariable=self.target_var).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(top, text="浏览…", command=self.pick_target).grid(row=0, column=2)

        ttk.Label(top, text="代理(可选,如 http://127.0.0.1:7890):").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.proxy_var = tk.StringVar(value=self.cfg.get("proxy", ""))
        ttk.Entry(top, textvariable=self.proxy_var).grid(row=1, column=1, sticky="ew", padx=6, pady=(6, 0))
        ttk.Button(top, text="刷新清单", command=self.refresh_manifest).grid(row=1, column=2, padx=(0, 0), pady=(6, 0))
        top.columnconfigure(1, weight=1)

        bar = ttk.Frame(self, padding=(10, 4))
        bar.pack(fill="x")
        ttk.Button(bar, text="全选", command=lambda: self._set_all(True)).pack(side="left", padx=(0, 4))
        ttk.Button(bar, text="全不选", command=lambda: self._set_all(False)).pack(side="left", padx=4)
        ttk.Button(bar, text="为选中项指定本地包…", command=self.pick_local_override).pack(side="left", padx=12)
        ttk.Button(bar, text="清除本地覆盖", command=self.clear_override).pack(side="left", padx=4)
        self.force_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="强制重装(忽略已是最新)", variable=self.force_var).pack(side="right")

        mid = ttk.Frame(self, padding=(10, 0, 10, 4))
        mid.pack(fill="x")
        cols = ("check", "name", "ver", "local", "status")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="extended", height=10)
        heads = {"check": ("安装", 44), "name": ("Mod 名称", 230), "ver": ("清单版本", 120),
                 "local": ("本机已装", 100), "status": ("来源 / 状态", 320)}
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

        logbar = ttk.Frame(self, padding=(10, 0))
        logbar.pack(fill="x")
        ttk.Label(logbar, text="双击或按空格切换勾选。安装时会先在后台下载/解压,完成后下方显示日志。").pack(anchor="w")

        actions = ttk.Frame(self, padding=(10, 4))
        actions.pack(fill="x")
        self.btn_sel = ttk.Button(actions, text="安装/更新选中", command=lambda: self.run_selected(False))
        self.btn_sel.pack(side="left", padx=(0, 6))
        self.btn_all = ttk.Button(actions, text="安装/更新全部(已勾选的)", command=lambda: self.run_selected(True))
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
                    self.status_var.set("清单已刷新")
                elif kind == "done":
                    self.busy = False
                    self.btn_sel.configure(state="normal")
                    self.btn_all.configure(state="normal")
                    self.status_var.set(payload)
                    self._refresh_status_column()
                elif kind == "error":
                    self.busy = False
                    self.btn_sel.configure(state="normal")
                    self.btn_all.configure(state="normal")
                    messagebox.showerror("出错", payload, parent=self)
        except queue.Empty:
            pass
        self.after(100, self._drain)

    def _save_cfg(self):
        self.cfg["target"] = self.target_var.get().strip()
        self.cfg["proxy"] = self.proxy_var.get().strip()
        save_cfg(self.cfg)

    def _close(self):
        self._save_cfg()
        self.destroy()

    def pick_target(self):
        d = filedialog.askdirectory(title="选择 VODKA 启动器所在文件夹")
        if d:
            self.target_var.set(d)
            self._save_cfg()
            self._refresh_status_column()

    def refresh_manifest(self, initial=False):
        proxy = self.proxy_var.get().strip()
        src = core.default_manifest_source()
        self.status_var.set("正在读取清单…")

        def work():
            try:
                manifest, base_dir = core.load_manifest(src, proxy)
                self.queue.put(("manifest", (manifest, base_dir)))
            except Exception as e:
                if initial:
                    # 离线或 raw 不通时尝试本地清单
                    try:
                        manifest, base_dir = core.load_manifest(str(Path(__file__).resolve().parent / "manifest.json"), "")
                        self.queue.put(("manifest", (manifest, base_dir)))
                        return
                    except Exception:
                        pass
                self.queue.put(("error", f"读取清单失败: {e}"))

        threading.Thread(target=work, daemon=True).start()

    def _effective_entry(self, e: dict) -> dict:
        ov = self.cfg.get("overrides", {}).get(e["id"])
        if ov:
            e = copy.deepcopy(e)
            e.pop("url", None)
            e.pop("sha256", None)
            e["path"] = ov
        return e

    def _reload_table(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        self.entries = core.order_mods(self.manifest.get("mods", []))
        overrides = self.cfg.setdefault("overrides", {})
        for e in self.entries:
            e = self._effective_entry(e)
            default_on = e.get("default_checked", True)
            self.checked[e["id"]] = bool(default_on)
            tag = f" ✓已改本地包" if e["id"] in overrides else ""
            self.tree.insert("", "end", iid=e["id"], values=("☑" if self.checked[e["id"]] else "☐",
                             (e.get("name") or e["id"]) + tag, e.get("version", ""), "—", ""))
        self._refresh_status_column()

    def _refresh_status_column(self):
        target_s = self.target_var.get().strip().strip('"')
        state = {}
        base_dir = self.base_dir
        if target_s and Path(target_s).is_dir():
            state = core.load_state(Path(target_s))
        for e in self.entries:
            ee = self._effective_entry(e)
            iid = ee["id"]
            if not self.tree.exists(iid):
                continue
            prev = state.get(iid, {}).get("version")
            manual_present = False
            if prev is None and target_s and Path(target_s).is_dir():
                det = ee.get("detect", [])
                if det and all((Path(target_s) / rel).exists() for rel in det):
                    manual_present = True
            prev_s = prev if prev else ("已装(手动)" if manual_present else "未安装")
            src_s = core.source_state(ee, base_dir, None)
            if prev is None and not manual_present:
                st = "未安装"
            elif manual_present:
                st = "已装(手动),点安装可接管"
            elif str(prev) == str(ee.get("version")):
                st = "已是最新"
            else:
                st = "可更新"
            req = ee.get("requires")
            extra = (" | 需先装: " + ",".join(req)) if req else ""
            self.tree.item(iid, values=("☑" if self.checked.get(iid, False) else "☐",
                                        self.tree.item(iid, "values")[1], ee.get("version", ""),
                                        prev_s, f"{src_s} · {st}{extra}"))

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

    def _selected_ids(self):
        return list(self.tree.selection())

    def pick_local_override(self):
        sels = self._selected_ids()
        if not sels:
            messagebox.showinfo("提示", "先在列表里点击选中一行（再双击勾选）。", parent=self)
            return
        mid = sels[0]
        if messagebox.askyesno("本地包类型", "选【是】选择压缩包 .zip，选【否】选择本地文件夹。", parent=self):
            p = filedialog.askopenfilename(title="选择 mod 压缩包", filetypes=[("ZIP", "*.zip"), ("所有文件", "*.*")])
        else:
            p = filedialog.askdirectory(title="选择 mod 文件所在的文件夹（内容会装进 VODKA 根目录）")
        if p:
            self.cfg.setdefault("overrides", {})[mid] = p
            save_cfg(self.cfg)
            self._reload_table()

    def clear_override(self):
        for mid in self._selected_ids():
            self.cfg.get("overrides", {}).pop(mid, None)
        save_cfg(self.cfg)
        self._reload_table()

    def run_selected(self, all_checked: bool):
        if self.busy:
            return
        target_s = self.target_var.get().strip().strip('"')
        target = Path(target_s)
        if not target_s or not target.is_dir():
            messagebox.showwarning("目录无效", "请先选择正确的 VODKA 安装文件夹。", parent=self)
            return
        if not self.manifest:
            messagebox.showinfo("提示", "清单还没读取成功，请先点“刷新清单”。", parent=self)
            return
        if all_checked:
            ids = [e["id"] for e in self.entries if self.checked.get(e["id"], False)]
        else:
            sels = self._selected_ids()
            ids = sels if sels else [e["id"] for e in self.entries if self.checked.get(e["id"], False)]
        if not ids:
            messagebox.showinfo("提示", "没有勾选任何 Mod。", parent=self)
            return

        eff_manifest = {"mods": [self._effective_entry(e) for e in self.entries]}
        proxy = self.proxy_var.get().strip()
        force = self.force_var.get()
        self._save_cfg()
        self.busy = True
        self.btn_sel.configure(state="disabled")
        self.btn_all.configure(state="disabled")
        self.status_var.set("正在执行…")

        def work():
            ok, failed = [], []
            state_target = Path(target)
            import install as core_local
            st = core_local.load_state(state_target)
            ordered = core.order_mods(eff_manifest["mods"])
            ordered_ids = [e["id"] for e in ordered if e["id"] in ids]
            for mid in ordered_ids:
                entry = next(e for e in ordered if e["id"] == mid)
                try:
                    core.install_one(entry, state_target, st, self.base_dir, None, proxy,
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
    smoke = "--smoke-test" in os.sys.argv
    app = App(smoke=smoke)
    if smoke:
        app.after(400, app.destroy)
    app.mainloop()
