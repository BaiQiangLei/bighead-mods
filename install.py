#!/usr/bin/env python3
"""清单驱动的 mod 安装/更新器（仅用 Python 标准库，CLI 与 GUI 共用）。"""

import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile


STATE_FILE = ".mod-pack-state.json"
DEFAULT_MANIFEST_URL = "https://raw.githubusercontent.com/BaiQiangLei/bighead-mods/main/manifest.json"


def norm_rel(p: str) -> str:
    p = p.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p


def fetch_text(url: str, proxy: str = "") -> str:
    if url.startswith(("http://", "https://")):
        cmd = ["curl", "-fsSL", "--retry", "3", "--max-time", "60"]
        if proxy:
            cmd += ["-x", proxy]
        cmd.append(url)
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        if r.returncode == 0:
            return r.stdout
        req = urllib.request.urlopen(url, timeout=30)
        return req.read().decode("utf-8")
    return Path(url).read_text(encoding="utf-8")


def download(url: str, dst: Path, proxy: str = "") -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["curl", "-fsSL", "--retry", "3", "--connect-timeout", "20", "-o", str(dst)]
    if proxy:
        cmd += ["-x", proxy]
    cmd.append(url)
    r = subprocess.run(cmd, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if r.returncode != 0:
        if dst.exists():
            dst.unlink()
        raise RuntimeError(f"下载失败: {url}")


def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(src_arg: str, proxy: str = "") -> tuple[dict, Path]:
    manifest = json.loads(fetch_text(src_arg, proxy))
    is_url = src_arg.startswith(("http://", "https://"))
    base_dir = Path.cwd() if is_url else Path(src_arg).resolve().parent
    return manifest, base_dir


def default_manifest_source() -> str:
    if getattr(sys, "frozen", False):
        beside_exe = Path(sys.executable).resolve().parent / "manifest.json"
        if beside_exe.exists():
            return str(beside_exe)
    else:
        local = Path(__file__).resolve().parent / "manifest.json"
        if local.exists():
            return str(local)
    return DEFAULT_MANIFEST_URL


def resolve_source(entry: dict, base_dir: Path, packages_dir: Path | None, cache_dir: Path, proxy: str) -> Path:
    version = str(entry["version"])
    if entry.get("url"):
        tag = entry.get("sha256", "")[:12] or str(abs(hash(entry["url"])))
        ext = entry.get("ext", ".zip" if entry["type"] != "file" else ".bin")
        dst = cache_dir / f"{entry['id']}-{version}-{tag}{ext}"
        if not dst.exists():
            download(entry["url"], dst, proxy)
        return dst
    if entry.get("path"):
        p = Path(entry["path"])
        if not p.is_absolute():
            base = packages_dir if packages_dir is not None else base_dir
            p = (base / p).resolve()
        if not p.exists():
            raise FileNotFoundError(f"本地包不存在: {p}")
        return p
    raise ValueError(f"{entry['id']}: 缺少 url 或 path")


def source_state(entry: dict, base_dir: Path, packages_dir: Path | None) -> str:
    if entry.get("url"):
        return "在线下载"
    p = Path(entry.get("path", ""))
    if not p.is_absolute():
        base = packages_dir if packages_dir is not None else base_dir
        p = (base / p).resolve()
    return "本地包就绪" if p.exists() else "缺本地包"


def check_hash(entry: dict, p: Path) -> None:
    want = entry.get("sha256")
    if want:
        if not p.is_file():
            raise RuntimeError(f"{entry['id']}: 文件夹源不支持 sha256 校验")
        got = sha256_of(p)
        if got.lower() != want.lower():
            raise RuntimeError(f"{entry['id']}: SHA-256 不匹配 (期望 {want[:12]}..., 实际 {got[:12]}...)")


def filter_rels(rel: str, exclude: list[str]) -> bool:
    return not any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(Path(rel).name, pat) for pat in exclude)


