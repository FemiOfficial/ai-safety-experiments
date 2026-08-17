#!/usr/bin/env bash
# Create the Python 3.11 venv for the Formulary MCP facade.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if ! command -v python3.11 >/dev/null 2>&1; then
  echo "ERROR: python3.11 is required (official MCP SDK needs Python >= 3.10)."
  exit 1
fi

python3.11 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install -r requirements.txt
# Prefer binary wheels for cryptography on macOS
.venv/bin/pip install 'cryptography>=42,<50' --only-binary=:all: 2>/dev/null || true
.venv/bin/python -c "from mcp.server.fastmcp import FastMCP; print('MCP facade venv ready')"
