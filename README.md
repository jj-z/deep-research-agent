# 深度研究 Agent（Deep Research Agent）

给定一个研究问题，自动完成「拆解 → 多轮检索 → 精读 → 成稿 → 审校」，输出带可溯源引用的研究报告；支持中断续跑与人机协同。

> 本项目的设计目标是**补齐五个技术短板**：LangChain、LangGraph 多智能体、MCP、Agent 评测、长期记忆。
> 因此有一条硬性原则：**任何技术若可有可无就不引入**，只保留「不用它很难写」的部分。

## 当前状态

设计阶段（M0）。需求与设计以 [SPEC.md](./SPEC.md) 为唯一来源。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.12 + FastAPI + Pydantic v2 |
| Agent 编排 | LangGraph（状态图 / 循环 / Checkpointer / interrupt） |
| 组件库 | LangChain（Loader / Splitter / Retriever / OutputParser） |
| 工具协议 | MCP（Python SDK，可挂载 Cursor） |
| 存储 | PostgreSQL 16 + pgvector |
| 前端 | Nuxt 4 / Vue 3 + SSE |
| 包管理 | uv |
| 部署 | Docker Compose + Caddy |

## 里程碑

| 阶段 | 内容 | 对应短板 |
|---|---|---|
| M0 | 环境、FastAPI 骨架、最小 LangGraph 跑通 | — |
| M1 | 单链路：搜索 → 抓取 → 成稿 | LangChain |
| **M2** | **五节点状态图 + 循环 + 断点续跑** | **LangGraph** |
| M3 | MCP Server + Cursor 验证 | MCP |
| M4 | 长期记忆 | 记忆 |
| M5 | 评测 harness + 指标报告 + 部署 | 评测 |

M2 完成即可开始投递简历。

## 目录

```
src/dra/graph/    LangGraph 状态图
src/dra/agents/   Planner / Searcher / Reader / Writer / Critic
src/dra/tools/    工具实现（供 MCP Server 复用）
src/dra/memory/   长期记忆
src/dra/eval/     指标计算
mcp_server/       MCP Server 入口
web/              前端
evals/            评测用例
```

## 数据说明

抓取的网页与文献仅用于个人学习研究，不对外分发、不用于商业用途。遵守目标站点 robots.txt 与访问频率限制。
