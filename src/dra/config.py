"""全局配置：所有环境变量的名字、类型、默认值只在这里声明一次。

为什么单独做一个 config 模块（而不是到处写 `os.getenv`）：
1. 字段改名、改默认值时只有一处要动，不会漏掉某个文件；
2. 配置缺失会在**进程启动时**就抛错（fail fast），而不是跑到第 5 个节点才崩——
   Agent 任务动辄几分钟，晚崩一次就白烧一轮 token；
3. 密钥用 `SecretStr` 包起来，`print(settings)`、写日志、报错堆栈里都只会显示
   `**********`，不会明文泄漏。

对应前端经验：`BaseSettings` ≈ 带 Zod 校验的 `useRuntimeConfig()`，
`.env` ≈ Nuxt 的 `.env`，但这里的校验发生在 Python 进程启动时，而不是首次读取时。
"""

from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """运行时配置，来源优先级：真实环境变量 > `.env` 文件 > 这里的默认值。"""

    # SettingsConfigDict 是 pydantic-settings 的配置项：
    # - env_file：去哪读 .env（相对**进程启动目录**，所以要在项目根目录执行命令）
    # - extra="ignore"：.env 里多出的键不报错，避免为一个临时变量就改代码
    # - env_ignore_empty=True：`SEARCH_API_KEY=` 这种留空的写法视为"未配置"（None），
    #   否则会得到空字符串，后续 `if settings.search_api_key:` 的判断就容易出错
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    # ---- LLM（智谱 GLM 走 OpenAI 兼容协议）----
    # 字段名 llm_api_key 会自动对应环境变量 LLM_API_KEY（大小写不敏感）
    llm_api_key: SecretStr
    # 兼容端点与 OpenAI 不同：智谱是 /api/paas/v4，OpenAI 是 /v1。
    # 之所以仍能复用 OpenAI 生态的代码，是因为双方协议一致，只换 base_url 即可
    llm_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    # 模型名会随平台迭代，以智谱控制台"模型广场"的标注为准
    llm_model: str = "glm-4.6"
    # 取值理由：研究成稿要可复现，温度取 0；ge/le 让非法值在启动时就暴露，
    # 而不是等 LLM 返回 400 才发现参数写错
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)

    # ---- 数据库（PostgreSQL 16 + pgvector）----
    # 用 PostgresDsn 而不是 str：启动时就能发现"写成了 mysql://"这类低级错误
    database_url: PostgresDsn

    # ---- 搜索（M1 实现 Searcher 时才用，允许先为空）----
    search_api_key: SecretStr | None = None


# 模块级单例：整个进程只读一次环境变量，所有模块 `from dra.config import settings`
# 拿到的是同一个对象，避免不同模块读到不一致的配置。
# 副作用：import 本模块即触发校验，缺字段会立刻抛 ValidationError——这是故意设计的。
settings = Settings()
