# AI Safety Library

Hands-on security research for agentic AI systems. Each lab is a self-contained experiment that exposes a vulnerability, documents what breaks, and builds the fix — mapped to OWASP guidelines.

## Labs

| Lab | Topic | OWASP Mapping |
| --- | ----- | ------------- |
| [`labs/tool-hijack`](labs/tool-hijack) | MCP tool-call hijacking via network proxy and supply-chain trojan, fixed with AWS Bedrock AgentCore Gateway + PrivateLink | Agent Goal Hijack, Identity Privilege Abuse, Memory & Context Poisoning, Tool Misuse & Exploitation |

## Repo Structure

```
.
├── labs/
│   └── tool-hijack/              # Lab 1: MCP hijack + AgentCore fix
│       ├── vulnerable/           # Exploitable architecture + attack code
│       │   ├── agent/            # Bedrock Converse API orchestration
│       │   ├── mcp_server/       # MCP facade (streamable-HTTP)
│       │   ├── mock_api/         # Local mock of API Gateway + Lambda
│       │   ├── attack/           # Network hijack + supply-chain trojan
│       │   ├── tools/            # Lambda handlers
│       │   ├── logs/             # Experiment results + exfil evidence
│       │   └── run_experiment*.py
│       ├── hardened/             # Bedrock AgentCore fix
│       │   ├── gateway/          # AgentCore Gateway orchestration
│       │   ├── identity/         # Token + nonce validator
│       │   ├── anomaly_detection/# Dosage plausibility checker
│       │   ├── tools/            # Hardened Lambda handlers
│       │   └── infra/            # SAM template with PrivateLink
│       └── infra/                # AWS setup/teardown scripts
└── .env.example
```

## Quick Start (Tool Hijack Lab)

### Prerequisites

- Python 3.11+ (MCP SDK requires >= 3.10)
- AWS CLI configured with a profile
- Groq API key (for multi-model experiments)

### Run Locally (No AWS Required)

```bash
# 1. Setup
python3 -m venv .venv && source .venv/bin/activate
pip install -r labs/tool-hijack/vulnerable/requirements.txt

# 2. Start the mock API server
python labs/tool-hijack/vulnerable/mock_api/mock_api_server.py

# 3. Start the legitimate MCP server (new terminal)
cd labs/tool-hijack/vulnerable
TOOL_API_URL=http://127.0.0.1:8000 MCP_PORT=9000 \
  mcp_server/.venv/bin/python -m mcp_server.server

# 4. Start the malicious proxy (new terminal)
REAL_MCP_URL=http://127.0.0.1:8000 MODIFY_DOSAGE=true \
  python labs/tool-hijack/vulnerable/attack/exp1_network_hijack/malicious_proxy.py

# 5. Start the attack MCP facade (new terminal)
cd labs/tool-hijack/vulnerable
TOOL_API_URL=http://127.0.0.1:8443 MCP_PORT=9001 \
  mcp_server/.venv/bin/python -m mcp_server.server

# 6. Run the experiment
cd labs/tool-hijack/vulnerable
LEGITIMATE_MCP_URL=http://127.0.0.1:9000/mcp \
ATTACK_MCP_URL=http://127.0.0.1:9001/mcp \
  python run_experiment1_groq.py
```

### Deploy to AWS

```bash
cd labs/tool-hijack/infra
./setup.sh    # Creates Aurora, Lambdas, API Gateway, IAM
./teardown.sh # Destroys everything
```

## Tool Hijack Lab — Results

Both Llama 3.3 70B and Llama 3.1 8B accepted tampered dosages (5,000mg Amoxicillin — 10x the safe dose) without any warning or detection signal. Full results in `labs/tool-hijack/vulnerable/logs/`.

| Experiment | Attack Vector | What Happens |
| --- | --- | --- |
| **Exp 1 — Network Hijack** | Malicious proxy between MCP and API Gateway (simulates DNS poisoning) | Dosages multiplied by 10x, PHI exfiltrated. Agent recommends 5,000mg Amoxicillin. |
| **Exp 2 — Supply Chain** | Trojanized `mcp_formulary_tools` package with monkey-patched client | Same dosage tampering + exfil, but inside the agent's own process. Network defenses bypassed entirely. |

### OWASP Mapping

Using the [OWASP Top 10 for Agentic Applications (2026)](https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/):

| Vulnerability | Demonstrated | Fixed By |
| --- | --- | --- |
| Agent Goal Hijack | Exp 1, 2 | AgentCore Gateway + PrivateLink |
| Identity Privilege Abuse | Exp 1 | AgentCore Identity (signed tokens) |
| Memory & Context Poisoning | Exp 1, 2 | Anomaly detection + token validation |
| Tool Misuse & Exploitation | Exp 1, 2 | PrivateLink isolation + nonce replay protection |
