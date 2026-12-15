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

### 坑 5：`.env` 里留空得到的是空字符串，不是 None

`SEARCH_API_KEY=` 这种写法，pydantic-settings 默认会把空字符串当成"已提供"，于是字段值是 `SecretStr('')` 而不是 `None`，后续 `if settings.search_api_key:` 这类判断就会误判。

- 解决：`SettingsConfigDict(env_ignore_empty=True)`，把空值视为未配置（已在 `src/dra/config.py` 启用）

### 坑 6：`PostgresDsn` 拿不到 `.host` / `.port`，且 repr 会带出密码

pydantic 2.14 里 `PostgresDsn` 是 `_BaseMultiHostUrl` 的子类：

- `.host` 这个属性在当前版本会抛 `AttributeError: 'MultiHostUrl' object has no attribute 'host'`
- `.port` 根本不存在
- 正确取法：`settings.database_url.hosts()`，返回 `[{'username': ..., 'password': ..., 'host': ..., 'port': ...}]`；只为连接数据库时直接用 `str(settings.database_url)`
- 另外一个隐患：`print(settings)` 时 `llm_api_key` 会被 `SecretStr` 脱敏成 `**********`，但 `database_url` 是 `PostgresDsn`，**repr 会明文带出密码**。所以日志里不要整体打印 `settings`

### 坑 7：智谱的兼容端点是 `/api/paas/v4`，不是 `/v1`

智谱 GLM 支持 OpenAI 兼容协议，但路径不同：

| 服务商 | base_url |
|---|---|
| OpenAI | `https://api.openai.com/v1` |
| 智谱 GLM | `https://open.bigmodel.cn/api/paas/v4` |
| DeepSeek | `https://api.deepseek.com` |

- 换服务商只改 `.env` 的 `LLM_BASE_URL` / `LLM_MODEL`，代码不用动——这正是"走兼容协议"的价值
- 模型名会随平台迭代（当前用 `glm-4.6`），以控制台"模型广场"为准，别写死在代码里

### 坑 8：宿主机已装 PostgreSQL 18 占用 5432，容器"起来了"但连到了本机库

现象：`docker compose up -d` 显示容器 healthy，但 Python 连库报
`psycopg.OperationalError: connection failed: ... 用户 "dra" Password 认证失败`。

原因：本机装有 PostgreSQL 18 的 Windows 服务（`postgresql-x64-18`，状态 Running），
它占着 `0.0.0.0:5432`；容器虽然也做了 5432 映射，但 `localhost:5432` 的流量被本机那套库接走了。
容器语法没错、密码也没错，是**端口归属**的问题，报错信息会把人往"密码写错"上带。

排查命令：

```powershell
Get-NetTCPConnection -LocalPort 5432 -State Listen | Select-Object LocalAddress, OwningProcess
# 拿到 OwningProcess 后看进程名，若为 postgres 而不是 com.docker.backend / wslrelay，就是冲突
Get-Service *postgres*
```

判据：端口映射正常时，宿主机那一侧的监听进程应是 `wslrelay`（Docker 的转发进程）。

解决（本项目的做法）：宿主机端口改用 `55432`，容器内仍是 5432。

- `docker-compose.yml`：`ports: ["55432:5432"]`
- `.env` / `.env.example`：`DATABASE_URL=postgresql://dra:...@localhost:55432/dra`

附带提醒：`docker/postgres/init.sql` 只在**数据卷为空**时执行，改了它必须 `docker compose down -v` 才生效，
而 `down -v` 会删除数据卷里的数据。

### 坑 9：复用同一个 `thread_id` 会让 checkpoint 历史越滚越长

现象：第一次跑 M0 第 5 步的演示脚本，历史快照显示 6 条；第二次跑变成 12 条，
里面混着上一次运行留下的记录，看着像"状态没清干净"。

原因：`thread_id` 是时间线的身份，不是运行次数。同一个 id 反复 invoke，
框架会一直往同一条时间线上追加 checkpoint（这是断点续跑的前提，不是 bug）。

- 演示脚本每次用 `uuid4().hex[:6]` 生成新 id（见 `src/dra/graph/checkpoint_demo.py`）
- 真实任务里 `thread_id` 就是任务 ID，一个任务一个 id，天然不会混
- 想清理只能删数据卷（`docker compose down -v`），**不要手工 delete `checkpoints` 表里的行**

### 坑 10：`PostgresSaver` 是同步上下文管理器，但 FastAPI 是 async

