"""跑一次 M1 单链路（问题 → 搜索 → 抓取 → 切分 → 成稿）。

跑法（项目根目录）：

    uv run python scripts/run_pipeline.py "你的研究问题"

不带参数时使用默认问题。报告会写到 data/reports/ 下。
"""

import asyncio
import sys

from dra.pipeline import run_research, save_report

DEFAULT_QUESTION = "LangGraph 的 Checkpoint 机制如何实现断点续跑？"


async def main() -> None:
    question = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_QUESTION
    print("研究问题:", question)

    result = await run_research(question)

    print("\n来源数:", len(result.sources))
    for source in result.sources:
        print("  -", source)
    if result.failed_sources:
        print("抓取失败:", result.failed_sources)

    print("\n证据片段: 使用", result.chunks_used, "/ 总计", result.chunks_total)
    print("报告标题:", result.report.title)
    print("引用条数:", len(result.report.citations))
    print("证据缺口:", result.report.evidence_gaps or "无")

    path = save_report(result)
    print("\n已保存:", path)


if __name__ == "__main__":
    asyncio.run(main())
