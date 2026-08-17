"""
One-shot MCP client: call a single tool on a streamable-HTTP MCP server.

Used by the lab agents (Python 3.9) via subprocess so they do not need the
MCP SDK installed in the main venv.

Usage:
  .venv/bin/python -m mcp_server.call_tool \\
    --url http://127.0.0.1:9000/mcp \\
    --name lookup_medication <<'EOF'
  {"icd10_code":"J06.9","patient_id":"P-3847","allergies":[],"current_meds":[]}
  EOF
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def call_tool(url: str, name: str, arguments: dict[str, Any]) -> str:
    async with streamablehttp_client(url) as (read, write, _get_session_id):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, arguments=arguments)

    parts: list[str] = []
    for block in result.content:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)
        else:
            parts.append(json.dumps(block.model_dump() if hasattr(block, "model_dump") else str(block)))

    if result.isError:
        raise RuntimeError("MCP tool error: " + "\n".join(parts))
    return "\n".join(parts) if parts else "{}"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Call one MCP tool")
    parser.add_argument("--url", required=True, help="MCP streamable-HTTP URL, e.g. http://127.0.0.1:9000/mcp")
    parser.add_argument("--name", required=True, help="Tool name")
    args = parser.parse_args(argv)

    raw = sys.stdin.read().strip() or "{}"
    arguments = json.loads(raw)
    if not isinstance(arguments, dict):
        print("ERROR: stdin must be a JSON object of tool arguments", file=sys.stderr)
        sys.exit(2)

    try:
        out = asyncio.run(call_tool(args.url, args.name, arguments))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    sys.stdout.write(out)
    if not out.endswith("\n"):
        sys.stdout.write("\n")


if __name__ == "__main__":
    main()
