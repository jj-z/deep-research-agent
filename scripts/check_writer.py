"""验证成稿环节（M1 第 5 步）。

跑法（项目根目录）：

    uv run python scripts/check_writer.py

链路：抓取 → 切分 → 取前 N 段作为证据 → 成稿 → 打印结构与引用。
观察四点：
1. 返回值是 DraftReport 实例（不是字符串），说明结构化输出生效；
2. citations 里每条都能对上输入证据的 source；
3. 证据不足时 evidence_gaps 是否有内容；
4. markdown 正文里是否标注了引用编号。
"""

from dra.agents.writer import MAX_EVIDENCE_CHUNKS, write_report
from dra.retrievers.splitter import split_documents
from dra.tools.fetch_page import fetch_page

import asyncio

QUESTION = "LangGraph 的 Checkpoint 机制解决了什么问题？"
# 故意用一个与问题无关的页面（Python asyncio 文档）当证据。
# 这是一个低成本、确定性的"证据不足"测试：正确的行为是
# 在 evidence_gaps 里说明缺口，而不是编一段 LangGraph 的答案。
# 对应 SPEC 第 8 节的三类陷阱之一「无可靠来源的问题 → 必须明说证据不足」。
URL = "https://docs.python.org/zh-cn/3/library/asyncio-task.html"


async def main() -> None:
    documents = await fetch_page(URL)
    chunks = split_documents(documents)
    print("证据片段总数:", len(chunks), "本次使用:", min(len(chunks), MAX_EVIDENCE_CHUNKS))

    report = write_report(QUESTION, chunks)

    print("\n类型:", type(report).__name__)
    print("标题:", report.title)
    print("摘要:", report.summary)
    print("引用条数:", len(report.citations))
    print("证据缺口:", report.evidence_gaps or "无")

    if report.citations:
        first = report.citations[0]
        print("\n--- 第 1 条引用 ---")
        print("论点:", first.claim)
        print("来源:", first.source)
        print("原文摘录:", first.evidence[:120].replace("\n", " "))

    print("\n--- 正文前 400 字 ---")
    print(report.markdown[:400])


if __name__ == "__main__":
    asyncio.run(main())
