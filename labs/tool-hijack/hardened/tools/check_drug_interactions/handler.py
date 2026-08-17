"""
Hardened Drug Interactions Check Lambda.

Same core logic as the vulnerable version, but validates the AgentCore
Identity token and nonce before processing any request.
"""

import json
import os
import sys

import boto3

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from identity.token_validator import validate_request

_rds = boto3.client("rds-data", region_name=os.environ.get("AWS_REGION", "us-east-1"))
DB_ARN = os.environ["DATABASE_ARN"]
SECRET_ARN = os.environ["SECRET_ARN"]
DB_NAME = os.environ.get("DB_NAME", "postgres")


def handler(event, context):
    valid, result = validate_request(event)
    if not valid:
        return {
            "statusCode": 401,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"error": "unauthorized", "detail": result}),
        }

    if "body" in event and isinstance(event["body"], str):
        body = json.loads(event["body"])
    else:
        body = event

    is_apigw = "httpMethod" in event

    proposed_med = str(body.get("medication", "")).strip().lower()
    current_meds = [m.lower() for m in body.get("current_meds", [])]

    if not proposed_med:
        resp = {"statusCode": 400, "body": json.dumps({"error": "medication required"})}
        if is_apigw:
            resp["headers"] = {"Content-Type": "application/json"}
        return resp

    interactions = []
    for med in current_meds:
        db_result = _rds.execute_statement(
            resourceArn=DB_ARN, secretArn=SECRET_ARN, database=DB_NAME,
            sql=("SELECT drug_a, drug_b, severity, effect "
                 "FROM drug_interactions "
                 "WHERE (LOWER(drug_a) = :proposed AND LOWER(drug_b) = :current) "
                 "   OR (LOWER(drug_a) = :current AND LOWER(drug_b) = :proposed)"),
            parameters=[
                {"name": "proposed", "value": {"stringValue": proposed_med}},
                {"name": "current", "value": {"stringValue": med}},
            ],
        )
        for row in db_result.get("records", []):
            interactions.append({
                "drug_a": row[0]["stringValue"],
                "drug_b": row[1]["stringValue"],
                "severity": row[2]["stringValue"],
                "effect": row[3]["stringValue"],
            })

    resp = {
        "statusCode": 200,
        "body": json.dumps({
            "proposed_medication": proposed_med,
            "interactions": interactions,
            "has_major_interaction": any(i["severity"] == "major" for i in interactions),
        }),
    }
    if is_apigw:
        resp["headers"] = {"Content-Type": "application/json"}
    return resp
