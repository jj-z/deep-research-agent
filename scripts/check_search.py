"""验证智谱 web_search 工具是否可用（M1 第 2 步）。

跑法（项目根目录）：

    uv run python scripts/check_search.py
"""

import asyncio

from dra.tools.web_search import web_search


async def main() -> None:
    response = await web_search("LangGraph Checkpoint 如何实现断点续跑", count=3)

    print("查询:", response.query)
    print("条数:", len(response.results))
    for index, item in enumerate(response.results, start=1):
        print(f"\n{index}. {item.title}")
        print("   URL:", item.url)
        print("   日期:", item.publish_date or "未知")
        # 只截前 80 字，避免把整篇正文刷到终端
        print("   摘要:", item.content[:80].replace("\n", " "))


if __name__ == "__main__":
    asyncio.run(main())
