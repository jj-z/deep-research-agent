"""M0 的最小可运行图：两个节点 + 一条条件边。

图长这样（箭头表示状态流转）：

    START → draft → review ─┬─(verdict=pass)────────→ END
                            └─(verdict=revise)─→ draft   ← 这就是"循环"

为什么这一步先不接模型：先把"图怎么流转"和"模型怎么回答"分开理解。
图跑通之后再往里塞 LLM 调用，出问题时能立刻区分是"编排错了"还是"提示词/模型的问题"。

三个 LangGraph 概念（M2 会反复用到）：
1. **节点（node）**：一个普通 Python 函数，入参是完整状态，出参是"要更新的字段"（部分更新）。
   框架用返回值合并状态，不需要你手动改 state。
2. **条件边（conditional edge）**：不固定跳到下一个节点，而是调用路由函数，
   由返回值决定去哪。图上出现"循环"或"回溯"，只能靠它。
3. **END**：内置常量，表示图结束；路由函数返回 END 就是在说"收工"。
"""

from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph


class MinimalState(TypedDict):
    """M0 演示用的最小状态。

    它和 M2 的 `ResearchState`（`graph/state.py`）没有继承关系：
    M0 的目的是单独验证"条件边能形成循环"，字段越少越容易看清机制。
    """

    question: str
    draft: str
    rounds: int
    verdict: Literal["revise", "pass"]

# 草稿字数达到这个长度才算"内容充分"。取值要能被演示出来：正常问题跑 2 轮达标，
# 极短问题永远达不到，从而触发下面的循环上限。真实项目里这里换成"证据条数是否够"。
PASS_MIN_LENGTH = 45
# 循环上限。任何带环的图都必须有出口条件，否则条件永远不满足时会无限跑、烧光 token。
MAX_ROUNDS = 3


def draft_node(state: MinimalState) -> dict[str, str | int]:
    """起草/改写节点：把问题写成草稿，每轮多补一点内容，模拟"补充证据后重写"。

    真实项目里这里是调 LLM 根据检索到的证据成稿；M0 用字符串拼接代替，
    好处是不需要 API key 也能验证图的流转是否正确。
    """
    next_round = state["rounds"] + 1
    draft = f"第{next_round}版草稿：针对「{state['question']}」的初步结论" + "，补充细节" * next_round
    # 只返回"要改的字段"，没提到的字段（question、verdict）由框架保留原值
    return {"draft": draft, "rounds": next_round}


def review_node(state: MinimalState) -> dict[str, str]:
    """审校节点：判断草稿是否达标。

    这里故意用客观规则（字数够不够）而不是模型打分：M0 的目标是验证编排，
    评审标准越确定，图的行为越可预测。M2 的 Critic 才换成 LLM + 严格 JSON 输出。
    """
    verdict: Literal["revise", "pass"] = (
        "pass" if len(state["draft"]) >= PASS_MIN_LENGTH else "revise"
    )
    return {"verdict": verdict}


def route_after_review(state: MinimalState) -> str:
    """条件边的路由函数：决定审校之后去哪。

    判断顺序很重要——**先判上限，再判质量**。反过来的话，一旦质量永远不达标，
    上限判断就永远轮不到执行，图会无限循环。
    """
    if state["rounds"] >= MAX_ROUNDS:
        return "end"  # 兜底出口：轮数用完，不管质量如何都收工
    if state["verdict"] == "pass":
        return "end"
    return "draft"  # 带着新草稿回到起草节点，形成循环


def build_minimal_graph(checkpointer=None):
    """组装并编译最小图，返回可调用对象。

    `checkpointer` 传 None 时图不落库（M0 第 4 步的用法）；传入 PostgresSaver 后，
    每走完一个 super-step 就会把完整状态写进 PostgreSQL（第 5 步的用法）。
    参数不写类型注解是刻意的：M0 先不引入 Checkpointer 的抽象基类，
    等 M2 真正需要"内存/Postgres 两种实现切换"时再补。

    返回的是 `CompiledStateGraph`，提供 invoke（一次性跑完）、stream（逐节点输出）、
    get_state / get_state_history（读回已落库的状态）等方法。
    """
    graph = StateGraph(MinimalState)

    graph.add_node("draft", draft_node)
    graph.add_node("review", review_node)

    graph.add_edge(START, "draft")  # START 是虚拟起点，指向第一个真实节点
    graph.add_edge("draft", "review")

    # 条件边的第三个参数是"路由函数返回值 → 目标节点"的映射表。
    # 显式写映射而不是靠字符串自动匹配：拼错时启动就报错，不必等到跑到这一步。
    graph.add_conditional_edges(
        "review",
        route_after_review,
        {"end": END, "draft": "draft"},
    )

    return graph.compile(checkpointer=checkpointer)


def run(question: str) -> None:
    """跑一次图并把每个节点的流转打印出来，用来肉眼确认"循环真的发生了"。"""
    initial: MinimalState = {
        "question": question,
        "draft": "",
        "rounds": 0,
        "verdict": "revise",
    }
    for step in build_minimal_graph().stream(initial):
        # stream 的每个元素是 {节点名: 该节点返回的状态更新}，顺序即真实执行顺序
        for node_name, update in step.items():
            print(f"  {node_name:<7} -> {update}")


if __name__ == "__main__":
    print("=== 场景 A：正常问题，第 2 轮达标 ===")
    run("LangGraph 如何表达循环与回溯？")

    print("\n=== 场景 B：极短问题，永远不达标，被 MAX_ROUNDS 截断 ===")
    run("循环")

