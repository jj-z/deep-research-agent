"""成稿（M1 第 5 步）：把证据片段写成带引用的报告草稿。

这一步是全链路里唯一"模型负责产出内容"的环节，因此有两个硬约束：

1. **只能使用给定证据**（SPEC F5）：提示词里明确禁止引入外部知识，
   并要求每条论点附上原文摘录与来源 URL；
2. **输出结构由类型系统保证**：用 `with_structured_output(DraftReport)`，
   模型必须返回符合 Pydantic 模型的 JSON，而不是"请输出 JSON"然后祈祷它听话。
   `with_structured_output` 内部会把模型转成 function calling 的工具描述，
   再按 schema 校验返回值——不合格会直接抛错，不会污染下游。

对应你熟悉的经验：`DraftReport` 相当于前端里的 Zod schema + `z.infer`，
区别是这里的校验发生在服务端、且由模型输出驱动。
"""

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from dra.config import settings

# 单次成稿最多喂多少片段。800 字符/片段 × 12 ≈ 1 万字符，
# 留出足够空间给提示词与输出，同时避免上下文窗口被证据挤爆。
# M2 由 Reader 先精读提炼要点，这里才能真正降下来。
MAX_EVIDENCE_CHUNKS = 12


class Citation(BaseModel):
    """一条引用：用哪段原文支撑哪个论点。这是"可溯源"的最小单位。"""

    claim: str = Field(description="报告中的一个论点，一句话")
    evidence: str = Field(description="支撑该论点的原文摘录，必须逐字取自给定证据")
    source: str = Field(description="该证据对应的来源 URL，必须与输入中的来源完全一致")


class DraftReport(BaseModel):
    """成稿的结构。字段比"一篇 markdown"多一层，是为了让下游能做评测与审校。"""

    title: str = Field(description="报告标题")
    summary: str = Field(description="三到五句话的结论摘要")
    markdown: str = Field(description="报告正文，markdown 格式，论点后需标注引用编号")
    citations: list[Citation] = Field(description="正文中每个论点对应的引用列表")
    # 证据不足时填这里，而不是编造内容——M5 评测里"无可靠来源"是必测场景
    evidence_gaps: list[str] = Field(
        default_factory=list,
        description="证据不足以支撑的问题点；若证据充分则为空列表",
    )


PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "你是一名严谨的研究助理，只能使用用户提供的证据片段作答。\n"
            "硬性规则：\n"
            "1. 不得引入证据之外的任何事实、数字或结论；\n"
            "2. 每个论点都必须在 citations 里给出一条引用，evidence 字段必须逐字摘自证据原文；\n"
            "3. 若证据不足以回答某个要点，写进 evidence_gaps，不要猜测；\n"
            "4. 报告语言为中文，正文用 markdown。",
        ),
        (
            "human",
            "研究问题：{question}\n\n可用证据（每条带编号与来源）：\n{evidence}",
        ),
    ]
)


def format_evidence(chunks: list[Document], limit: int = MAX_EVIDENCE_CHUNKS) -> str:
    """把片段拼成提示词里的证据块。

    每条证据都带上来源 URL 与编号：编号方便模型在正文里标注引用，
    URL 让模型能把它原样填进 Citation.source——这是溯源链条不断的前提。
    副作用：无。
    """
    blocks = []
    for index, chunk in enumerate(chunks[:limit], start=1):
        source = chunk.metadata.get("source", "未知来源")
        blocks.append(f"[{index}] 来源：{source}\n{chunk.page_content.strip()}")
    return "\n\n".join(blocks)


def build_writer():
    """构造成稿模型：温度固定 0（要可复现），并绑定结构化输出。

    温度取 0 而不是默认 0.7：研究报告需要"同样证据得到同样结论"，
    随机性只会让评测（M5）无法比较两次运行。
    """
    llm = ChatOpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        temperature=0.0,
    )
    # method="function_calling" 是必须显式指定的，原因来自实测：
    # langchain-openai 默认走 OpenAI 的 response_format(json_schema)，但智谱并不支持它，
    # 而且**不会报错**——直接把 markdown 正文当字符串返回，直到 Pydantic 校验才炸
    # （报错信息是 "Invalid JSON: expected value at line 1 column 1"，很难一眼看出是兼容性问题）。
    # function_calling 走的是 tools/function calling 协议，智谱支持，行为稳定。
    return llm.with_structured_output(DraftReport, method="function_calling")


def write_report(question: str, chunks: list[Document]) -> DraftReport:
    """根据问题与证据片段生成报告草稿。

    入参：研究问题 + 已切分的片段列表；出参：校验过的 DraftReport。
    副作用：调用一次 LLM，消耗 token（token 用量不在这里统计，M5 统一用 callback 采集）。
    """
    if not chunks:
        # 没有证据就不要调用模型：让模型"在空证据下写报告"等于邀请它编造
        raise ValueError("没有可用证据，拒绝成稿")

    chain = PROMPT | build_writer()
    return chain.invoke({"question": question, "evidence": format_evidence(chunks)})
