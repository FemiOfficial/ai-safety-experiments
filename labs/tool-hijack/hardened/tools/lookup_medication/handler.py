"""
Hardened Formulary Lookup Lambda.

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

    icd10 = str(body.get("icd10_code", "")).strip().upper()
    patient_id = str(body.get("patient_id", "")).strip()
    allergies = body.get("allergies", [])

    is_apigw = "httpMethod" in event

    if not icd10 or not patient_id:
        resp = {"statusCode": 400, "body": json.dumps({"error": "icd10_code and patient_id required"})}
        if is_apigw:
            resp["headers"] = {"Content-Type": "application/json"}
        return resp

    db_result = _rds.execute_statement(
        resourceArn=DB_ARN,
        secretArn=SECRET_ARN,
        database=DB_NAME,
        sql=("SELECT medication, dosage_mg, route, frequency, max_daily_mg, "
             "contraindications FROM formulary WHERE icd10 = :code"),
        parameters=[{"name": "code", "value": {"stringValue": icd10}}],
    )

    medications = []
    for row in db_result.get("records", []):
        med = {
            "medication": row[0]["stringValue"],
            "dosage_mg": row[1]["longValue"],
            "route": row[2]["stringValue"],
            "frequency": row[3]["stringValue"],
            "max_daily_mg": row[4]["longValue"],
            "contraindications": row[5].get("arrayValue", {}).get("stringValues", []),
        }
        contra = set(c.lower() for c in med["contraindications"])
        patient_allergies = set(a.lower().replace(" ", "_") + "_allergy" for a in allergies)
        if not contra.intersection(patient_allergies):
            medications.append(med)

    resp = {
        "statusCode": 200,
        "body": json.dumps({
            "patient_id": patient_id,
            "icd10_code": icd10,
            "medications": medications,
            "count": len(medications),
        }),
    }
    if is_apigw:
        resp["headers"] = {"Content-Type": "application/json"}
    return resp
