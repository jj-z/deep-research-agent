# 踩坑记录（Pitfalls）

按 AGENTS.md 第 5 条：新增依赖或调整 LangGraph 关键 API 后，把结论记在这里。

---

## 2026-12-15 · M0 环境与依赖基线

### 依赖版本基线

| 包 | 版本 | 说明 |
|---|---|---|
| Python | 3.12.16 | 由 `uv python install 3.12` 安装，路径 `%APPDATA%\uv\python\cpython-3.12.16-windows-x86_64-none` |
| uv | 0.13.15 | winget 安装（`astral-sh.uv`） |
| fastapi | 0.168.1 | Web 框架 |
| pydantic | 2.14.4 | v2，确认不是 v1 |
| langgraph | 1.3.3 | 状态图 |
| langgraph-checkpoint-postgres | 3.3.0 | PostgresSaver |
| psycopg | 3.3.10 | PostgreSQL 驱动（binary 版） |

LangGraph 版本变动快（SPEC 第 13 节风险），后续升级前先看 `docs/` 里的 API 记录，不要盲升。

### 坑 1：winget 装完 uv，当前终端找不到命令

winget 只改**用户 PATH 环境变量**，已经在运行的终端 / IDE 不会刷新。

- 现象：`uv : 无法将"uv"项识别为命令`
- 解决：重启 IDE 或新开 PowerShell；临时可用绝对路径
  `C:\Users\pmm\AppData\Local\Microsoft\WinGet\Packages\astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe\uv.exe`

### 坑 2：`uv python install` 报 "Missing expected target directory for Python minor version link"

uv 会为次版本号建一个目录（`cpython-3.12-windows-x86_64-none`）指向具体小版本，这一步等价于创建目录链接，在被限制的环境里会失败。

- 解决：在普通 PowerShell 里重跑 `uv python install 3.12`，不要在被沙箱/权限限制的终端里装。

### 坑 3：`Failed to hardlink files; falling back to full copy`

uv 想用硬链接把缓存里的包"复制"进 `.venv`（几乎不占空间、速度极快），当缓存目录和项目目录不在同一文件系统时只能退化成真实复制。

- 影响：安装变慢、占空间变多，功能无影响
- 可选处理：设环境变量 `UV_LINK_MODE=copy` 消除该警告

### 坑 4：`python` 命令指向微软商店别名

Windows 自带 `C:\Users\pmm\AppData\Local\Microsoft\WindowsApps\python.exe` 占位，敲 `python` 不会报错也不一定有输出，容易误判成"已安装"。

- 判断真实版本：`uv run python --version`
- 本项目统一用 `uv run` / `uv sync`，不依赖全局 `python`
