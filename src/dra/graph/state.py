"""图的共享状态（state）定义：所有节点都读写这一份数据。

**TypedDict 是什么**：它只在"类型检查"层面描述一个 dict 允许有哪些键、值是什么类型，
运行时它就是个普通 dict，不做任何校验（这点和 Pydantic 完全不同，Pydantic 才对应前端的 Zod）。
LangGraph 需要它，是因为要据此知道状态里有哪些字段、以及字段如何合并。

为什么 M0 就要用它：StateGraph 的状态必须有一个 schema，这是框架 API 的硬要求；
而字段级的合并策略（reducer）属于 M2 的内容，这里先只用"后写覆盖先写"的默认行为。
"""

from typing import Literal, TypedDict


class ResearchState(TypedDict):
    """最小图的状态。字段少，但每个都对应图里的一次流转。"""

    question: str
    # 当前草稿内容，draft 节点每轮覆盖它
    draft: str
    # 已经跑了几轮 draft，用来判断是否要停下来（对应 M2 的循环上限，防止死循环）
    rounds: int
    # review 节点的结论；用 Literal 限定只能是这两个字符串，
    # 写错值（比如 "ok"）时类型检查器能立刻发现，而不是运行时才发现路由不到
    verdict: Literal["revise", "pass"]
