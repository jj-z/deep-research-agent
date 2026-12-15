"""文本切分（M1）：把整页正文切成可检索、可塞进上下文的 chunk（片段）。

为什么必须有这一步：
1. 一页 2 万多字（实测 Python 中文文档），整页塞进上下文会挤掉其它证据；
2. M2 的 Reader 要"分段精读"、M4 的记忆要按片段召回，都依赖"片段"这个粒度；
3. 检索命中也是以片段为单位，命中后才知道该引用哪一段。

放在 `retrievers/` 而不是 `tools/`：切分是检索链路的前置步骤（切分 → 向量化 → 召回），
不是对外的工具能力，M3 的 MCP Server 不需要暴露它。
"""

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

# 单个片段的目标长度（字符数）。中文大致 1 字符 ≈ 0.7~1 token，
# 800 字符留出了"片段 + 提示词 + 多段证据"共存的余量；太小会切断论证，太大则检索不精准。
CHUNK_SIZE = 800

# 相邻片段的重叠长度，取 chunk_size 的 15%。
# 目的：避免句子正好被切在边界上时，两边都读不到完整语义。
# 完全不重叠会丢上下文，重叠过多则重复内容和存储成本上升。
CHUNK_OVERLAP = 120

# 分隔符按"语义强度"从强到弱排列，切分器会先尝试强分隔符，切不动再往下试。
# 中文必须自定义这组分隔符：默认分隔符是英文的 ["\n\n", "\n", " ", ""]，
# 按空格切会把整段中文当成一个超长"单词"，等于没切。
SEPARATORS = ["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""]


def split_documents(
    documents: list[Document],
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
) -> list[Document]:
    """把整页 Document 切成片段。

    入参是抓取工具返回的 Document 列表；出参是片段列表。
    关键行为：**metadata 会原样复制到每个片段**，所以 `source`（原始 URL）
    一直在，后面的引用溯源全靠它。副作用：无（纯内存计算）。

    为什么用 `RecursiveCharacterTextSplitter` 而不是自己 slice 字符串：
    它会按分隔符递归尝试，尽量在段落/句子边界处断开，而 slice 只会把句子劈成两半。
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=SEPARATORS,
        # 用字符数而不是 token 数：这里只做粗切，精确的 token 控制在拼提示词时再做，
        # 否则每切一次都要调一次分词器，成本高且不必要
        length_function=len,
    )
    return splitter.split_documents(documents)
