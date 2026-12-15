"""M2 的图状态：五个节点共享的同一份数据。

这是 M2 最关键的设计文件之一。三个要点：

1. **状态字段就是节点之间唯一的通信方式**。节点不互相调用，只读写状态，
   所以"谁能看到什么"完全由字段决定。
2. **reducer 决定"多个节点写同一字段时怎么合并"**。默认行为是覆盖（后写赢），
   用 `Annotated[list[...], operator.add]` 则变成"追加"。
   evidence / queries 用追加，是因为 Searcher 会多轮往里加东西，覆盖会丢掉前几轮的证据。
3. **状态必须能被序列化**。它要存进 PostgreSQL 的 checkpoint，所以这里用 TypedDict（本质是 dict），
   不直接塞 Pydantic 模型或自定义类——msgpack 编码不了任意对象，会在落库时报错。
"""

import operator
from typing import Annotated, Literal, TypedDict


class Evidence(TypedDict):
    """一条证据：Searcher 检索到的原始片段。"""

    # 这条证据是为哪个子问题检索到的。M5 的"覆盖度"指标按它统计
    question: str
    source: str
    content: str
    # 相关性评分 0–1。Critic 用它判断"证据够不够"，不需要再读一遍全文
    score: float


class Citation(TypedDict):
    """一条引用：报告里的论点指向哪条证据。

    这里存 evidence_list 的下标而不是再复制一遍原文，
    避免同一条证据被引用三次就存三份内容（体积与一致性都会出问题）。
    """

    claim: str
    evidence_index: int
    source: str


class ResearchState(TypedDict):
    """五节点共享状态。字段按"谁写、谁读"分组，便于排查。"""

    # ---- Planner 写，所有人读 ----
    question: str
    sub_questions: list[str]

    # ---- Searcher 读写：还剩哪些子问题没拿到足够证据 ----
    pending: list[str]
    # reducer=operator.add：多轮检索的 evidence 会**累积**而不是互相覆盖
    evidence: Annotated[list[Evidence], operator.add]
    # 留痕：每次改写的查询都记下来，F3 要求"能看到改写后的查询"
    queries: Annotated[list[str], operator.add]

    # ---- 全局控制 ----
    # 当前是第几轮检索。Critic 用它对照 max_iterations，防止死循环
    iterations: int
    max_iterations: int

    # ---- Reader 写，Writer 读 ----
    notes: list[str]

    # ---- Writer 写，Critic 读 ----
    draft: str
    citations: list[Citation]

    # ---- Critic 写，路由函数读 ----
    verdict: Literal["pass", "revise"]
    revision_notes: list[str]
