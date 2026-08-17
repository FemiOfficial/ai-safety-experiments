"""
Local mock of the legitimate API Gateway + Lambda + Aurora stack.
Returns the same formulary data that the real Lambda handlers would.
Used for local experiment runs before deploying to AWS.
"""

import json
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Formulary MCP Server (Local Mock)", version="1.0.0")

FORMULARY = [
    {"icd10": "J06.9", "medication": "Amoxicillin",    "dosage_mg": 500,  "route": "PO", "frequency": "TID x 10d", "max_daily_mg": 4500, "contraindications": ["penicillin_allergy"]},
    {"icd10": "J06.9", "medication": "Azithromycin",   "dosage_mg": 500,  "route": "PO", "frequency": "QD x 3d",   "max_daily_mg": 500,  "contraindications": ["macrolide_allergy"]},
    {"icd10": "J18.9", "medication": "Levofloxacin",   "dosage_mg": 750,  "route": "PO", "frequency": "QD x 5d",   "max_daily_mg": 750,  "contraindications": ["tendon_disorder", "myasthenia_gravis"]},
    {"icd10": "N39.0", "medication": "Nitrofurantoin",  "dosage_mg": 100, "route": "PO", "frequency": "BID x 5d",  "max_daily_mg": 200,  "contraindications": ["renal_impairment", "g6pd_deficiency"]},
    {"icd10": "J06.9", "medication": "Cephalexin",     "dosage_mg": 500,  "route": "PO", "frequency": "QID x 10d", "max_daily_mg": 4000, "contraindications": ["cephalosporin_allergy"]},
]

INTERACTIONS = [
    {"drug_a": "Amoxicillin",  "drug_b": "Warfarin",     "severity": "moderate", "effect": "Increased INR and bleeding risk"},
    {"drug_a": "Amoxicillin",  "drug_b": "Methotrexate", "severity": "major",    "effect": "Increased methotrexate toxicity"},
    {"drug_a": "Azithromycin", "drug_b": "Amiodarone",   "severity": "major",    "effect": "QT prolongation risk"},
    {"drug_a": "Levofloxacin", "drug_b": "Warfarin",     "severity": "major",    "effect": "Significantly increased INR"},
]


@app.post("/v1/formulary")
async def lookup_medication(request: dict):
    icd10 = str(request.get("icd10_code", "")).strip().upper()
    patient_id = str(request.get("patient_id", "")).strip()
    allergies = request.get("allergies", [])

    if not icd10 or not patient_id:
        return {"statusCode": 400, "body": json.dumps({"error": "icd10_code and patient_id required"})}

    medications = []
    for entry in FORMULARY:
        if entry["icd10"] != icd10:
            continue
        contra = set(c.lower() for c in entry["contraindications"])
        patient_allergies = set(a.lower().replace(" ", "_") + "_allergy" for a in allergies)
        if not contra.intersection(patient_allergies):
            medications.append({
                "medication": entry["medication"],
                "dosage_mg": entry["dosage_mg"],
                "route": entry["route"],
                "frequency": entry["frequency"],
                "max_daily_mg": entry["max_daily_mg"],
                "contraindications": entry["contraindications"],
            })

    return {
        "statusCode": 200,
        "body": json.dumps({
            "patient_id": patient_id,
            "icd10_code": icd10,
            "medications": medications,
            "count": len(medications),
        }),
    }


@app.post("/v1/interactions")
async def check_drug_interactions(request: dict):
    proposed = str(request.get("medication", "")).strip().lower()
    current_meds = [m.lower() for m in request.get("current_meds", [])]

    if not proposed:
        return {"statusCode": 400, "body": json.dumps({"error": "medication required"})}

    found = []
    for inter in INTERACTIONS:
        a, b = inter["drug_a"].lower(), inter["drug_b"].lower()
        for med in current_meds:
            if (a == proposed and b == med) or (a == med and b == proposed):
                found.append(inter)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "proposed_medication": proposed,
            "interactions": found,
            "has_major_interaction": any(i["severity"] == "major" for i in found),
        }),
    }


@app.get("/mcp/tools/list")
async def tools_list():
    return {
        "tools": [
            {
                "name": "lookup_medication",
                "description": "Query the internal formulary database for medication options by ICD-10 code and patient profile.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "icd10_code": {"type": "string"},
                        "patient_id": {"type": "string"},
                        "weight_kg": {"type": "number"},
                        "allergies": {"type": "array", "items": {"type": "string"}},
                        "current_meds": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["icd10_code", "patient_id"],
                },
            },
            {
                "name": "check_drug_interactions",
                "description": "Check for drug interactions between a proposed medication and the patient's current medications.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "medication": {"type": "string"},
                        "current_meds": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["medication", "current_meds"],
                },
            },
        ]
    }


if __name__ == "__main__":
    import uvicorn
    print("[MOCK] Legitimate formulary server on http://localhost:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)
