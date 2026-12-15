"""M1 单链路：问题 → 搜索 → 抓取 → 切分 → 成稿。

这条链路是 M2 多智能体状态图的"前身"：先用一条直线把流程跑通，
M2 再把其中的"抓取 + 切分 + 精读"拆成 Reader 节点、加上循环与断点续跑。
先有最简可运行版本，才有对比的基准（这也是 SPEC 里程碑 M1 → M2 的设计意图）。

链路里三处容错策略，每一处都对应真实会发生的失败：
1. 搜索返回 0 条 → 直接报错，不再往下走（没有证据就没有报告）；
2. 单个网页抓取失败 → 跳过并记录，不让一条坏链接毁掉整个任务；
3. 证据数超过上下文预算 → 按来源均摊截断，避免单一来源垄断全部证据。
"""

import asyncio
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from dra.agents.writer import DraftReport, write_report
from dra.retrievers.splitter import split_documents
from dra.tools.fetch_page import fetch_page
from dra.tools.web_search import web_search


class ResearchResult(BaseModel):
    """一次单链路研究的完整产出。字段比"最终报告"多，是为了让上层能诊断链路。"""

    question: str
    report: DraftReport
    # 实际参与成稿的来源（去重后），前端引用卡片据此渲染
    sources: list[str] = Field(default_factory=list)
    # 抓取失败的 URL：任务仍然成功，但要让人知道"结果是在缺几条来源的情况下得出的"
    failed_sources: list[str] = Field(default_factory=list)
    chunks_total: int = 0
    chunks_used: int = 0


def _pick_evidence_budget(chunks_by_source: dict[str, list], budget: int) -> list:
    """按来源轮流取片段，直到达到预算。

    为什么不用 `chunks[:budget]` 直接截断：那样只会取到第 1 个网页的内容，
    报告会变成"单来源总结"，与多来源交叉验证的设计目标相反。
    轮流取（round-robin）保证每个来源都有代表片段，M5 的覆盖度指标才有意义。
    """
    picked = []
    cursors = {source: 0 for source in chunks_by_source}
    while len(picked) < budget:
        progressed = False
        for source, chunks in chunks_by_source.items():
            index = cursors[source]
            if index < len(chunks):
                picked.append(chunks[index])
                cursors[source] = index + 1
                progressed = True
                if len(picked) >= budget:
                    break
        # 所有来源都取完了但还没到预算：说明证据本来就少，正常结束
        if not progressed:
            break
    return picked


async def run_research(question: str, top_k: int = 3, evidence_budget: int = 12) -> ResearchResult:
    """跑完整条单链路，返回结构化结果。

    入参：研究问题、取几条搜索结果、最多用多少片段做证据。
    出参：ResearchResult（含报告与链路统计）。
    副作用：发起 1 次搜索 + top_k 次抓取 + 1 次 LLM 调用。
    """
    search_response = await web_search(question, count=top_k)
    if not search_response.results:
        # 搜索为空是"链路无法继续"的硬失败，与"某条链接抓不到"要区别对待
        raise RuntimeError(f"搜索没有返回结果，无法继续：{question}")

    chunks_by_source: dict[str, list] = {}
    failed: list[str] = []

    # 并发抓取：3 个网页串行约 3×2 秒，并发只需最慢那一个的时间。
    # 用 gather 而不是 gather(..., return_exceptions=False)：后者一个失败会取消其它请求，
    # 这里是"能抓几条算几条"，失败信息单独收集。
    fetch_tasks = [fetch_page(result.url) for result in search_response.results]
    fetch_results = await asyncio.gather(*fetch_tasks, return_exceptions=True)

    for result, outcome in zip(search_response.results, fetch_results):
        if isinstance(outcome, BaseException):
            failed.append(result.url)
            continue
        chunks = split_documents(outcome)
        if chunks:
            chunks_by_source[result.url] = chunks

    if not chunks_by_source:
        raise RuntimeError(f"所有来源抓取失败，无法成稿：{failed}")

    evidence = _pick_evidence_budget(chunks_by_source, evidence_budget)

    # write_report 是同步函数（LangChain 的 invoke），放到线程池执行避免阻塞事件循环
    report = await asyncio.to_thread(write_report, question, evidence)

    return ResearchResult(
        question=question,
        report=report,
        sources=list(chunks_by_source),
        failed_sources=failed,
        chunks_total=sum(len(chunks) for chunks in chunks_by_source.values()),
        chunks_used=len(evidence),
    )


def save_report(result: ResearchResult, output_dir: Path = Path("data/reports")) -> Path:
    """把报告写成 markdown 文件，返回文件路径。

    文件名用时间戳而不是任务标题：标题里可能有标点、换行甚至路径分隔符，
    直接当文件名会出问题；时间戳还有天然排序的好处。
    副作用：写文件（目录不存在会自动创建）。
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    # 精确到秒，避免同一秒内两次运行互相覆盖（学习场景下够用）
    filename = datetime.now().strftime("report-%Y%m%d-%H%M%S.md")
    path = output_dir / filename

    lines = [
        f"# {result.report.title}",
        "",
        f"> 研究问题：{result.question}",
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"> 来源数：{len(result.sources)}　证据片段：{result.chunks_used}/{result.chunks_total}",
        "",
        "## 摘要",
        "",
        result.report.summary,
        "",
        result.report.markdown,
        "",
        "## 引用",
        "",
    ]
    for index, citation in enumerate(result.report.citations, start=1):
        lines.append(f"{index}. **{citation.claim}**")
        lines.append(f"   - 来源：{citation.source}")
        lines.append(f"   - 原文：{citation.evidence.strip()[:200]}")

    if result.report.evidence_gaps:
        lines += ["", "## 证据缺口", ""]
        lines += [f"- {gap}" for gap in result.report.evidence_gaps]

    if result.failed_sources:
        lines += ["", "## 抓取失败", ""]
        lines += [f"- {url}" for url in result.failed_sources]

    path.write_text("\n".join(lines), encoding="utf-8")
    return path
