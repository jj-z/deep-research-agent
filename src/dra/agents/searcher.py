"""Searcher：对子问题执行真实搜索，产出证据；搜不到的保留在 pending 里。

两个设计决定：

1. **并发搜索**。子问题之间互不依赖，串行 3 次搜索要 3 倍时间，并发只需最慢的一次。
   用 `asyncio.gather(..., return_exceptions=True)`：一个查询失败不该拖垮其它查询。
2. **查询改写策略放在这里**。同一个子问题第二次检索时，给它加限定词再搜；
   F3 要求"能看到改写后的查询"，所以 queries 会记下每一版实际发出的查询。

评分说明：这里给搜索结果摘要一个固定分 0.7（"来自搜索引擎的摘要，中等可信"）。
真实的相关性打分要读全文，属于 M2-3 里 Critic 的工作；本步先不做假评分，
避免用一个看似精确、实则拍脑袋的数字误导后续判断。
"""

import asyncio

from dra.graph.state import Evidence
from dra.tools.web_search import web_search

# 每个子问题取几条结果作为证据。2 条足够支撑一个论点，
# 取太多会让 evidence 迅速膨胀、把后面的上下文挤爆。
RESULTS_PER_QUESTION = 2

# 搜索引擎摘要证据的基准分。低于 Critic 的 0.6 阈值会永远打回，高于则直接通过，
# 所以取值必须与 Critic 的判定标准一起调整。
SNIPPET_SCORE = 0.7


class SearchOutcome:
    """一次搜索轮次的产出：新增证据 + 仍然没有结果的子问题。"""

    def __init__(self, evidence: list[Evidence], queries: list[str], still_pending: list[str]) -> None:
        self.evidence = evidence
        self.queries = queries
        # 仍然没搜到东西的子问题：交给 Critic 决定是再试一轮还是接受现实
        self.still_pending = still_pending


def rewrite_query(question: str, attempt: int) -> str:
    """改写查询。第一轮原样检索，之后加限定词扩大召回。

    为什么不是每次都改：原查询命中率最高，先试原版；
    只有没结果时才说明"这个问法在这个搜索引擎上检索不到"，才需要换说法。
    """
    if attempt <= 1:
        return question
    return f"{question} 详解"


async def search_sub_questions(pending: list[str], attempt: int) -> SearchOutcome:
    """并发检索 pending 中的全部子问题。

    入参：待检索子问题、当前是第几轮（决定是否改写查询）。
    出参：SearchOutcome（新增证据 / 实际发出的查询 / 仍然为空的子问题）。
    副作用：发起 len(pending) 次搜索请求。
    """
    queries = [rewrite_query(question, attempt) for question in pending]
    # return_exceptions=True：把异常当作结果返回，避免一个失败取消其它任务
    results = await asyncio.gather(
        *(web_search(query, count=RESULTS_PER_QUESTION) for query in queries),
        return_exceptions=True,
    )

    evidence: list[Evidence] = []
    still_pending: list[str] = []

    for question, outcome in zip(pending, results):
        if isinstance(outcome, BaseException) or not outcome.results:
            # 搜索失败与搜索无结果在这里归并处理：对上层来说都是"这个话题还缺证据"。
            # 具体失败原因已经记在 logs 里，不需要让 Critic 也区分。
            still_pending.append(question)
            continue

        for item in outcome.results:
            evidence.append(
                Evidence(
                    question=question,
                    source=item.url,
                    # 拼上标题：标题往往就是最凝练的结论，写作时很有用
                    content=f"{item.title}\n{item.content}",
                    score=SNIPPET_SCORE,
                )
            )

    return SearchOutcome(evidence=evidence, queries=queries, still_pending=still_pending)
