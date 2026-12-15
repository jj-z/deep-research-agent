"""跑一次 M2 五节点图（planner/searcher 已接真实实现）。

跑法（项目根目录）：

    uv run python scripts/run_research_graph.py

会消耗：1 次 LLM 拆解 + N 次搜索（N = 子问题数）。
观察：
1. Planner 拆出的子问题是否可当搜索词用；
2. 每个子问题是否都拿到了证据（evidence 条数 ≈ 子问题数 × 2）；
3. Critic 是否通过；若有子问题搜不到，是否触发了查询改写与第二轮。
"""

import asyncio

from dra.graph.research import build_research_graph, initial_state

QUESTION = "LangGraph 的 Checkpoint 机制如何实现断点续跑？"


async def main() -> None:
    app = build_research_graph()
    state = initial_state(QUESTION, max_iterations=2)

    print("研究问题:", QUESTION)
    final: dict = {}
    # 图里现在有 async 节点，必须用 astream / ainvoke 而不是 stream / invoke
    async for snapshot in app.astream(state, stream_mode="values"):
        final = snapshot
        print(
            f"  iterations={snapshot.get('iterations')} "
            f"子问题={len(snapshot.get('sub_questions', []))} "
            f"pending={len(snapshot.get('pending', []))} "
            f"evidence={len(snapshot.get('evidence', []))} "
            f"verdict={snapshot.get('verdict')}"
        )

    print("\n子问题:")
    for question in final.get("sub_questions", []):
        print("  -", question)

    print("\n实际发出的查询:")
    for query in final.get("queries", []):
        print("  -", query)

    print("\n证据来源:")
    for item in final.get("evidence", []):
        print("  -", item["source"])

    print("\n最终 verdict:", final.get("verdict"))
    print("修订意见:", final.get("revision_notes") or "无")


if __name__ == "__main__":
    asyncio.run(main())
