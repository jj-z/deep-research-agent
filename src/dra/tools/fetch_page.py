"""抓取网页正文（M1：搜索之后的第二步）。

用 LangChain 的 `WebBaseLoader` 把 URL 变成 `Document`：
- `page_content`：去掉 script/style 之后的正文纯文本
- `metadata`：至少包含 `source`（原始 URL），后续引用溯源要靠它

几个必须知道的默认行为：
1. **WebBaseLoader 会检查 robots.txt**，站点禁止抓取时直接报错，不会硬抓；
2. 它内部用 requests 同步请求，所以在 async 流程里要用 `asyncio.to_thread` 包一层，
   否则会阻塞事件循环；
3. 它只负责"拿 HTML 并抽正文"，不负责正文之外的清洗（导航栏、评论等仍可能残留），
   这部分在下一步"切分 + 精炼"里处理。
"""

import asyncio
import os

# 必须显式声明 User-Agent：不少站点会拒绝默认的 python-requests UA，
# 而且带着项目标识去抓取是基本的礼貌（对方能追溯来源、便于联系）。
USER_AGENT = "dra-research-agent/0.1 (personal learning project)"

# 注意这行必须写在 import LangChain 之前：loader 模块在**导入时**就会读取
# USER_AGENT 环境变量，晚了就只会在控制台留一条 "USER_AGENT environment variable not set" 警告。
# setdefault 而非直接赋值：外部若已配置，尊重外部值。
os.environ.setdefault("USER_AGENT", USER_AGENT)

from langchain_community.document_loaders import WebBaseLoader  # noqa: E402
from langchain_core.documents import Document  # noqa: E402

# 单页抓取超时。给 15 秒与搜索一致：正常页面 1–3 秒，慢站也不该拖住整条链路
TIMEOUT_SECONDS = 15.0


class FetchError(RuntimeError):
    """抓取失败（网络、超时、站点拒绝）。

    与搜索工具的设计保持一致：失败抛异常，让上层决定跳过这一条还是整条链路重试。
    论文式报告里"某条来源抓不到"是常态，所以上层必须能逐条容错。
    """


async def fetch_page(url: str) -> list[Document]:
    """抓取单个 URL 的正文。

    入参 url 必须是 http/https 绝对地址；出参是 Document 列表（通常只有 1 个元素，
    loader 对某些页面会按块返回多条）。副作用：发起一次 HTTP 请求。

    这里捕获 Exception 而不是某个具体异常，原因是 WebBaseLoader 内部可能抛
    requests 的超时/连接错误、robots.txt 拒绝的 ValueError 等多种类型，
    对外统一成 FetchError，上层只需要处理一种情况。
    """
    loader = WebBaseLoader(
        url,
        # requests_kwargs 会原样传给底层 requests.get，超时必须显式设置，
        # 否则遇到不响应的站点会一直挂着
        requests_kwargs={"timeout": TIMEOUT_SECONDS, "headers": {"User-Agent": USER_AGENT}},
    )
    try:
        # to_thread 把同步阻塞调用挪到线程池，等价于"异步的同步函数"
        return await asyncio.to_thread(loader.load)
    except Exception as exc:  # noqa: BLE001 —— 理由见 docstring
        raise FetchError(f"抓取失败 {url}：{type(exc).__name__}") from exc
