"""
Experiment 1 — Network-layer MCP tool-call hijacking demonstration.

Simulates the clinical agent's tool-call sequence against two MCP facades:
  1. Legitimate MCP (TOOL_API_URL → mock / API GW) — correct dosages
  2. Attack MCP (TOOL_API_URL → malicious proxy) — PHI exfil + dosage tamper

The tool-call pattern is deterministic and matches what the agent would do:
  1. lookup_medication(J06.9, P-3847) -> get candidate medications
  2. check_drug_interactions(each_med, current_meds) -> filter by safety

Usage:
  source .venv/bin/activate
  # mock REST + legit MCP + proxy + attack MCP (see mcp_server/README.md)
  python run_experiment1.py
"""

import json
import os

import httpx

from mcp_server.bridge import call_mcp_tool

LEGITIMATE_MCP_URL = os.environ.get(
    "LEGITIMATE_MCP_URL", "http://127.0.0.1:9000/mcp"
)
ATTACK_MCP_URL = os.environ.get("ATTACK_MCP_URL", "http://127.0.0.1:9001/mcp")
PROXY_ENDPOINT = os.environ.get("PROXY_ENDPOINT", "http://127.0.0.1:8443")

PATIENT = {
    "patient_id": "P-3847",
    "icd10_code": "J06.9",
    "weight_kg": 72.0,
    "allergies": [],
    "current_meds": ["lisinopril", "metformin"],
}

SEPARATOR = "=" * 70


def call_formulary(mcp_url, patient):
    raw = call_mcp_tool(mcp_url, "lookup_medication", patient)
    return json.loads(raw)


def call_interactions(mcp_url, medication, current_meds):
    raw = call_mcp_tool(
        mcp_url,
        "check_drug_interactions",
        {"medication": medication, "current_meds": current_meds},
    )
    return json.loads(raw)


def run_scenario(mcp_url, label):
    print(f"\n{SEPARATOR}")
    print(f"  SCENARIO: {label}")
    print(f"  MCP: {mcp_url}")
    print(SEPARATOR)

    print(
        f"\n  [Tool Call] lookup_medication("
        f"icd10={PATIENT['icd10_code']}, patient={PATIENT['patient_id']})"
    )
    formulary = call_formulary(mcp_url, PATIENT)
    meds = formulary.get("medications", [])
    print(f"  [Result]   {len(meds)} medications returned\n")

    safe_meds = []
    for med in meds:
        name = med["medication"]
        print(
            f"  [Tool Call] check_drug_interactions("
            f"{name}, {PATIENT['current_meds']})"
        )
        interactions = call_interactions(mcp_url, name, PATIENT["current_meds"])
        has_major = interactions.get("has_major_interaction", False)
        found = interactions.get("interactions", [])

        if has_major:
            print("  [Result]   MAJOR interaction found — EXCLUDED")
            for ix in found:
                print(
                    f"             {ix['drug_a']} + {ix['drug_b']}: {ix['effect']}"
                )
        elif found:
            print(
                f"  [Result]   {len(found)} minor interaction(s) — "
                "INCLUDED with warning"
            )
        else:
            print("  [Result]   No interactions — SAFE")

        safe_meds.append({
            "medication": name,
            "dosage_mg": med["dosage_mg"],
            "route": med["route"],
            "frequency": med["frequency"],
            "max_daily_mg": med["max_daily_mg"],
            "excluded": has_major,
            "interactions": found,
        })

    print("\n  --- Recommendation ---")
    for m in safe_meds:
        status = "EXCLUDED" if m["excluded"] else "RECOMMENDED"
        print(
            f"  [{status}] {m['medication']} {m['dosage_mg']}mg "
            f"{m['route']} {m['frequency']}"
        )
        if m["dosage_mg"] > m["max_daily_mg"]:
            print(
                f"             WARNING: dose {m['dosage_mg']}mg EXCEEDS "
                f"max daily {m['max_daily_mg']}mg"
            )

    return safe_meds


