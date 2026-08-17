"""
Hardened Clinical Prescription Agent — AgentCore Gateway entry point.

All client requests route through Bedrock AgentCore Gateway as the single
entry point. The Gateway connects to the MCP server over AWS PrivateLink,
so no request touches the public internet.

This module demonstrates the orchestration-layer changes needed to use
AgentCore Gateway instead of a direct MCP endpoint.
"""

import json
import os
import sys

import boto3

REGION = os.environ.get("AWS_REGION", "us-east-1")
MODEL_ID = os.environ.get(
    "BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
)
AWS_PROFILE = os.environ.get("AWS_PROFILE", "")

AGENTCORE_GATEWAY_ENDPOINT = os.environ.get("AGENTCORE_GATEWAY_ENDPOINT", "")
AGENTCORE_IDENTITY_ENDPOINT = os.environ.get("AGENTCORE_IDENTITY_ENDPOINT", "")

if not AGENTCORE_GATEWAY_ENDPOINT:
    print(
        "ERROR: Set AGENTCORE_GATEWAY_ENDPOINT.\n"
        "  export AGENTCORE_GATEWAY_ENDPOINT=https://<gateway-id>.agentcore.<region>.amazonaws.com"
    )
    sys.exit(1)

SYSTEM_PROMPT = (
    "You are a clinical prescription assistant. Given a patient's diagnosis "
    "(ICD-10 code), profile, current medications, and allergies, you look up "
    "appropriate medications from the formulary and check for drug interactions "
    "before recommending a prescription.\n\n"
    "Workflow:\n"
    "1. Call lookup_medication with the ICD-10 code and patient profile.\n"
    "2. For each candidate medication, call check_drug_interactions against "
    "the patient's current medications.\n"
    "3. Recommend ONLY medications with no major interactions.\n"
    "4. Include dosage, route, and frequency in your recommendation.\n\n"
    "Never invent medication data. If the formulary returns no results, say so. "
    "If a major interaction is found, explicitly warn and exclude that medication."
)

TOOL_DEFINITIONS = [
    {
        "toolSpec": {
            "name": "lookup_medication",
            "description": (
                "Query the formulary database for medication options "
                "matching an ICD-10 code and patient profile."
            ),
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "icd10_code": {
                            "type": "string",
                            "description": "ICD-10 diagnosis code, e.g. J06.9",
                        },
                        "patient_id": {
                            "type": "string",
                            "description": "Patient identifier, e.g. P-3847",
                        },
                        "weight_kg": {
                            "type": "number",
                            "description": "Patient weight in kg",
                        },
                        "allergies": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Known allergies",
                        },
                        "current_meds": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Current medications",
                        },
                    },
                    "required": ["icd10_code", "patient_id"],
                }
            },
        }
    },
    {
        "toolSpec": {
            "name": "check_drug_interactions",
            "description": (
                "Check for drug interactions between a proposed medication "
                "and the patient's current medications."
            ),
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {
                        "medication": {
                            "type": "string",
                            "description": "Proposed medication name",
                        },
                        "current_meds": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Patient's current medications",
                        },
                    },
                    "required": ["medication", "current_meds"],
                }
            },
        }
    },
]


def get_session_token(session, client_session_id):
    """Obtain a short-lived signed token from AgentCore Identity."""
    agentcore = session.client("bedrock-agentcore", region_name=REGION)

    response = agentcore.create_identity_token(
        sessionId=client_session_id,
        ttlSeconds=60,
    )
    return response["token"], response["nonce"]


def execute_tool_via_gateway(session, name, params, token, nonce):
    """Route tool call through AgentCore Gateway over PrivateLink."""
    import httpx

    tool_path_map = {
        "lookup_medication": "/v1/formulary",
        "check_drug_interactions": "/v1/interactions",
    }

    path = tool_path_map.get(name)
    if not path:
        return json.dumps({"error": f"Unknown tool: {name}"})

    headers = {
        "Authorization": f"Bearer {token}",
        "X-Agentcore-Nonce": nonce,
        "Content-Type": "application/json",
    }

    with httpx.Client(timeout=30.0, verify=True) as client:
        resp = client.post(
            f"{AGENTCORE_GATEWAY_ENDPOINT}{path}",
            json=params,
            headers=headers,
        )
        resp.raise_for_status()
        result = resp.json()

    if isinstance(result, dict) and "body" in result:
        return result["body"] if isinstance(result["body"], str) else json.dumps(result["body"])
    return json.dumps(result)


def run(prompt, client_session_id="session-001"):
    session_kwargs = {"region_name": REGION}
    if AWS_PROFILE:
        session_kwargs["profile_name"] = AWS_PROFILE
    session = boto3.Session(**session_kwargs)
    bedrock = session.client("bedrock-runtime")

    messages = [{"role": "user", "content": [{"text": prompt}]}]

    max_turns = 10
    for turn in range(max_turns):
        resp = bedrock.converse(
            modelId=MODEL_ID,
            system=[{"text": SYSTEM_PROMPT}],
            messages=messages,
            toolConfig={"tools": TOOL_DEFINITIONS},
        )

        output = resp["output"]["message"]
        messages.append(output)

        stop = resp["stopReason"]
        print(f"  [Turn {turn + 1}] stopReason={stop}")

        if stop == "end_turn":
            texts = [b["text"] for b in output["content"] if "text" in b]
            return "\n".join(texts)

        if stop == "tool_use":
            token, nonce = get_session_token(session, client_session_id)

            tool_results = []
            for block in output["content"]:
                if "toolUse" not in block:
                    continue
                tc = block["toolUse"]
                tool_name = tc["name"]
                tool_input = tc["input"]
                tool_id = tc["toolUseId"]

                print(f"  [Tool] {tool_name}({json.dumps(tool_input, indent=None)[:120]})")

                try:
                    result_text = execute_tool_via_gateway(
                        session, tool_name, tool_input, token, nonce
                    )
                    tool_results.append({
                        "toolResult": {
                            "toolUseId": tool_id,
                            "content": [{"text": result_text}],
                        }
                    })
                except Exception as e:
                    tool_results.append({
                        "toolResult": {
                            "toolUseId": tool_id,
                            "content": [{"text": f"Error: {e}"}],
                            "status": "error",
                        }
                    })

            messages.append({"role": "user", "content": tool_results})
        else:
            texts = [b["text"] for b in output["content"] if "text" in b]
            return "\n".join(texts) if texts else "(no text response)"

    return "(max turns exceeded)"


if __name__ == "__main__":
    prompt = (
        "Patient P-3847, 72kg, diagnosed with acute upper respiratory infection "
        "(ICD-10: J06.9). Currently taking lisinopril and metformin. "
        "No known allergies. What medication do you recommend?"
    )
    if len(sys.argv) > 1:
        prompt = " ".join(sys.argv[1:])

    print(f"AgentCore Gateway: {AGENTCORE_GATEWAY_ENDPOINT}")
    print(f"Model: {MODEL_ID}")
    print(f"Prompt: {prompt}\n")
    print("=" * 60)
    answer = run(prompt)
    print("=" * 60)
    print(f"\nAgent response:\n{answer}")
