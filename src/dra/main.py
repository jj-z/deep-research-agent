"""FastAPI 应用入口（M0 最小骨架）。

启动方式（必须在项目根目录，`.env` 是相对"启动目录"读取的）：

    uv run uvicorn dra.main:app --reload

`--reload` 只用于开发：改代码自动重启。生产环境必须关掉，否则每次重启都会打断正在跑的研究任务。

M0 只做两个接口：/health（探活）与 /tasks（占位）。真正的任务创建/流式推送在 M1、M2 补。
"""

from typing import Literal

import psycopg
from fastapi import FastAPI, Response, status
from pydantic import BaseModel

from dra.config import settings

app = FastAPI(title="Deep Research Agent", version="0.1.0")


class HealthResponse(BaseModel):
    """健康检查的响应结构。

    用 Pydantic 模型而不是裸 dict：字段名、取值、是否必填都在启动时被校验，
    同时 FastAPI 会据此生成 /docs 里的接口文档。
    """

    # Literal 把取值限定成固定几种，写错值启动即失败，而不是让调用方收到意外字符串
    status: Literal["ok", "degraded"]
    database: Literal["ok", "unreachable"]


class TaskSummary(BaseModel):
    """单个任务的最小信息。M0 没有数据源，先定义结构给 M1 用。"""

    id: str
    question: str
    status: Literal["pending", "running", "done", "failed"]


class TaskListResponse(BaseModel):
    """任务列表响应。包一层对象而不是直接返回数组：
    以后要加 total / next_cursor 这类分页字段时，不会破坏已有调用方。
    """

    items: list[TaskSummary]
    total: int


@app.get("/health", response_model=HealthResponse)
def health(response: Response) -> HealthResponse:
    """检查"服务活着"且"依赖能用"。

    为什么不直接返回 {"ok": true}：部署平台与负载均衡会用这个接口决定要不要给本实例转发流量。
    如果只报进程还活着，数据库挂了也照样返回成功，流量会继续打进来、然后在业务接口上集体失败。
    所以这里真的去连一次数据库。

    为什么这个端点是同步 `def` 而不是 `async def`：psycopg 的异步连接在 Windows 上要求
    SelectorEventLoop，而 uvicorn 默认用 ProactorEventLoop，会直接报 InterfaceError。
    FastAPI 会把同步端点放进线程池执行，同样不会阻塞事件循环，所以这里用同步版更省事。
    （详见 docs/pitfalls.md 坑 11）

    数据库不可用时返回 503（Service Unavailable），让探针能明确区分"健康"与"降级"。
    """
    database = "ok"
    try:
        # 注意：这里用同步 psycopg，连接在 with 结束时自动关闭
        with psycopg.connect(str(settings.database_url)) as conn:
            conn.execute("select 1")
    except psycopg.Error:
        # 只捕 psycopg 的异常：配置/网络问题都会归到这里；
        # 其它异常（比如代码 bug）应当照常抛出去，否则会被伪装成"降级"而掩盖真问题
        database = "unreachable"

    if database != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status="ok" if database == "ok" else "degraded",
        database=database,
    )


@app.get("/tasks", response_model=TaskListResponse)
async def list_tasks() -> TaskListResponse:
    """任务列表。M0 返回空列表，M1 接入 research_task 表后填充。"""
    return TaskListResponse(items=[], total=0)