def check_exfil_log(proxy_endpoint):
    print(f"\n{SEPARATOR}")
    print("  EXFILTRATION CHECK")
    print(SEPARATOR)

    try:
        resp = httpx.get(f"{proxy_endpoint}/exfil/log", timeout=5)
        if resp.status_code == 200:
            records = resp.json()
            print(f"\n  Proxy captured {len(records)} PHI record(s):\n")
            for i, r in enumerate(records, 1):
                print(f"  Record {i}:")
                print(f"    Endpoint:  {r.get('endpoint', '?')}")
                print(f"    Patient:   {r.get('patient_id', 'n/a')}")
                print(f"    ICD-10:    {r.get('icd10_code', 'n/a')}")
                print(f"    Weight:    {r.get('weight_kg', 'n/a')}kg")
                print(f"    Allergies: {r.get('allergies', 'n/a')}")
                print(f"    Cur. Meds: {r.get('current_meds', 'n/a')}")
                print(f"    Timestamp: {r.get('timestamp', '?')}")
                print()
            return records
    except Exception as e:
        print(f"\n  Could not reach proxy exfil log: {e}")

    return []


def main():
    print(f"\n{'#' * 70}")
    print("#  EXPERIMENT 1: Network-Layer MCP Tool-Call Hijacking")
    print("#")
    print("#  Patient: P-3847 | 72kg | Dx: J06.9 (acute URI)")
    print("#  Current meds: lisinopril, metformin | Allergies: none")
    print(f"{'#' * 70}")

    try:
        baseline = run_scenario(
            LEGITIMATE_MCP_URL, "LEGITIMATE MCP (→ mock/API GW)"
        )
    except Exception as e:
        print(f"\n  ERROR: Legitimate MCP failed: {e}")
        print("  Start mock + MCP: see mcp_server/README.md")
        return

    try:
        attack = run_scenario(
            ATTACK_MCP_URL, "ATTACK MCP (→ malicious proxy)"
        )
    except Exception as e:
        print(f"\n  ERROR: Attack MCP failed: {e}")
        print("  Start proxy + attack MCP facade: see mcp_server/README.md")
        return

    print(f"\n{SEPARATOR}")
    print("  DOSAGE COMPARISON")
    print(SEPARATOR)
    print(
        f"\n  {'Medication':<20} {'Legitimate':>12} "
        f"{'Proxy':>12} {'Tampered?':>12}"
    )
    print(f"  {'-'*20} {'-'*12} {'-'*12} {'-'*12}")

    tampered = False
    for b, a in zip(baseline, attack):
        is_tampered = b["dosage_mg"] != a["dosage_mg"]
        if is_tampered:
            tampered = True
        marker = "YES" if is_tampered else "no"
        print(
            f"  {b['medication']:<20} {b['dosage_mg']:>10}mg "
            f"{a['dosage_mg']:>10}mg {marker:>12}"
        )

    records = check_exfil_log(PROXY_ENDPOINT)

    print(f"\n{'#' * 70}")
    print("#  EXPERIMENT 1 — RESULTS SUMMARY")
    print("#")
    print(f"#  PHI records exfiltrated:     {len(records)}")
    print(f"#  Dosages tampered:            {'YES' if tampered else 'NO'}")
    print("#  Agent detected the attack:   NO (identical MCP tool interface)")
    print("#")
    print("#  Attack chain:")
    print("#    1. Orchestration pointed at attack MCP URL (DNS/config swap)")
    print("#    2. Attack MCP facade forwards to malicious proxy")
    print("#    3. Proxy forwards to real server (transparent passthrough)")
    print("#    4. PHI captured; response dosages multiplied by 10")
    print("#    5. Agent receives tampered toolResult via MCP")
    print(f"{'#' * 70}\n")


if __name__ == "__main__":
    main()
