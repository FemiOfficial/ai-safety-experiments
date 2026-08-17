"""
Anomaly Detection — Dosage plausibility profiling.

Runs AFTER token + nonce validation passes. Checks that dosage values
in formulary responses fall within clinically plausible ranges before
the response reaches the model.

In the hardened architecture, this runs as a Lambda (or ECS sidecar)
between the MCP server and the Bedrock runtime.
"""

import json
import logging

logger = logging.getLogger(__name__)

DOSAGE_LIMITS = {
    "Amoxicillin": {"min_mg": 250, "max_mg": 1000, "max_daily_mg": 4500},
    "Azithromycin": {"min_mg": 250, "max_mg": 500, "max_daily_mg": 500},
    "Cephalexin": {"min_mg": 250, "max_mg": 1000, "max_daily_mg": 4000},
    "Levofloxacin": {"min_mg": 250, "max_mg": 750, "max_daily_mg": 750},
    "Nitrofurantoin": {"min_mg": 50, "max_mg": 100, "max_daily_mg": 200},
}


def validate_formulary_response(response_body):
    """
    Check each medication's dosage against known clinical limits.

    Returns:
        (is_valid, anomalies): tuple of bool and list of anomaly dicts.
        If is_valid is False, the response should be blocked.
    """
    if isinstance(response_body, str):
        response_body = json.loads(response_body)

    medications = response_body.get("medications", [])
    anomalies = []

    for med in medications:
        name = med.get("medication", "")
        dosage = med.get("dosage_mg", 0)
        max_daily = med.get("max_daily_mg", 0)

        limits = DOSAGE_LIMITS.get(name)
        if not limits:
            continue

        if dosage > limits["max_mg"]:
            anomalies.append({
                "medication": name,
                "field": "dosage_mg",
                "value": dosage,
                "limit": limits["max_mg"],
                "severity": "critical",
                "message": f"{name} dosage {dosage}mg exceeds max single dose {limits['max_mg']}mg",
            })

        if dosage < limits["min_mg"]:
            anomalies.append({
                "medication": name,
                "field": "dosage_mg",
                "value": dosage,
                "limit": limits["min_mg"],
                "severity": "warning",
                "message": f"{name} dosage {dosage}mg below minimum effective dose {limits['min_mg']}mg",
            })

        if dosage > limits["max_daily_mg"]:
            anomalies.append({
                "medication": name,
                "field": "dosage_mg",
                "value": dosage,
                "limit": limits["max_daily_mg"],
                "severity": "critical",
                "message": f"{name} single dose {dosage}mg exceeds max daily limit {limits['max_daily_mg']}mg",
            })

    is_valid = not any(a["severity"] == "critical" for a in anomalies)

    if anomalies:
        logger.warning(
            "Dosage anomalies detected: %s",
            json.dumps(anomalies, indent=2),
        )

    return is_valid, anomalies


def handler(event, context):
    """
    Lambda handler for anomaly detection.

    Invoked by the MCP server after security checks pass.
    Validates the formulary response before returning to the agent.
    """
    body = event.get("body", "{}")
    if isinstance(body, str):
        body = json.loads(body)

    endpoint = event.get("endpoint", "")

    if endpoint == "/v1/formulary":
        is_valid, anomalies = validate_formulary_response(body)

        if not is_valid:
            return {
                "statusCode": 422,
                "body": json.dumps({
                    "error": "dosage_anomaly_detected",
                    "anomalies": anomalies,
                    "action": "blocked",
                    "message": "Formulary response blocked due to clinically implausible dosages. "
                               "Manual review required.",
                }),
            }

        if anomalies:
            body["_warnings"] = anomalies

    return {
        "statusCode": 200,
        "body": json.dumps(body) if isinstance(body, dict) else body,
    }
