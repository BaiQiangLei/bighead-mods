#!/usr/bin/env python3
"""把本地文件夹/文件打包成 zip 并给出可粘进 manifest.json 的配置。"""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, type=Path, help="要打包的文件夹或文件")
    ap.add_argument("--out", required=True, type=Path, help="输出 zip 路径（建议 packages/xxx.zip）")
    ap.add_argument("--id", required=True, help="manifest 里的 id")
    ap.add_argument("--version", required=True)
    ap.add_argument("--rel", action="append", default=None,
                    help="只打包相对 source 的子路径（可多次指定），默认整个 source")
    args = ap.parse_args()

    src = args.source.resolve()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    rels = args.rel or ([""] if src.is_dir() else [src.name])
    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rels:
            p = src / r if r else src
            if p.is_dir():
                for f in sorted(p.rglob("*")):
                    if f.is_file():
                        z.write(f, f.relative_to(src).as_posix())
            else:
                z.write(p, p.relative_to(src).as_posix())

    h = hashlib.sha256(args.out.read_bytes()).hexdigest()
    entry = {
        "id": args.id,
        "name": args.id,
        "version": args.version,
        "type": "zip",
        "path": args.out.as_posix(),
        "sha256": h,
    }
    print(json.dumps(entry, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
