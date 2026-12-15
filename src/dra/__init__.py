"""深度研究 Agent（Deep Research Agent）后端包。

目录职责见 SPEC 附录 A：
- graph/       LangGraph 状态图：节点连接、条件边、循环
- agents/      Planner / Searcher / Reader / Writer / Critic
- tools/       工具实现（web_search / fetch_page / parse_pdf / write_report）
- retrievers/  检索与多路召回融合
- memory/      长期记忆写入与召回
- eval/        评测指标计算
- db/          数据库模型与迁移
"""
