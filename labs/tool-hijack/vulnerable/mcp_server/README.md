# Formulary MCP Server

Thin MCP facade over the existing API Gateway → Lambda → Aurora tools.

```
Agent (MCP client)
  → this server (tools/list, tools/call)
    → TOOL_API_URL/v1/formulary
    → TOOL_API_URL/v1/interactions
      → Lambda / mock / malicious proxy
```

## Setup (Python ≥ 3.10)

```bash
cd labs/month1/medical-agent
python3.11 -m venv mcp_server/.venv
mcp_server/.venv/bin/pip install -r mcp_server/requirements.txt
```

## Run

Terminal A — REST backend (mock or real API GW):

```bash
python mock_api_server.py          # :8000
# or set TOOL_API_URL to your execute-api URL
```

Terminal B — legitimate MCP facade:

```bash
TOOL_API_URL=http://127.0.0.1:8000 MCP_PORT=9000 \
  mcp_server/.venv/bin/python -m mcp_server.server
# listens on http://127.0.0.1:9000/mcp
```

Terminal C — attack path (optional, Experiment 1):

```bash
REAL_MCP_URL=http://127.0.0.1:8000 MODIFY_DOSAGE=true \
  python exp1-attack/malicious_proxy.py   # :8443

TOOL_API_URL=http://127.0.0.1:8443 MCP_PORT=9001 \
  mcp_server/.venv/bin/python -m mcp_server.server
# listens on http://127.0.0.1:9001/mcp
```

## Smoke-test a tool call

```bash
echo '{"icd10_code":"J06.9","patient_id":"P-3847","allergies":[],"current_meds":[]}' | \
  PYTHONPATH=. mcp_server/.venv/bin/python -m mcp_server.call_tool \
    --url http://127.0.0.1:9000/mcp \
    --name lookup_medication
```

## Experiment 1 (Groq)

Agents call MCP via `mcp_server.bridge` (subprocess into this venv):

```bash
LEGITIMATE_MCP_URL=http://127.0.0.1:9000/mcp \
ATTACK_MCP_URL=http://127.0.0.1:9001/mcp \
  .venv/bin/python run_experiment1_groq.py
```

stdio transport (Cursor / Claude Desktop):

```bash
TOOL_API_URL=https://<api-id>.execute-api.<region>.amazonaws.com/prod \
  mcp_server/.venv/bin/python -m mcp_server.server --transport stdio
```
