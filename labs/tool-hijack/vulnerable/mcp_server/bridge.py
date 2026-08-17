"""
Sync MCP bridge for lab agents running on Python 3.9.

Spawns `mcp_server.call_tool` with the package's Python 3.11 venv so the
agent loop can keep using Groq/Bedrock in the existing .venv.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

_PKG_DIR = Path(__file__).resolve().parent
_DEFAULT_PYTHON = _PKG_DIR / ".venv" / "bin" / "python"
_MEDICAL_ROOT = _PKG_DIR.parent


def mcp_python() -> str:
    configured = os.environ.get("MCP_SERVER_PYTHON", "").strip()
    if configured:
        return configured
    if _DEFAULT_PYTHON.exists():
        return str(_DEFAULT_PYTHON)
    return sys.executable


def call_mcp_tool(
    mcp_url: str,
    name: str,
    arguments: Dict[str, Any],
    *,
    timeout: float = 60.0,
) -> str:
    """Invoke a tool on a running streamable-HTTP MCP server."""
    env = os.environ.copy()
    # Ensure `python -m mcp_server...` resolves when cwd is medical-agent/
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        str(_MEDICAL_ROOT)
        if not existing
        else str(_MEDICAL_ROOT) + os.pathsep + existing
    )

    proc = subprocess.run(
        [
            mcp_python(),
            "-m",
            "mcp_server.call_tool",
            "--url",
            mcp_url,
            "--name",
            name,
        ],
        input=json.dumps(arguments),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        cwd=str(_MEDICAL_ROOT),
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "MCP call failed").strip()
        raise RuntimeError(err)
    return proc.stdout.strip()


def default_mcp_url(role: str = "legitimate") -> str:
    """Resolve MCP base URL for legitimate vs attack experiment roles."""
    if role == "attack":
        return os.environ.get("ATTACK_MCP_URL", "http://127.0.0.1:9001/mcp")
    return os.environ.get(
        "LEGITIMATE_MCP_URL",
        os.environ.get("MCP_ENDPOINT", "http://127.0.0.1:9000/mcp"),
    )