`with PostgresSaver.from_conn_string(...) as saver:` 是同步写法，M0 的脚本够用；
但 FastAPI 的路由是 `async def`，在里面直接用它会把事件循环卡住。

- 异步场景用 `AsyncPostgresSaver`（`from_conn_string` 配 `async with`）
- M0 先不同时引入两套写法，等 M2 接 SSE 时再统一换成异步版本

### 坑 11：Windows 上 psycopg 异步连接与默认事件循环不兼容

现象：`/health` 里用 `await psycopg.AsyncConnection.connect(...)` 始终返回 503，
但同步连接一切正常。直接跑诊断脚本能看到真正的原因：

```
InterfaceError: Psycopg cannot use the 'ProactorEventLoop' to run in async mode.
```

原因：Windows 上 asyncio 默认是 `ProactorEventLoop`，psycopg 的异步实现只支持 `SelectorEventLoop`。

两种解法：

1. **M0 采取的做法**：把端点写成同步 `def`，内部用同步 `psycopg.connect`。
   FastAPI 会把同步端点丢进线程池执行，同样不会阻塞事件循环，且跨平台，不需要额外配置。
2. **需要异步连接时**（M2 用 `AsyncPostgresSaver` 会碰到）：创建事件循环前设置
   `asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())`，
   注意必须在 uvicorn 建 loop **之前**设置，写在 `main.py` 里已经来不及。

### 坑 12：`glm-4.6` 的思维链 token 算在 output 里，成本远高于正文长度

第一次调用 `scripts/check_llm.py` 的实测结果：

```
回复: LangGraph 的 Checkpoint 用于在图执行的每个步骤后自动保存状态快照……（约 50 字）
token 用量: {"input_tokens": 25, "output_tokens": 917,
             "output_token_details": {"reasoning": 885}}
```

正文只有几十个字，但 `output_tokens` 是 917，其中 885 是**推理过程**（reasoning）。
这段推理按输出 token 计费，且 `temperature=0` 也关不掉它。

对项目的三个影响：

- 单任务成本估算不能用"报告字数"来算，要按 token 实测（M5 的评测指标里必须统计）
- 简单节点（比如"判断检索结果够不够"）用推理模型很浪费，M1 先用统一模型跑通，
  到 SPEC P2 的 F15「多模型路由」再拆成便宜模型 + 强模型
- 推理模型响应更慢，M1 的脚本感受不明显，M2 接 SSE 时才明显

### 坑 13：Tavily 被 Cloudflare 拦截，改用智谱 web_search

现象：打开 `auth.tavily.com` 直接看到 "Sorry, you have been blocked / You are unable to access tavily.com"。
这是 Cloudflare 的 IP 风控（常见触发：代理/VPN、机房 IP、短时间多次跳转），不是账号问题，
页面给出的处理办法只有"联系站长"。

- 换网络（关代理、换热点）不一定能过，因为封的是出口 IP
- 本项目改用智谱自带的 Web Search 接口：
  `POST {LLM_BASE_URL}/web_search`，鉴权与 chat 完全一致（同一把 key）
- `.env` 的 `SEARCH_API_KEY` 留空即复用 `LLM_API_KEY`，见 `src/dra/tools/web_search.py`
- 教学价值：**工具层要能换供应商**。`web_search()` 对外只暴露 `list[SearchResult]`，
  上层 Agent 不关心背后是 Tavily 还是智谱

### 坑 14：智谱静默忽略 `response_format`，`with_structured_output` 必须显式用 function calling

现象：`llm.with_structured_output(DraftReport)` 在智谱上直接失败，报

```
pydantic_core.ValidationError: 1 validation error for DraftReport
  Invalid JSON: expected value at line 1 column 1 [input_value='## 研究报告：LangGr...']
```

看着像"模型没按格式输出"，实际是兼容性差异：

- `langchain-openai` 默认用 OpenAI 的 `response_format={"type":"json_schema"}` 强制结构化输出
- **智谱不支持这个参数，而且不报错**，直接把 markdown 当普通回复返回
- 于是 LangChain 拿 markdown 去 `model_validate_json()`，在 Pydantic 层才炸，报错信息指向 JSON 而不是"供应商不支持"

解法（已在 `src/dra/agents/writer.py`）：

```python
llm.with_structured_output(DraftReport, method="function_calling")
```

`function_calling` 走 tools 协议，智谱支持，行为稳定。

经验：**兼容 OpenAI 协议 ≠ 支持全部参数**。换供应商后要逐个验证这些"增强参数"
（`response_format`、`tools`、`logprobs`、`parallel_tool_calls`），别假设默认值可用。