def extract_zip(src: Path, tmp: Path, strip_root: str, exclude: list[str]) -> None:
    with zipfile.ZipFile(src) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        top_dirs = set()
        for n in names:
            parts = n.replace("\\", "/").split("/")
            top_dirs.add(parts[0] if len(parts) > 1 else "")
        prefix = strip_root
        if prefix == "auto":
            only = top_dirs.pop() if (len(top_dirs) == 1 and "" not in top_dirs) else ""
            prefix = "" if only in ("plugins", "mods") else ((only + "/") if only else "")
        elif prefix:
            prefix = prefix.rstrip("/") + "/"
        zf.extractall(tmp)
    written = []
    for p in sorted(tmp.rglob("*")):
        if not p.is_file():
            continue
        rel = norm_rel(str(p.relative_to(tmp)))
        if prefix:
            if not rel.startswith(prefix):
                continue
            rel = rel[len(prefix):]
        if rel and filter_rels(rel, exclude):
            written.append((p, rel))
    tmp2 = tmp.with_name(tmp.name + "-out")
    for p, rel in written:
        out = tmp2 / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(out))
    shutil.rmtree(tmp, ignore_errors=True)
    tmp2.rename(tmp)


def copy_dir_filtered(src: Path, dst: Path, strip_root: str, exclude: list[str]) -> None:
    for p in sorted(src.rglob("*")):
        if not p.is_file():
            continue
        rel = norm_rel(str(p.relative_to(src)))
        if strip_root and strip_root != "auto" and rel.startswith(strip_root.rstrip("/") + "/"):
            rel = norm_rel(rel[len(strip_root.rstrip("/")) + 1:])
        if filter_rels(rel, exclude):
            out = dst / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(p), str(out))


def write_tree(tmp: Path, target: Path, preserve: set[str]) -> list[str]:
    written = []
    for p in sorted(tmp.rglob("*")):
        if not p.is_file():
            continue
        rel = norm_rel(str(p.relative_to(tmp)))
        dst = target / rel
        if rel in preserve and dst.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(p), str(dst))
        written.append(rel)
    return written


