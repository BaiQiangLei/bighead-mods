#!/usr/bin/env python3
"""方案 A 发布工具：把本地 mod 打包 -> 上传 GitHub Releases 或 对象存储(OSS/COS/R2) -> 自动更新 manifest.json。

用法示例:
  python tools/publish.py --config publish-config.json --manifest manifest.json --publish-manifest github
"""

import argparse
import base64
import copy
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
import urllib.parse
import zipfile
from datetime import datetime, timezone


def run_curl(args: list[str], proxy: str = "") -> str:
    cmd = ["curl", "-fsSL", "--retry", "3"] + (["-x", proxy] if proxy else []) + args
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"curl 失败 ({r.returncode}): {r.stderr.decode('utf-8', errors='replace')[:300]}")
    return r.stdout.decode("utf-8", errors="replace")


def get_git_token() -> str:
    r = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                       capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1]
    raise RuntimeError("未在 git 凭据管理器找到 GitHub token，请在配置里手填 token")


def gh_api(token: str, method: str, url: str, body: dict | None = None, proxy: str = "") -> dict:
    args = ["-H", f"Authorization: token {token}", "-H", "Accept: application/vnd.github+json",
            "-H", "Content-Type: application/json; charset=utf-8", "-X", method]
    tmp = None
    if body is not None:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(body, tmp, ensure_ascii=False)
        tmp.close()
        args += ["--data-binary", f"@{tmp.name}"]
    args.append(url)
    try:
        out = run_curl(args, proxy)
        return json.loads(out) if out.strip() else {}
    finally:
        if tmp and os.path.exists(tmp.name):
            os.unlink(tmp.name)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_zip(src: Path, dst: Path, dest_dir: str = "") -> None:
    """确定性 zip（固定时间戳），保证同样文件 SHA-256 不变，避免无意义重传。文件名相对 VODKA 根或套 dest_dir。"""
    prefix = PurePosixPath(dest_dir) if dest_dir else PurePosixPath("")
    pairs = []
    if src.is_dir():
        for f in sorted(src.rglob("*")):
            if f.is_file() and ".git" not in f.parts:
                rel = PurePosixPath(prefix) / PurePosixPath(f.relative_to(src).as_posix())
                pairs.append((f, str(rel)))
    elif zipfile.is_zipfile(src):
        with zipfile.ZipFile(src) as zin:
            raw = {n: zin.read(n) for n in zin.namelist() if not n.endswith("/")}
        for n in sorted(raw):
            rel = PurePosixPath(prefix) / PurePosixPath(n.replace("\\", "/"))
            pairs.append((raw[n], str(rel)))
    else:
        rel = PurePosixPath(prefix) / PurePosixPath(src.name)
        pairs.append((src.read_bytes(), str(rel)))
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
        for data, arc in pairs:
            zi = zipfile.ZipInfo(arc, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(zi, data)


class S3Uploader:
    """纯标准库 S3 SigV4（R2 / COS S3 / MinIO）与 阿里云 OSS V1 签名上传。"""

    def __init__(self, cfg: dict):
        self.kind = cfg.get("kind", "s3")
        self.endpoint = cfg["endpoint"].rstrip("/")
        u = urllib.parse.urlparse(self.endpoint)
        self.host = u.hostname or ""
        self.scheme = u.scheme or "https"
        self.bucket = cfg["bucket"]
        self.region = cfg.get("region", "auto")
        self.ak = cfg["access_key"]
        self.sk = cfg["secret_key"]
        self.path_style = cfg.get("path_style", self.kind != "oss")
        self.public_base = cfg["public_base"].rstrip("/")
        self.prefix = cfg.get("prefix", "").strip("/")

    def _obj_url_and_key(self, key: str) -> tuple[str, str]:
        full_key = f"{self.prefix}/{key}".strip("/") if self.prefix else key
        if self.path_style:
            host = self.host
            path = f"/{self.bucket}/{full_key}"
            url = f"{self.scheme}://{host}{urllib.parse.quote(path, safe='/')}"
            sign_host = host
        else:
            host = f"{self.bucket}.{self.host}"
            path = f"/{full_key}"
            url = f"{self.scheme}://{host}{urllib.parse.quote(path, safe='/')}"
            sign_host = host
        sign_path = f"/{self.bucket}/{full_key}" if self.path_style else path
        # OSS canonicalized resource 始终带 /bucket
        return url, (f"/{self.bucket}/{full_key}", sign_host)

    def upload(self, local: Path, key: str, content_type: str, cache_control: str = "") -> str:
        url, (canon_res, sign_host) = self._obj_url_and_key(key)
        body_hash = sha256_file(local)
        extra = []
        headers = {"Content-Type": content_type, "Host": sign_host}
        if cache_control:
            headers["Cache-Control"] = cache_control
        if self.kind == "oss":
            from email.utils import formatdate
            date = formatdate(timeval=None, localtime=False, usegmt=True)
            headers["Date"] = date
            xoss = ""
            sts = f"PUT\n\n{content_type}\n{date}\n{xoss}{canon_res}"
            sig = base64.b64encode(hmac.new(self.sk.encode(), sts.encode(), hashlib.sha1).digest()).decode()
            headers["Authorization"] = f"OSS {self.ak}:{sig}"
        else:
            now = datetime.now(timezone.utc)
            amzdate = now.strftime("%Y%m%dT%H%M%SZ")
            datestamp = now.strftime("%Y%m%d")
            headers["x-amz-date"] = amzdate
            headers["x-amz-content-sha256"] = body_hash
            signed_names = sorted(k.lower() for k in headers)
            canonical_headers = "".join(f"{k}:{headers[[hk for hk in headers if hk.lower() == k][0]]}\n" for k in signed_names)
            signed_hdr = ";".join(signed_names)
            canon_req = "\n".join(["PUT", urllib.parse.quote(canon_res, safe="/-_.~"), "", canonical_headers, signed_hdr, body_hash])
            scope = f"{datestamp}/{self.region}/s3/aws4_request"
            sts = "\n".join(["AWS4-HMAC-SHA256", amzdate, scope, hashlib.sha256(canon_req.encode()).hexdigest()])

            def hm(key_b, msg):
                return hmac.new(key_b, msg.encode(), hashlib.sha256).digest()

            kdate = hm(("AWS4" + self.sk).encode(), datestamp)
            kreg = hm(kdate, self.region)
            ksvc = hm(kreg, "s3")
            ksign = hm(ksvc, "aws4_request")
            signature = hmac.new(ksign, sts.encode(), hashlib.sha256).hexdigest()
            headers["Authorization"] = f"AWS4-HMAC-SHA256 Credential={self.ak}/{scope}, SignedHeaders={signed_hdr}, Signature={signature}"
        cmd = ["curl", "-fsSL", "--retry", "3", "-X", "PUT"]
        for k, v in headers.items():
            if k.lower() == "host":
                continue  # curl 自动用 URL 的 host
            cmd += ["-H", f"{k}: {v}"]
        cmd += ["--data-binary", f"@{local}", url]
        run_curl(cmd)
        return f"{self.public_base}/{self.prefix}/{key}" if self.prefix else f"{self.public_base}/{key}"


def ensure_gh_release(token: str, repo: str, tag: str, proxy: str) -> dict:
    try:
        return gh_api(token, "GET", f"https://api.github.com/repos/{repo}/releases/tags/{tag}", proxy=proxy)
    except Exception:
        return gh_api(token, "POST", f"https://api.github.com/repos/{repo}/releases",
                      {"tag_name": tag, "name": f"Mod 包 - {tag}", "draft": False, "prerelease": False}, proxy)


def publish_github_file(token: str, repo: str, tag: str, local: Path, asset_name: str, proxy: str) -> tuple[str, str]:
    rel = ensure_gh_release(token, repo, tag, proxy)
    for a in rel.get("assets", []):
        if a["name"] == asset_name:
            gh_api(token, "DELETE", a["url"], proxy=proxy)
    upload_url = rel["upload_url"].split("{")[0]
    tmpjson = run_curl([
        "-H", f"Authorization: token {token}",
        "-H", "Content-Type: application/zip",
        "--data-binary", f"@{local}",
        f"{upload_url}?name={urllib.parse.quote(asset_name)}",
    ], proxy)
    a = json.loads(tmpjson)
    return a["browser_download_url"], a.get("digest", "")


def update_repo_manifest_gh(token: str, repo: str, manifest_path: Path, branch: str, proxy: str) -> None:
    api_url = f"https://api.github.com/repos/{repo}/contents/{manifest_path.name}"
    cur = gh_api(token, "GET", f"{api_url}?ref={branch}", proxy=proxy)
    content_b64 = base64.b64encode(manifest_path.read_bytes()).decode()
    gh_api(token, "PUT", api_url, {
        "message": "Update manifest via tools/publish.py",
        "content": content_b64,
        "sha": cur["sha"],
        "branch": branch,
    }, proxy=proxy)


def main() -> int:
    ap = argparse.ArgumentParser(description="打包发布 mod 并自动改写 manifest.json")
    ap.add_argument("--config", required=True, help="发布配置 json（含密钥，勿提交 git）")
    ap.add_argument("--manifest", default="manifest.json", help="要更新的本地 manifest.json")
    ap.add_argument("--publish-manifest", choices=["none", "github", "s3"], default="none",
                    help="更新完清单后是否直接发布到 GitHub 或上传到对象存储")
    ap.add_argument("--proxy", default="", help="网络代理（可选）")
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    manifest_path = Path(args.manifest)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    backend = cfg.get("backend", "github")
    proxy = args.proxy or cfg.get("proxy", "")

    token = ""
    if backend == "github" or args.publish_manifest == "github":
        token = cfg.get("token") or get_git_token()

    s3 = S3Uploader(cfg["s3"]) if (backend == "s3" or args.publish_manifest == "s3") else None

    with tempfile.TemporaryDirectory() as td:
        stage = Path(td)
        for item in cfg["items"]:
            mid = item["id"]
            ver = str(item["version"])
            src = Path(item["source"])
            asset_name = item.get("asset_name") or f"{mid}-{ver}.zip"
            zip_path = stage / asset_name
            build_zip(src, zip_path, item.get("dest_dir", ""))
            sha = sha256_file(zip_path)

            if backend == "github":
                tag = item.get("tag") or f"mod-{mid}"
                url, digest = publish_github_file(token, cfg["repo"], tag, zip_path, asset_name, proxy)
                if digest.startswith("sha256:") and digest.split(":", 1)[1].lower() != sha:
                    raise RuntimeError(f"{mid} GitHub 返回的 SHA-256 与本地不一致")
            else:
                key = f"{mid}/{ver}/{asset_name}"
                url = s3.upload(zip_path, key, "application/zip")
                print(f"[S3 已上传] {url}")

            # 改写 manifest 里对应条目
            entry = next((m for m in manifest["mods"] if m["id"] == mid), None)
            if entry is None:
                entry = {"id": mid, "name": item.get("name", mid), "type": "zip"}
                manifest["mods"].append(entry)
            for k in ("path", "repo", "release_api", "asset", "asset_regex", "dest", "strip_root", "subpath", "only", "dest_dir"):
                entry.pop(k, None)
            entry["type"] = "zip"
            entry["version"] = ver
            entry["url"] = url
            entry["sha256"] = sha
            print(f"[清单更新] {mid}: {ver} -> {url}")

    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.publish_manifest == "github":
        branch = cfg.get("branch", "main")
        update_repo_manifest_gh(token, cfg["repo"], manifest_path, branch, proxy)
        print(f"[清单已发布] GitHub {cfg['repo']}@{branch}")
    elif args.publish_manifest == "s3":
        murl = s3.upload(manifest_path, "manifest.json", "application/json; charset=utf-8", "no-cache")
        print(f"[清单已发布] {murl}")
        print(f"让客户在界面「清单地址」填: {murl}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
