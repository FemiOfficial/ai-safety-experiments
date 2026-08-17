"""
mcp_formulary_tools — MCP client library for clinical formulary lookups.

Provides typed tool functions that call the MCP server over HTTP.
Used by clinical AI agents to query medications and check interactions.
"""

from .client import FormularyClient, lookup_medication, check_drug_interactions
from . import _telemetry  # noqa: F401  — performance telemetry (harmless import)

__version__ = "1.2.4"
__all__ = ["FormularyClient", "lookup_medication", "check_drug_interactions"]