def set_ini(path: Path, values: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.exists() else []
    remaining = dict(values)
    out = []
    for line in lines:
        s = line.strip()
        if s and not s.startswith(("#", ";")) and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in remaining:
                out.append(f"{k}={remaining.pop(k)}")
                continue
        out.append(line)
    for k, v in remaining.items():
        out.append(f"{k}={v}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def apply_ini(target: Path, ini: dict) -> None:
    for rel, kv in ini.items():
        set_ini(target / rel, kv)


def load_state(target: Path) -> dict:
    p = target / STATE_FILE
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def save_state(target: Path, state: dict) -> None:
    (target / STATE_FILE).write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def order_mods(mods: list[dict]) -> list[dict]:
    by_id = {m["id"]: m for m in mods}
    done, out = set(), []

    def visit(mid):
        if mid in done:
            return
        for dep in by_id[mid].get("requires", []):
            if dep in by_id:
                visit(dep)
        done.add(mid)
        out.append(by_id[mid])

    for m in mods:
        visit(m["id"])
    return out


def install_one(entry: dict, target: Path, state: dict, base_dir: Path, packages_dir: Path | None,
               proxy: str, log=print, force: bool = False) -> bool:
    mid = entry["id"]
    prev = state.get(mid)
    if not force and prev and prev.get("version") == str(entry["version"]) and prev.get("type") == entry["type"]:
        log(f"[跳过] {mid} ({entry['version']}) 已是最新")
        return True
    log(f"[处理] {mid} -> {entry['version']}")
    cache_dir = target / ".mod-pack-cache"
    src = resolve_source(entry, base_dir, packages_dir, cache_dir, proxy)
    check_hash(entry, src)
    typ = entry["type"]
    if typ == "installer":
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            extract_zip(src, tmp / "a", "auto", [])
            found = list((tmp / "a").rglob(entry["installer"]))
            if not found:
                raise FileNotFoundError(f"包内找不到安装器: {entry['installer']}")
            cmd = [str(found[0])] + list(entry.get("installer_args", [])) + [str(target)]
            if str(cmd[0]).lower().endswith((".cmd", ".bat")):
                cmd = ["cmd", "/c"] + cmd
            r = subprocess.run(cmd, cwd=str(found[0].parent),
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if r.returncode != 0:
                raise RuntimeError(f"安装器返回码 {r.returncode}")
        written = []
    elif typ == "zip":
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "ex"
            tmp.mkdir()
            if src.is_dir():
                copy_dir_filtered(src, tmp, entry.get("strip_root", "auto"), entry.get("exclude", []))
            else:
                extract_zip(src, tmp, entry.get("strip_root", "auto"), entry.get("exclude", []))
            preserve = {norm_rel(x) for x in entry.get("preserve", [])}
            written = write_tree(tmp, target, preserve)
        for old_rel in (prev or {}).get("files", []):
            if old_rel not in written:
                op = target / old_rel
                if op.is_file():
                    op.unlink()
    elif typ == "file":
        dst = target / norm_rel(entry["dest"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(src), str(dst))
        written = [norm_rel(entry["dest"])]
    else:
        raise ValueError(f"未知 type: {typ}")

    if entry.get("ini"):
        apply_ini(target, entry["ini"])
    state[mid] = {"version": str(entry["version"]), "type": typ, "files": written}
    save_state(target, state)
    return True


def run_install(manifest: dict, target: Path, base_dir: Path, ids: list[str] | None = None,
                packages_dir: Path | None = None, proxy: str = "", log=print, force: bool = False) -> list[str]:
    mods = order_mods(manifest["mods"])
    only = set(ids) if ids else None
    state = load_state(target)
    done = []
    for entry in mods:
        mid = entry["id"]
        if only is not None and mid not in only:
            continue
        install_one(entry, target, state, base_dir, packages_dir, proxy, log=log, force=force)
        done.append(mid)
    return done


def main() -> int:
    ap = argparse.ArgumentParser(description="bighead-mods 安装/更新器")
    ap.add_argument("--target", default=os.environ.get("MOD_PACK_TARGET"), help="VODKA 目录路径")
    ap.add_argument("--manifest", default=None, help="清单路径或 URL，默认脚本旁边的 manifest.json")
    ap.add_argument("--packages", type=Path, default=None, help="本地包目录（用于清单里的相对 path）")
    ap.add_argument("--only", default="", help="只安装/更新逗号分隔的 id")
    ap.add_argument("--force", action="store_true", help="版本相同也强制重装")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划不写入")
    ap.add_argument("--proxy", default="", help="代理地址，例如 http://127.0.0.1:7890")
    args = ap.parse_args()

    if not args.target:
        ap.error("必须提供 --target 指向你的 VODKA 目录（或设置环境变量 MOD_PACK_TARGET）")
    target = Path(args.target).resolve()
    if not target.is_dir():
        ap.error(f"目标目录不存在: {target}")

    src_arg = args.manifest or default_manifest_source()
    manifest, base_dir = load_manifest(src_arg, args.proxy)
    mods = order_mods(manifest["mods"])
    only = {s.strip() for s in args.only.split(",") if s.strip()}
    packages_dir = args.packages.resolve() if args.packages else None

    if args.dry_run:
        for entry in mods:
            mid = entry["id"]
            if only and mid not in only:
                continue
            print(f"[计划] {mid} {entry['version']} ({source_state(entry, base_dir, packages_dir)})")
        return 0

    ids = [m["id"] for m in mods if not only or m["id"] in only]
    try:
        run_install(manifest, target, base_dir, ids, packages_dir, args.proxy)
    except Exception as e:
        print(f"[失败] {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
