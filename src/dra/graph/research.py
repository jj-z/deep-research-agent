"""M2 五节点状态图：planner → searcher → reader → writer → critic（+ 唯一循环）。

    START → planner → searcher → reader → writer → critic ─┬─(pass)──→ END
                            ▲                              │
                            └────────(revise)──────────────┘

当前进度（M2 第二步）：
- planner / searcher：**真实实现**（LLM 拆解 + 并发搜索）
- reader / writer / critic：仍是确定性假逻辑，M2 第三步换成 LLM

五个节点的职责与 SPEC 第 5 节一一对应：
- planner  ：把问题拆成可检索的子问题
- searcher ：检索（不足则改写查询重试，这是循环的入口）
- reader   ：精读证据、提炼要点（不是把原文整段塞给 Writer）
- writer   ：只根据要点与证据成稿
- critic   ：逐条核对证据是否支撑结论，不足则打回 Searcher
"""

import asyncio

from langgraph.graph import END, START, StateGraph

from dra.agents.planner import plan_research
from dra.agents.searcher import search_sub_questions
from dra.graph.state import ResearchState

# 证据平均分达到多少算"够用"。0.6 是刻意选的中位数：
# 太高会反复重试浪费额度，太低则大量弱证据进 Writer。
SCORE_THRESHOLD = 0.6

# 默认循环上限。SPEC 5.2 明确提出必须限制重试次数，否则条件永远不满足时会一直烧 token。
DEFAULT_MAX_ITERATIONS = 3


async def planner_node(state: ResearchState) -> dict[str, list[str]]:
    """把研究问题拆成子问题（真实实现：LLM + 结构化输出）。

    写成 async 并要求内部用 `to_thread`：LangChain 的 `invoke` 是同步阻塞调用，
    直接放在异步节点里会卡住事件循环，让并发抓取/搜索全部变成串行。
    """
    plan = await asyncio.to_thread(plan_research, state["question"])
    sub_questions = [item.question for item in plan.sub_questions]
    # pending 与 sub_questions 分开：前者会被 Searcher 清空、被 Critic 回填
    return {"sub_questions": sub_questions, "pending": sub_questions}


async def searcher_node(state: ResearchState) -> dict[str, object]:
    """检索节点（真实实现：并发搜索子问题，产出证据）。

    第一次进入时 pending 是 Planner 拆出的全部子问题；
    被 Critic 打回后再次进入时，pending 只剩上一轮没搜到证据的那些。
    """
    outcome = await search_sub_questions(state["pending"], attempt=state["iterations"] + 1)

    # evidence / queries 有 reducer=operator.add，这里只返回本轮新增部分
    return {
        "evidence": outcome.evidence,
        "queries": outcome.queries,
        "pending": outcome.still_pending,
        "iterations": state["iterations"] + 1,
    }


def reader_node(state: ResearchState) -> dict[str, list[str]]:
    """精读节点：把证据压缩成要点。

    为什么不让 Writer 直接读全部 evidence：证据会随轮次增长，全塞进上下文会爆，
    而且 Writer 容易被无关内容带偏。Reader 负责"减法"，Writer 只做"乘法"。
    """
    notes = [
        f"[{item['question']}] {item['content']}（相关度 {item['score']:.2f}）"
        for item in state["evidence"]
        if item["score"] >= SCORE_THRESHOLD
    ]
    return {"notes": notes}


def writer_node(state: ResearchState) -> dict[str, object]:
    """成稿节点：只根据 Reader 给的要点写草稿，并给每条要点绑定引用。

    真实实现用 `with_structured_output(DraftReport)`（M1 已经跑通），
    这里用字符串拼接模拟"报告 + 引用列表"的结构。
    """
    if not state["notes"]:
        # 没有要点就写不出报告：让模型在空证据下写作等于邀请它编造
        return {"draft": "证据不足，无法成稿", "citations": []}

    draft = f"# {state['question']}\n\n" + "\n".join(f"- {note}" for note in state["notes"])
    citations = [
        {
            "claim": note,
            "evidence_index": index,
            "source": item["source"],
        }
        for index, (note, item) in enumerate(zip(state["notes"], state["evidence"]))
    ]
    return {"draft": draft, "citations": citations}


def critic_node(state: ResearchState) -> dict[str, object]:
    """审校节点：判断现有证据是否足够支撑报告。

    判定顺序即优先级：
    1. 还有子问题没搜到证据 → 打回，让 Searcher 改写查询再试；
    2. 一条要点都没有（全部证据低于阈值）→ 打回；
    3. 否则通过。

    M2-3 会把这里换成 LLM 逐条核对"引用是否真的支持论点"，判定依据从
    "有没有搜到"升级为"搜到的东西是否说得通"。
    """
    if state["pending"]:
        return {
            "verdict": "revise",
            "revision_notes": [f"以下子问题未检索到可用证据：{'；'.join(state['pending'])}"],
        }

    scores = [item["score"] for item in state["evidence"]]
    average = sum(scores) / len(scores) if scores else 0.0

    if not state["notes"] or average < SCORE_THRESHOLD:
        return {
            "verdict": "revise",
            "revision_notes": [f"证据不足（平均相关度 {average:.2f} < {SCORE_THRESHOLD}），需补充检索"],
            # 全部子问题重新进 pending，让 Searcher 用改写后的查询再来一轮
            "pending": state["sub_questions"],
        }

    return {"verdict": "pass", "revision_notes": [], "pending": []}


def route_after_critic(state: ResearchState) -> str:
    """条件边：决定审校之后去哪。**先判上限，再判质量**。

    顺序反了会导致：一旦质量永远不达标，上限判断永远轮不到执行，图会无限循环。
    """
    if state["iterations"] >= state["max_iterations"]:
        return "end"  # 兜底出口：轮数用完，无论质量如何都收工
    if state["verdict"] == "pass":
        return "end"
    return "searcher"  # 打回检索节点，形成全图唯一的循环


def build_research_graph():
    """组装并编译五节点图。

    M2 第二步之后，这里会通过 `compile(checkpointer=PostgresSaver(...))` 挂上检查点，
    实现真正的断点续跑；本步先只验证拓扑与循环。
    """
    graph = StateGraph(ResearchState)

    graph.add_node("planner", planner_node)
    graph.add_node("searcher", searcher_node)
    graph.add_node("reader", reader_node)
    graph.add_node("writer", writer_node)
    graph.add_node("critic", critic_node)

    graph.add_edge(START, "planner")
    graph.add_edge("planner", "searcher")
    graph.add_edge("searcher", "reader")
    graph.add_edge("reader", "writer")
    graph.add_edge("writer", "critic")

    graph.add_conditional_edges(
        "critic",
        route_after_critic,
        {"end": END, "searcher": "searcher"},
    )

    return graph.compile()


def initial_state(question: str, max_iterations: int = DEFAULT_MAX_ITERATIONS) -> ResearchState:
    """构造初始状态。

    列表字段显式置空而不是省略：TypedDict 不校验运行时，但 reducer 需要"已有列表"才能追加，
    省字段会得到 None 而不是 []，追加时就报错。
    """
    return ResearchState(
        question=question,
        sub_questions=[],
        pending=[],
        evidence=[],
        queries=[],
        iterations=0,
        max_iterations=max_iterations,
        notes=[],
        draft="",
        citations=[],
        verdict="revise",
        revision_notes=[],
    )
