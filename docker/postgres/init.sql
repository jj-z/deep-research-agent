-- 本文件在"数据卷为空"的首次启动时由 PostgreSQL 官方入口脚本自动执行。
-- 已有数据的卷不会重跑这里，改完需要 docker compose down -v 再 up。
--
-- 作用：启用 pgvector 扩展。它提供 vector 类型与相似度检索（<->、<=> 等运算符），
-- M1 的证据向量检索、M4 的长期记忆召回都依赖它，所以在这里一次性打开。

CREATE EXTENSION IF NOT EXISTS vector;
