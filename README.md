# bighead-mods

GTA VI (1.0.2.1) VODKA 生态 mod 的安装 / 更新小工具。一个 `manifest.json` 清单 + 一个零依赖 Python 脚本，装好一次以后，别人改完清单再跑一次就能更新。

## 原理（先做最简单的）

```
manifest.json (放 GitHub 上)
   ├── 每个 mod 一条: id / version / type / url 或本地 path / sha256 ...
   └── type: zip(解压覆盖) / file(单文件) / installer(调官方安装器)
install.py
   └── 对比目标目录里的 .mod-pack-state.json (上次装了什么版本)
       ├── 版本没变 -> 跳过
       └── 版本变了 -> 下载 -> 校验 sha256 -> 解压到临时目录 -> 写入目标 -> 清理旧文件
       └── 始终不动 preserve 列表里的文件 (用户配置), 可写入指定 ini 键
```

以后加新 mod 或出新版本，只需要改 `manifest.json` 里的 `version` 和 `url`(或本地包)。

## 用法

**普通用户（推荐：图形界面，不用装 Python）**：到 [Releases](https://github.com/BaiQiangLei/bighead-mods/releases) 只需下载 **`bighead-mods.exe`**（就是图形界面版），双击打开即可：

- 顶部选安装目录（启动器所在文件夹）
- 下面列出清单里的所有 Mod，勾选要装的（双击或空格切换勾选）
- 本地包没就绪的行（显示「缺本地包」）选中后点「为选中项指定本地包…」可以临时指到电脑上的 zip 或文件夹，下次自动记住
- 点「安装/更新选中」即可；已经是最新的会自动跳过，单个失败不影响其他项继续

**命令行参数（需要带参数跑的话，可以写 .bat 调同一个 exe；不带参数默认不开控制台黑框，命令行批量用建议直接 `python install.py`）**。

**开发者/自定义清单**（需要 Windows + Python 3.10 以上，只用标准库）：

```powershell
# 全部安装/更新
python install.py --target "C:\game\gta6\vodka-continued-win64-1.0.2"

# 先看一下会做什么，不写入
python install.py --target "C:\game\gta6\vodka-continued-win64-1.0.2" --dry-run

# 只装某几个
python install.py --target "..." --only modmee,modmee-zh-cn

# 从网络上的清单更新（推上 GitHub 后，不用本地改脚本）
python install.py --target "..." --manifest "https://raw.githubusercontent.com/BaiQiangLei/bighead-mods/main/manifest.json"

# 连不上 GitHub 时走本地代理（可选）
python install.py --target "..." --proxy "http://127.0.0.1:7890"
```

本地路径写在 `path` 里的包默认相对 `manifest.json` 所在目录找，也可以用 `--packages` 指定一个统一存放本地包的文件夹。目前 `visf-port`（`VISF-VISE-Port`）已改为官方 Release 在线源（`git.gtahub.st/froudump/VISF-VISE-Port` 的 `release_api` + `asset_regex`），自动查询最新版本；`mods.ini` 用 `preserve` 保留已有文件，并通过 `ini_defaults` 只补齐缺失的 `intimacy.*` 默认键、不覆盖用户已改设置。下载和查询 `git.gtahub.st` 时建议配置可用代理。

## manifest 字段说明

| 字段 | 说明 |
|---|---|
| `id` | 唯一标识，写进状态文件 |
| `version` | 版本字符串，变了才会重装（强制重装用 `--force`） |
| `type` | `zip`（解压包）/ `file`（单个文件）/ `installer`（调包内官方安装脚本） |
| `url` / `path` | 二选一。`url` 走网络下载；`path` 用本地 zip/文件（适合不适合公开托管的 mod） |
| `sha256` | 可选。填了下载后会校验，不符即中止该条 |
| `strip_root` | 默认 `auto`（所有文件都在同一顶层文件夹下就剥掉那层）；也可显式写如 `"payload/editor"` |
| `preserve` | 相对目标目录的路径列表，已存在的文件不会被覆盖（如 `mods.ini`、`plugins/modmee.ini`） |
| `exclude` | glob 列表，匹配的文件不装（如 `"*.bak"`） |
| `dest` | `type: file` 专用，相对目标目录的输出路径 |
| `installer` | `type: installer` 专用，包内 `.cmd`/`.bat`/`.exe` 的文件名（自动在解压目录里找） |
| `installer_args` | 传给安装器的参数列表，目标目录会自动追加在最后 |
| `requires` | 先决条件 id 列表（比如亲密框架依赖 VISE，排后面即可） |
| `ini` | 安装后写入的 ini 键值，格式 `{"相对路径.ini": {"key": "value"}}`，例如把 `language` 设成 `zh-CN` |

## 私有的 / 不想公开分发的 mod 怎么办

不要直接上传到公开 GitHub Release（有些 mod 没有授权再分发）。`manifest` 里用 `path` 指向本地 zip：

```powershell
python tools/pack_local.py --source "D:\某mod文件夹" --out "packages\我的mod.zip"
```

`pack_local.py` 会把文件夹打包并打印 `sha256` 和一段可粘进 `manifest.json` 的配置。`packages/*.zip` 已在 `.gitignore` 里，不会被提交。

如果小团队内部共享，可以把仓库或 Release 设成 **Private**，再把本地 zip 上传到私有 Release 填 `url`。

## 后续可以加什么（按简单到复杂）

1. **现在**：脚本 + 清单，手动更新 `manifest.json` 发布
2. **GitHub Actions 自动打包**：仓库里放打包脚本，push 后自动生成 Release 包并更新清单
3. **一键双击**：写一个 `.bat` 或 `.cmd` 包装，甚至 PyInstaller 打成 exe，再套简单 GUI
4. **官方源自动追版本**：`manifest` 里支持填 GitHub `owner/repo` + 匹配规则（如 `nvngx_dlss` 或 `Universal.zip`），运行时查 GitHub API 取最新 tag，清单都不用天天改


## 作者一键发布新版（方案 A：存包 + 自动改写清单）

用 `tools/publish.py`（Python 标准库即可运行），改一次包只要跑一条命令，不用手算哈希、不用手改清单。

先复制 `publish.example.json` 为 `publish-config.json`（**含密钥，已加入 `.gitignore` 不会提交**），两种模式：

### 模式 1：GitHub Releases（零成本，现在就能用）
- 把 `backend` 设为 `"github"`，`repo` 填你的仓库，不需要手填 `token`（自动读 git 凭据管理器）。
- 每个要发的包在 `items` 里写 `id`、`version`、`source`（本地 zip 或文件夹）、`dest_dir`（zip 内要套的目录，比如放一个 `.tsv` 语言包时填 `"plugins"`，这样解出来正好在 `plugins/xxx.tsv`）。
- 包文件夹如果直接对应 VODKA 目录内容（含 `plugins/`、`mods/`），`dest_dir` 留空 `""`。
- 执行：
  ```powershell
  python tools/publish.py --config publish-config.json --manifest manifest.json
  git add manifest.json; git commit -m "update pack"; git push
  ```
- 工具会把包上传到仓库固定 tag（如 `mod-xxx`）的 Release 下，自动算 SHA-256、自动把 `manifest.json` 里对应条目的 `version`、`url`、`sha256` 改写并移除本地 `path`。`modmee-zh-cn` 语言包现在就是走这个通道发布的。

### 模式 2：阿里云 OSS / Cloudflare R2 / COS（国内客户下载最快、不依赖 GitHub）
- 把 `backend` 设为 `"s3"`（阿里云 OSS 把 `s3.kind` 改成 `"oss"`），填入 `endpoint`、`bucket`、`access_key`、`secret_key` 和对外直链根地址 `public_base`（如 R2 的 `https://pub-xxx.r2.dev` 或开了公开读的 OSS/CDN 域名）。
- 执行（一次性把包和 `manifest.json` 都上传到对象存储）：
  ```powershell
  python tools/publish.py --config publish-config.json --manifest manifest.json --publish-manifest s3
  ```
- 工具按 `<prefix>/<id>/<版本>/` 的路径传包（旧版本保留在桶里不覆盖，天然就是历史版本库），并把不带缓存的 `manifest.json` 传到 `public_base/prefix/manifest.json`。
- **给客户用**：把那个 `manifest.json` 的直链发给客户。客户在 GUI 顶部「**清单地址**」栏填上这个链接（留空则是官方默认 GitHub 清单），之后客户每次打开程序就拉对象存储上的最新清单和包，全程不需要 GitHub、不需要登录网盘。

## 字段补充（v0.3.0）

- `repo` / `release_api` + `asset` 或 `asset_regex`：让条目自动跟随官方最新 Release。填 `repo: "owner/repo"` 走 GitHub API `releases/latest`；非 GitHub 站点（如 Forgejo）填 `release_api` 完整 JSON 地址。界面「上线版本」列会自动查并缓存 15 分钟。
- `only` / `subpath` / `dest_dir` / `moves`：精细控制 zip 内哪些文件落到哪个目录（比如只取包内 `bin/` 下的 `plugins/`、或者把 `mods/` 下的 `.asi` 移到 `plugins/`）。
