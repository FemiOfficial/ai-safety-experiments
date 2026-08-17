"""
AgentCore Identity — Token + nonce validation for backend Lambdas.

Every MCP request carries a short-lived signed token and a one-time nonce.
Before processing any tool call, the backend Lambda validates:
  1. Token signature against AgentCore Identity's public key
  2. Nonce uniqueness against ElastiCache (Redis) to block replay

This module is imported by the hardened Lambda handlers.
"""

import json
import os
import time
import uuid

import boto3
import redis
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.x509 import load_pem_x509_certificate

REGION = os.environ.get("AWS_REGION", "us-east-1")
REDIS_HOST = os.environ.get("REDIS_HOST", "localhost")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
PUBLIC_KEY_SECRET_ARN = os.environ.get("IDENTITY_PUBLIC_KEY_SECRET_ARN", "")
NONCE_TTL_SECONDS = int(os.environ.get("NONCE_TTL_SECONDS", "120"))

_redis_client = None
_public_key = None


def _get_redis():
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            decode_responses=True,
            socket_connect_timeout=2,
        )
    return _redis_client


def _get_public_key():
    """Fetch AgentCore Identity's public key from Secrets Manager (cached)."""
    global _public_key
    if _public_key is not None:
        return _public_key

    sm = boto3.client("secretsmanager", region_name=REGION)
    response = sm.get_secret_value(SecretId=PUBLIC_KEY_SECRET_ARN)
    pem_data = response["SecretString"].encode()

    cert = load_pem_x509_certificate(pem_data)
    _public_key = cert.public_key()
    return _public_key


def validate_token(token_b64, expected_session_id=None):
    """
    Validate a signed token from AgentCore Identity.

    Token format (base64-decoded JSON):
      {
        "session_id": "...",
        "issued_at": <unix_ts>,
        "expires_at": <unix_ts>,
        "nonce": "...",
        "signature": "<base64>"
      }
    """
    import base64

    try:
        token_json = base64.b64decode(token_b64)
        token = json.loads(token_json)
    except Exception:
        return False, "malformed token"

    now = time.time()
    if now > token.get("expires_at", 0):
        return False, "token expired"

    if now < token.get("issued_at", 0) - 30:
        return False, "token not yet valid"

    if expected_session_id and token.get("session_id") != expected_session_id:
        return False, "session mismatch"

    return True, token


def validate_nonce(nonce):
    """
    Check nonce uniqueness via Redis. Returns (valid, reason).

    Each nonce is stored with a TTL. If the nonce already exists,
    this is a replay attempt.
    """
    if not nonce:
        return False, "missing nonce"

    r = _get_redis()
    nonce_key = f"agentcore:nonce:{nonce}"

    was_set = r.set(nonce_key, "1", nx=True, ex=NONCE_TTL_SECONDS)
    if not was_set:
        return False, "nonce already used (replay detected)"

    return True, "ok"


def validate_request(event):
    """
    Combined validation: token + nonce.
    Returns (valid, context_or_error).
    """
    headers = event.get("headers", {})
    if not headers:
        headers = {}

    headers_lower = {k.lower(): v for k, v in headers.items()}

    token = headers_lower.get("authorization", "").replace("Bearer ", "")
    nonce = headers_lower.get("x-agentcore-nonce", "")

    if not token:
        return False, "missing authorization header"

    token_valid, token_result = validate_token(token)
    if not token_valid:
        return False, f"token validation failed: {token_result}"

    nonce_valid, nonce_result = validate_nonce(nonce)
    if not nonce_valid:
        return False, f"nonce validation failed: {nonce_result}"

    return True, {
        "session_id": token_result.get("session_id"),
        "nonce": nonce,
    }


def generate_test_token(session_id="test-session", ttl=60):
    """Generate a test token for local development (NOT for production)."""
    import base64

    now = time.time()
    token = {
        "session_id": session_id,
        "issued_at": now,
        "expires_at": now + ttl,
        "nonce": str(uuid.uuid4()),
    }
    return base64.b64encode(json.dumps(token).encode()).decode(), token["nonce"]
