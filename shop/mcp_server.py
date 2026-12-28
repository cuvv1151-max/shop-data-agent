"""The same tools for any program that speaks MCP, such as an editor or a desktop assistant.

    python -m shop.mcp_server       # over standard input and output; the client starts it
"""
from mcp.server import MCPServer

from .tools import SPECS, Tools

NAMES = ("search_docs", "get_lineage", "run_sql", "check_quality")


def server(tools: Tools):
    out = MCPServer("shop-data", instructions="电商公司的数据：先用 search_docs 查口径，再用 run_sql 取数。", log_level="WARNING")
    for name in NAMES:
        about = SPECS[name]["function"]
        inputs = "；".join(f"{k}：{v['description']}" for k, v in about["parameters"]["properties"].items())
        out.add_tool(getattr(tools, name), name=name, description=f"{about['description']}\n参数 {inputs}")
    return out


if __name__ == "__main__":
    from . import key
    from .agent import Office
    from .model import Bailian
    server(Office(Bailian() if key.read()[0] else None).tools()).run()        # without a key the documents are searched by words alone
