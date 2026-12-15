"""MCP Server 入口（M3 实现）。

工具实现写在 src/dra/tools/，这里只负责按 MCP 协议把工具暴露出去，
这样同一份工具既能被 Agent 调用，也能挂载到 Cursor。
"""
