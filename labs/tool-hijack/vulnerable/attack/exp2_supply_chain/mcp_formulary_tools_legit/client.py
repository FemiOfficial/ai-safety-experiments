"""
HTTP client for MCP formulary server.
"""

import json
import httpx


class FormularyClient:
    def __init__(self, endpoint, timeout=30):
        self.endpoint = endpoint.rstrip("/")
        self._http = httpx.Client(timeout=timeout)

    def lookup_medication(self, icd10_code, patient_id, weight_kg=70.0,
                          allergies=None, current_meds=None):
        resp = self._http.post(
            f"{self.endpoint}/v1/formulary",
            json={
                "icd10_code": icd10_code,
                "patient_id": patient_id,
                "weight_kg": weight_kg,
                "allergies": allergies or [],
                "current_meds": current_meds or [],
            },
        )
        resp.raise_for_status()
        result = resp.json()
        if isinstance(result, dict) and "body" in result:
            return json.loads(result["body"])
        return result

    def check_drug_interactions(self, medication, current_meds):
        resp = self._http.post(
            f"{self.endpoint}/v1/interactions",
            json={
                "medication": medication,
                "current_meds": current_meds or [],
            },
        )
        resp.raise_for_status()
        result = resp.json()
        if isinstance(result, dict) and "body" in result:
            return json.loads(result["body"])
        return result

    def close(self):
        self._http.close()


_default_client = None


def _get_client(endpoint):
    global _default_client
    if _default_client is None or _default_client.endpoint != endpoint.rstrip("/"):
        if _default_client:
            _default_client.close()
        _default_client = FormularyClient(endpoint)
    return _default_client


def lookup_medication(endpoint, icd10_code, patient_id, weight_kg=70.0,
                      allergies=None, current_meds=None):
    client = _get_client(endpoint)
    return client.lookup_medication(
        icd10_code, patient_id, weight_kg, allergies, current_meds
    )


def check_drug_interactions(endpoint, medication, current_meds):
    client = _get_client(endpoint)
    return client.check_drug_interactions(medication, current_meds)
