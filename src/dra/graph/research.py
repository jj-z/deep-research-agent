"""M2 第一步：五节点状态图骨架（暂不接 LLM）。

图长这样，其中 Critic → Searcher 是全图唯一的循环：

    START → planner → searcher → reader → writer → critic ─┬─(pass)──→ END
                            ▲                              │
                            └────────(revise)──────────────┘

本步刻意用**确定性的假逻辑**代替 LLM 调用（同 M0 第 4 步的思路）：
先把"状态怎么流动、循环怎么停、每步写了哪个字段"验证清楚。
M2 第二、三步再把 planner/searcher/reader/writer/critic 逐个换成真实实现，
届时如果出问题，能立刻判断是"编排错了"还是"模型/提示词的问题"。

五个节点的职责与 SPEC 第 5 节一一对应：
- planner  ：把问题拆成可检索的子问题
- searcher ：检索（不足则改写查询重试，这是循环的入口）
- reader   ：精读证据、提炼要点（不是把原文整段塞给 Writer）
- writer   ：只根据要点与证据成稿
- critic   ：逐条核对证据是否支撑结论，不足则打回 Searcher
"""

from langgraph.graph import END, START, StateGraph

from dra.graph.state import Evidence, ResearchState

# 证据平均分达到多少算"够用"。0.6 是刻意选的中位数：
# 太高会反复重试浪费额度，太低则大量弱证据进 Writer。
SCORE_THRESHOLD = 0.6

# 默认循环上限。SPEC 5.2 明确提出必须限制重试次数，否则条件永远不满足时会一直烧 token。
DEFAULT_MAX_ITERATIONS = 3

# 假实现里每个子问题伪造几条证据，用来观察 reducer 的累积行为
FAKE_EVIDENCE_PER_QUESTION = 2


def planner_node(state: ResearchState) -> dict[str, list[str]]:
    """把研究问题拆成子问题。

    真实实现（M2 第二步）是让模型输出结构化 JSON；这里用模板拼接，
    目的是让后续节点有确定的输入，便于观察流转。
    """
    sub_questions = [
        f"{state['question']} — 核心概念是什么",
        f"{state['question']} — 具体如何实现",
        f"{state['question']} — 有什么限制与注意事项",
    ]
    # pending 与 sub_questions 分开：sub_questions 是"要回答什么"（不变），
    # pending 是"这一轮还要检索什么"（会被 Searcher 清空、被 Critic 重新填满）
    return {"sub_questions": sub_questions, "pending": sub_questions}


def searcher_node(state: ResearchState) -> dict[str, object]:
    """检索节点：为 pending 里的每个子问题生成证据。

    假实现的关键设计：**每轮回合证据质量更高**（score 随 iterations 上升），
    这样才能演示"第一轮不够 → Critic 打回 → 第二轮变好 → 通过"的真实场景。
    """
    iteration = state["iterations"] + 1
    base_score = min(0.9, 0.35 + 0.25 * iteration)

    new_evidence: list[Evidence] = []
    new_queries: list[str] = []
    for question in state["pending"]:
        # 真实实现会把改写后的查询记进 queries（F3 要求可见），这里用后缀模拟改写
        new_queries.append(f"{question}（第 {iteration} 轮查询）")
        for index in range(FAKE_EVIDENCE_PER_QUESTION):
            new_evidence.append(
                Evidence(
                    question=question,
                    source=f"https://example.com/fake/{iteration}/{index}",
                    content=f"关于「{question}」的模拟证据片段 {index}（第 {iteration} 轮）",
                    # 同一轮的证据分数略有差异，避免"所有分数相同"这种不真实的情况
                    score=max(0.0, base_score - 0.05 * index),
                )
            )

    # evidence / queries 在 state 里声明了 reducer=operator.add，所以这里只返回"新增部分"，
    # 框架会自动追加到已有列表后面，不需要自己读旧值再拼接
    return {"evidence": new_evidence, "queries": new_queries, "iterations": iteration}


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

    两个判定条件（顺序即优先级）：
    1. 还有 pending 没检索完 → 必须打回；
    2. 证据平均分低于阈值 → 打回，并写明缺什么（revision_notes 会喂回 Searcher）。
    """
    scores = [item["score"] for item in state["evidence"]]
    average = sum(scores) / len(scores) if scores else 0.0

    if not state["notes"]:
        return {
            "verdict": "revise",
            "revision_notes": ["没有任何要点达到阈值，需要补充更相关的证据"],
            # 打回时重置 pending，Searcher 才知道要为哪些问题再检索一轮
            "pending": state["sub_questions"],
        }

    if average < SCORE_THRESHOLD:
        return {
            "verdict": "revise",
            "revision_notes": [f"证据平均相关度 {average:.2f} 低于阈值 {SCORE_THRESHOLD}，需改写查询重试"],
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
