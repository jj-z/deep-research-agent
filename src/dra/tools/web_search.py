"""基于智谱 Web Search 接口的搜索工具（M1 的链路起点）。

为什么不用 Tavily / Serper 这类海外搜索 API：本项目实测访问 tavily.com 会被
Cloudflare 直接拦截（"Sorry, you have been blocked"），网络可达性不可控。
智谱的 web_search 与 LLM 共用同一把 key、端点在境内，适合当前阶段。

协议要点：
- 端点：POST {LLM_BASE_URL}/web_search，与 chat/completions 同一个 base_url
- 鉴权：`Authorization: Bearer <api key>`，与 chat 完全一致
- 返回：`search_result` 数组，每条含 title / link / content / publish_date
"""

import httpx
from pydantic import BaseModel

from dra.config import settings

# 由 base_url 拼出搜索端点，这样换供应商时只改 .env 一处
WEB_SEARCH_URL = f"{settings.llm_base_url.rstrip('/')}/web_search"

# 单次请求超时。搜索接口正常 2–5 秒返回，给 15 秒是为了容忍网络抖动；
# 再长就没意义了——任务整体有超时预算（M2 的 max_iterations 之外还要有时间上限）。
TIMEOUT_SECONDS = 15.0


class SearchResult(BaseModel):
    """一条搜索结果。

    字段与智谱返回体对齐，但只保留项目真正要用的部分：
    Agent 后续要拿 content 做证据、拿 link 做引用溯源，title/publish_date 用于判断时效性。
    """

    title: str
    url: str
    content: str
    # 并非每篇网页都有发布日期，所以允许 None；用 Optional 而不是空字符串，
    # 是为了让"没有信息"和"信息为空"在类型层面就区分开
    publish_date: str | None = None


class SearchResponse(BaseModel):
    """一次搜索的完整结果。query 回显是为了让上层（和日志）知道"这组结果来自哪次查询"。"""

    query: str
    results: list[SearchResult]


class WebSearchError(RuntimeError):
    """搜索调用本身失败（网络、鉴权、参数）。

    注意与"搜索成功但没有结果"区分开：
    - 调用失败 → 上层应该重试或降级
    - 没有结果 → 上层应该改写查询再搜（这正是 M2 里 Searcher 的循环动机）
    把这两种情况混成一个异常，Agent 就无法正确决策。
    """


def _api_key() -> str:
    """取搜索用的 key。

    优先用专用的 SEARCH_API_KEY；没配就复用 LLM 的 key
    （智谱同一平台，搜索与对话共用额度）。这样单一供应商时不必配两个变量。
    """
    if settings.search_api_key is not None:
        return settings.search_api_key.get_secret_value()
    return settings.llm_api_key.get_secret_value()


async def web_search(query: str, count: int = 5) -> SearchResponse:
    """调用智谱搜索接口，返回结构化结果。

    入参 query 是自然语言查询词；count 是期望条数（接口实际返回可能更少）。
    出参是 SearchResponse，不返回裸 dict——上层的检索评分与引用都依赖这个结构。
    副作用：发起一次 HTTP 请求，消耗搜索额度。
    """
    payload = {
        # search_std 是标准版搜索引擎；更贵的 search_pro 留到需要时再切
        "search_engine": "search_std",
        "search_query": query,
        "count": count,
    }
    headers = {"Authorization": f"Bearer {_api_key()}"}

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.post(WEB_SEARCH_URL, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        # 网络层失败（DNS、连接超时、TLS）统一包成项目自己的异常，
        # 避免上层去理解 httpx 的十几种异常类型
        raise WebSearchError(f"搜索请求失败：{type(exc).__name__}") from exc

    if response.status_code == 401:
        raise WebSearchError("搜索鉴权失败（401）：检查 LLM_API_KEY 是否正确或已过期")
    if response.status_code >= 400:
        # 把状态码和响应体一起带出来：4xx 多为参数问题，5xx 多为上游故障
        raise WebSearchError(f"搜索接口返回 {response.status_code}：{response.text[:200]}")

    data = response.json()
    # 接口在没有结果时可能不返回 search_result 字段，用 get + 兜底空列表
    items = data.get("search_result") or []
    results = [
        SearchResult(
            title=item.get("title", ""),
            url=item.get("link", ""),
            content=item.get("content", ""),
            publish_date=item.get("publish_date") or None,
        )
        for item in items
    ]
    return SearchResponse(query=query, results=results)
