"""验证文本切分（M1 第 4 步）。

跑法（项目根目录）：

    uv run python scripts/check_split.py

观察三点：
1. 切出的片段数量与长度分布是否合理；
2. 每个片段的 metadata 里是否还带着 source（引用溯源的前提）；
3. 片段开头是否落在句子边界上，而不是从半句话开始。
"""

import asyncio

from dra.retrievers.splitter import CHUNK_SIZE, split_documents
from dra.tools.fetch_page import fetch_page

URL = "https://docs.python.org/zh-cn/3/library/asyncio-task.html"


async def main() -> None:
    documents = await fetch_page(URL)
    chunks = split_documents(documents)

    lengths = [len(chunk.page_content) for chunk in chunks]
    print("整页字符数:", sum(lengths), "（切分前）")
    print("片段数:", len(chunks))
    print("目标 chunk_size:", CHUNK_SIZE)
    print("片段长度 最小/最大/平均:", min(lengths), max(lengths), round(sum(lengths) / len(lengths)))

    first = chunks[0]
    print("\n--- 第 1 个片段 ---")
    print("metadata:", first.metadata)
    print("开头 100 字:", first.page_content[:100].replace("\n", " "))

    # 检查所有片段的 source 是否都在：这是引用溯源不丢失的硬条件
    sources_ok = all("source" in chunk.metadata for chunk in chunks)
    print("\n所有片段都带 source:", sources_ok)


if __name__ == "__main__":
    asyncio.run(main())
