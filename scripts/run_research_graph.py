"""跑一次 M2 五节点骨架图（不调用 LLM）。

跑法（项目根目录）：

    uv run python scripts/run_research_graph.py

观察四点：
1. 节点执行顺序是否为 planner → searcher → reader → writer → critic；
2. 第一轮 Critic 打回后是否真的回到 searcher（循环发生了几次）；
3. evidence 是否在累积（reducer=operator.add 生效，第二轮应比第一轮多）；
4. max_iterations=1 时是否被上限强制结束，而不是永远循环。
"""

from dra.graph.research import build_research_graph, initial_state

QUESTION = "LangGraph 的 Checkpoint 机制如何实现断点续跑？"


def run(max_iterations: int) -> None:
    app = build_research_graph()
    state = initial_state(QUESTION, max_iterations=max_iterations)

    print(f"\n=== max_iterations = {max_iterations} ===")
    final: dict = {}
    # stream_mode="values" 每一步给出**完整状态**（而不是增量），
    # 好处是最后一块就是最终状态，不用再 invoke 一次
    for snapshot in app.stream(state, stream_mode="values"):
        final = snapshot
        evidence_count = len(snapshot.get("evidence", []))
        print(
            f"  iterations={snapshot.get('iterations')} "
            f"evidence={evidence_count} "
            f"queries={len(snapshot.get('queries', []))} "
            f"verdict={snapshot.get('verdict')}"
        )

    print("  最终证据数:", len(final.get("evidence", [])))
    print("  最终引用数:", len(final.get("citations", [])))
    print("  草稿长度:", len(final.get("draft", "")))
    if final.get("revision_notes"):
        print("  最后一轮的修订意见:", final["revision_notes"])


if __name__ == "__main__":
    run(max_iterations=3)  # 正常情况：第二轮就该通过
    run(max_iterations=1)  # 上限兜底：只跑一轮，质量不够也必须结束
