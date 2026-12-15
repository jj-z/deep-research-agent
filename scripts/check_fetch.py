"""验证网页抓取工具（M1 第 3 步）。

跑法（项目根目录）：

    uv run python scripts/check_fetch.py

选这两个 URL 的原因：
- example.com 是最小页面，用来确认"能拿到内容"这条最基本路径
- Python 官方文档正文长、结构规范，用来观察 page_content 的长度与 metadata
"""

import asyncio

from dra.tools.fetch_page import fetch_page

URLS = [
    "https://example.com",
    "https://docs.python.org/zh-cn/3/library/asyncio-task.html",
]


async def main() -> None:
    for url in URLS:
        documents = await fetch_page(url)
        print(f"\n=== {url} ===")
        print("Document 条数:", len(documents))
        for doc in documents:
            # metadata 里最关键的是 source，它是后面引用溯源的唯一依据
            print("metadata:", doc.metadata)
            print("正文长度:", len(doc.page_content))
            print("正文开头:", doc.page_content.strip()[:120].replace("\n", " "))


if __name__ == "__main__":
    asyncio.run(main())
