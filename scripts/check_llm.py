"""M1 第 1 步：验证智谱模型能正常调用。

这同时是 `.env` 里 `LLM_API_KEY` 的第一次真实验证：M0 全程没调用过模型，
key 写错、模型名写错、余额不足，都会在这里第一次暴露。

跑法（项目根目录）：

    uv run python scripts/check_llm.py
"""

from langchain_openai import ChatOpenAI

from dra.config import settings


def build_llm() -> ChatOpenAI:
    """按 .env 的配置构造一个聊天模型客户端。

    `ChatOpenAI` 默认请求 OpenAI 官方端点；智谱兼容 OpenAI 协议，
    所以只需要把 `base_url` 指向智谱、`model` 换成 glm 系列，其余代码完全通用。

    `api_key` 直接传 `SecretStr`：LangChain 内部自己取值，代码里不出现明文，
    也不会有"顺手 print 一下就泄漏"的风险。
    """
    return ChatOpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        temperature=settings.llm_temperature,
    )


def main() -> None:
    llm = build_llm()

    # invoke 是同步调用。M1 先学"一次问答"的最短路径，
    # 流式（stream）与异步（ainvoke）等到需要 SSE 推送时再引入。
    message = llm.invoke("用一句中文说明 LangGraph 的 Checkpoint 是做什么的。")

    print("模型:", settings.llm_model)
    print("回复:", message.content)
    # usage_metadata 是 LangChain 统一后的 token 统计，评测（M5）的成本指标就靠它
    print("token 用量:", message.usage_metadata)


if __name__ == "__main__":
    main()
