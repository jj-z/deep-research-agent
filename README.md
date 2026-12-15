# 深度研究 Agent（Deep Research Agent）

给定一个研究问题，自动完成「拆解 → 多轮检索 → 精读 → 成稿 → 审校」，输出带可溯源引用的研究报告；支持中断续跑与人机协同。

> 本项目的设计目标是**补齐五个技术短板**：LangChain、LangGraph 多智能体、MCP、Agent 评测、长期记忆。
> 因此有一条硬性原则：**任何技术若可有可无就不引入**，只保留「不用它很难写」的部分。

## 当前状态

**M1 已完成**：单链路（搜索 → 抓取 → 切分 → 成稿）可跑通，产出带引用的 markdown 报告。

已具备的能力：

- 配置体系统一由 `src/dra/config.py` 管理，启动即校验（缺失/非法立即报错）
- PostgreSQL 16 + pgvector 容器化，LangGraph Checkpoint 已验证落库与断点续跑
- FastAPI 提供 `/health`（真实探测数据库）与 `/tasks`（占位）
- 搜索 → 抓取 → 中文切分 → 结构化成稿，一次运行约 2 个来源、12 段证据、十余条引用

下一步是 **M2**：把这条直线改成五节点状态图，加入循环、断点续跑与人机协同。
需求与设计以 [SPEC.md](./SPEC.md) 为唯一来源。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.12 + FastAPI + Pydantic v2 |
| Agent 编排 | LangGraph（状态图 / 循环 / Checkpointer / interrupt） |
| 组件库 | LangChain（Loader / Splitter / Retriever / OutputParser） |
| 模型与搜索 | 智谱 GLM（OpenAI 兼容协议）+ 智谱 Web Search，同一把 key |
| 工具协议 | MCP（Python SDK，可挂载 Cursor） |
| 存储 | PostgreSQL 16 + pgvector |
| 前端 | Nuxt 4 / Vue 3 + SSE |
| 包管理 | uv |
| 部署 | Docker Compose + Caddy |

> 搜索供应商的选择原因见 [docs/pitfalls.md](./docs/pitfalls.md) 坑 13（海外搜索 API 网络不可达）。

## 里程碑

| 阶段 | 内容 | 对应短板 | 状态 |
|---|---|---|---|
| M0 | 环境、FastAPI 骨架、最小 LangGraph 跑通 | — | ✅ |
| M1 | 单链路：搜索 → 抓取 → 成稿 | LangChain | ✅ |
| **M2** | **五节点状态图 + 循环 + 断点续跑** | **LangGraph** | 进行中 |
| M3 | MCP Server + Cursor 验证 | MCP | 未开始 |
| M4 | 长期记忆 | 记忆 | 未开始 |
| M5 | 评测 harness + 指标报告 + 部署 | 评测 | 未开始 |

M2 完成即可开始投递简历。

## 快速开始

```powershell
uv sync                                  # 安装依赖（含 Python 3.12）
copy .env.example .env                    # 再把 LLM_API_KEY 换成自己的智谱 key
docker compose up -d                      # 起 PostgreSQL 16 + pgvector（宿主端口 55432）
uv run uvicorn dra.main:app --reload      # 启动 API，访问 /health 与 /docs
uv run python scripts/run_pipeline.py "你的研究问题"   # 跑一次单链路，报告写入 data/reports/
```

各步骤的验证脚本都在 `scripts/check_*.py`，可以单独跑通某一环再往下一步走。

## 目录

```
src/dra/main.py     FastAPI 入口
src/dra/config.py   全局配置（唯一读取环境变量处）
src/dra/pipeline.py M1 单链路：搜索 → 抓取 → 切分 → 成稿
src/dra/graph/      LangGraph 状态图
src/dra/agents/     Planner / Searcher / Reader / Writer / Critic
src/dra/tools/      工具实现（web_search / fetch_page，供 MCP Server 复用）
src/dra/retrievers/ 检索与文本切分
src/dra/memory/     长期记忆
src/dra/eval/       指标计算
src/dra/db/         数据库模型与迁移
mcp_server/         MCP Server 入口
web/                前端
evals/              评测用例
scripts/            验证脚本与一次性任务脚本
docs/               设计文档与踩坑记录
```

## 数据说明

抓取的网页与文献仅用于个人学习研究，不对外分发、不用于商业用途。遵守目标站点 robots.txt 与访问频率限制。
