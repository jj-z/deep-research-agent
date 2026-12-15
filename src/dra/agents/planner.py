"""Planner：把研究问题拆成可检索的子问题。

为什么拆：一个复杂问题直接丢给搜索引擎，只会拿回泛泛的首页；拆成 2–5 个
"能直接当查询词用"的子问题，每个都能搜到具体页面（SPEC 第 2 节的第一个硬伤）。

结构化输出用 `method="function_calling"`：智谱不支持 OpenAI 的 response_format
（见 docs/pitfalls.md 坑 14），不显式指定会在 Pydantic 校验时才炸。
"""

from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from dra.config import settings


class SubQuestion(BaseModel):
    """一个子问题。rationale 不是给用户看的，是让模型先想清"为什么查这个"。"""

    question: str = Field(description="可直接作为搜索关键词的子问题，不超过 30 字")
    rationale: str = Field(description="为什么这个子问题能推进对总问题的回答，一句话")


class Plan(BaseModel):
    """Planner 的输出。数量给下限和上限，避免只拆 1 个（信息不足）或 8 个（成本失控）。"""

    sub_questions: list[SubQuestion] = Field(
        description="2 到 5 个互相补充、不重叠的子问题",
    )


PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "你是研究规划助手。把用户的研究问题拆成 2 到 5 个可独立检索的子问题。\n"
            "要求：\n"
            "1. 子问题之间不重叠，合起来能覆盖总问题；\n"
            "2. 每个子问题要能直接当搜索关键词使用，不要写成'请分析……'这类指令；\n"
            "3. 优先拆出'是什么 / 怎么做 / 有什么限制'三类。",
        ),
        ("human", "研究问题：{question}"),
    ]
)


def build_planner():
    """构造 Planner 链：提示词 + 结构化输出模型。

    温度 0：拆解要稳定，同一个问题两次拆出完全不同的子问题会让评测无法比较。
    """
    llm = ChatOpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        temperature=0.0,
    )
    return PROMPT | llm.with_structured_output(Plan, method="function_calling")


def plan_research(question: str) -> Plan:
    """对外入口：问题 → 子问题列表。副作用：一次 LLM 调用。"""
    result = build_planner().invoke({"question": question})
    # 防御性兜底：模型偶尔只返回 1 个，这时至少保证不是空列表，
    # 否则后续 Searcher 会拿到空 pending、图直接空转一轮
    if not result.sub_questions:
        raise ValueError("Planner 没有拆出任何子问题")
    return result
