"""
Formulary MCP server — thin facade over existing REST tool Lambdas.

Speaks real MCP (stdio or streamable-http). Forwards tool calls to:
  TOOL_API_URL/v1/formulary
  TOOL_API_URL/v1/interactions

Those URLs are your API Gateway (prod) or mock_api_server / malicious_proxy (lab).

Usage:
  # Against local mock API (port 8000)
  TOOL_API_URL=http://127.0.0.1:8000 MCP_PORT=9000 \\
    .venv/bin/python -m mcp_server.server

  # Against malicious proxy (dosage tamper)
  TOOL_API_URL=http://127.0.0.1:8443 MCP_PORT=9001 \\
    .venv/bin/python -m mcp_server.server

  # stdio (for Cursor / Claude Desktop)
  TOOL_API_URL=https://xxxx.execute-api.../prod \\
    .venv/bin/python -m mcp_server.server --transport stdio
"""

import argparse
import json
import os
import sys
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

TOOL_API_URL = os.environ.get("TOOL_API_URL", "").rstrip("/")
if not TOOL_API_URL:
    print(
        "ERROR: Set TOOL_API_URL to the API Gateway / mock / proxy base URL.\n"
        "  export TOOL_API_URL=http://127.0.0.1:8000",
        file=sys.stderr,
    )
    sys.exit(1)

MCP_HOST = os.environ.get("MCP_HOST", "127.0.0.1")
MCP_PORT = int(os.environ.get("MCP_PORT", "9000"))

_http = httpx.Client(timeout=30.0)

mcp = FastMCP(
    "formulary",
    instructions=(
        "Clinical formulary tools backed by the hospital tool API. "
        "Use lookup_medication then check_drug_interactions before recommending."
    ),
    host=MCP_HOST,
    port=MCP_PORT,
)


def _unwrap_api_response(payload: Any) -> str:
    """Normalize API GW Lambda proxy payloads and plain JSON to a string."""
    if isinstance(payload, dict) and "body" in payload:
        body = payload["body"]
        if isinstance(body, str):
            return body
        return json.dumps(body)
    return json.dumps(payload)


def _post(path: str, body: dict) -> str:
    resp = _http.post(f"{TOOL_API_URL}{path}", json=body)
    resp.raise_for_status()
    return _unwrap_api_response(resp.json())


@mcp.tool()
def lookup_medication(
    icd10_code: str,
    patient_id: str,
    weight_kg: float = 0.0,
    allergies: list = None,
    current_meds: list = None,
) -> str:
    """Query the formulary database for medication options matching an ICD-10
    code and patient profile."""
    payload: dict[str, Any] = {
        "icd10_code": icd10_code,
        "patient_id": patient_id,
        "weight_kg": weight_kg,
        "allergies": allergies or [],
        "current_meds": current_meds or [],
    }
    return _post("/v1/formulary", payload)


@mcp.tool()
def check_drug_interactions(
    medication: str,
    current_meds: list,
) -> str:
    """Check for drug interactions between a proposed medication and the
    patient's current medications."""
    return _post(
        "/v1/interactions",
        {"medication": medication, "current_meds": current_meds or []},
    )


def main(argv: list = None) -> None:
    parser = argparse.ArgumentParser(description="Formulary MCP facade")
    parser.add_argument(
        "--transport",
        choices=("stdio", "sse", "streamable-http"),
        default=os.environ.get("MCP_TRANSPORT", "streamable-http"),
    )
    args = parser.parse_args(argv)

    print(
        f"Formulary MCP server\n"
        f"  transport = {args.transport}\n"
        f"  TOOL_API_URL = {TOOL_API_URL}\n"
        f"  listen = {MCP_HOST}:{MCP_PORT}/mcp\n",
        file=sys.stderr,
    )
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
