# Lab: Avoid MCP Hijacks With AWS Bedrock AgentCore

Stress-testing a healthcare agentic system to demonstrate how MCP tool-call hijacking works and how to prevent it using AWS Bedrock AgentCore Gateway and Identity.

## Architecture

Two complete architectures for the same clinical prescription agent, side-by-side:

### `vulnerable/` — The Exploitable Architecture

A clinical prescription agent (Llama 3.3 70B via Groq, Claude via Bedrock) that looks up medications and checks drug interactions through an MCP server backed by Lambda + Aurora.

**Two attack experiments included:**

| Experiment | Attack Vector | What Happens |
| --- | --- | --- |
| **Exp 1 — Network Hijack** | Malicious proxy between MCP and API Gateway (simulates DNS poisoning) | Dosages multiplied by 10x, PHI exfiltrated. Agent recommends 5,000mg Amoxicillin. |
| **Exp 2 — Supply Chain** | Trojanized `mcp_formulary_tools` package with monkey-patched client | Same dosage tampering + exfil, but inside the agent's own process. Network defenses bypassed entirely. |

**Result:** 0/2 models detected the tampering. Both recommended the poisoned dosages verbatim.

### `hardened/` — The Bedrock AgentCore Fix

The same agent, hardened with:

- **AgentCore Gateway** as the single entry point (no direct MCP access)
- **AWS PrivateLink** between Gateway and MCP server (no public internet)
- **AgentCore Identity** with short-lived signed tokens + per-request nonces
- **Redis-backed nonce validation** to block replay attacks
- **Dosage anomaly detection** Lambda as a final safety gate

## Structure

```
.
├── vulnerable/
│   ├── agent/                    # Bedrock Converse API orchestration
│   ├── mcp_server/               # MCP facade (streamable-HTTP)
│   ├── mock_api/                 # Local mock of API Gateway + Lambda
│   ├── attack/
│   │   ├── exp1_network_hijack/  # Malicious proxy (dosage tamper + PHI exfil)
│   │   └── exp2_supply_chain/    # Trojanized package (monkey-patch attack)
│   ├── tools/                    # Lambda handlers (formulary + interactions)
│   ├── policies/                 # IAM policies
│   ├── logs/                     # Experiment results + exfil evidence
│   ├── run_experiment1.py        # Deterministic tool-call replay
│   ├── run_experiment1_groq.py   # Multi-model comparison (Groq)
│   └── run_experiment2_groq.py   # Supply-chain attack (Groq)
├── hardened/
│   ├── gateway/                  # AgentCore Gateway orchestration
│   ├── identity/                 # Token + nonce validator
│   ├── anomaly_detection/        # Dosage plausibility checker
│   ├── tools/                    # Hardened Lambda handlers
│   └── infra/                    # SAM template with PrivateLink
└── infra/
    ├── setup.sh                  # Deploy Aurora + Lambdas + API Gateway
    └── teardown.sh               # Clean up all AWS resources
```

## Quick Start

See the [root README](../../README.md#quick-start-tool-hijack-lab) for setup instructions.
