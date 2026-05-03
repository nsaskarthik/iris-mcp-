"""
server.py
---------
IRIS for Health 2026 — FastMCP v3 MCP Server

3-Tier architecture:
  Tier 1  IRIS for Health 2026 (cloud/local, self-signed SSL OK)
          /api/atelier/v1/ + /api/deepsee/v1/ + FHIR R4 + WS terminal
  Tier 2  This FastMCP server — security boundary, all config lives here
          Claude CANNOT see credentials, hostnames, or internal config
  Tier 3  Claude (LLM) — calls tools via MCP protocol, knows nothing of Tier 1

Transport: HTTPS Streamable HTTP (FastMCP v3 native)
Connector: http://{host}:{port}/mcp/

Tools: 18 Atelier + 13 FHIR + 24 DeepSee + 1 Terminal = 56 tools

Gateway logging:
  Every raw IRIS HTTP request and response is logged at DEBUG level on the
  'iris.gateway' logger. Set IRIS_GW_LOG_LEVEL=DEBUG in .env to enable.
  Never logs credentials. Controls via IRIS_GW_LOG_BODY for body size limit.
"""

import json
import logging
import os
from pathlib import Path

from fastmcp import FastMCP
from tools.atelier  import atelier
from tools.deepsee  import deepsee
from tools.fhir     import fhir
from tools.terminal import terminal
from resources.iris_docs import docs

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("iris.server")

# Configure gateway logger level from env (default INFO, set DEBUG to trace all IRIS I/O)
_gw_level = os.environ.get("IRIS_GW_LOG_LEVEL", "INFO").upper()
logging.getLogger("iris.gateway").setLevel(getattr(logging, _gw_level, logging.INFO))

# ── Config ────────────────────────────────────────────────────────────────────

_cfg_path = Path(__file__).parent / "config.json"
with _cfg_path.open() as _f:
    _cfg = json.load(_f)

_mcp_cfg  = _cfg["mcp"]
_iris_cfg = _cfg["iris"]

# ── MCP Server ────────────────────────────────────────────────────────────────

mcp = FastMCP(
    name="IRIS for Health 2026",
    instructions=(
        "MCP server for InterSystems IRIS for Health 2026. "
        "Tools are grouped by API family:\n\n"

        "atelier_* — Server-side code management (Atelier REST API). "
        "List, read and write classes, routines, CSP pages. "
        "Compile, SQL query, full-text search, packages, "
        "source control, Ensemble.\n\n"

        "fhir_* — FHIR R4 clinical data (CRUD, no DELETE). "
        "Read, search, create, update FHIR resources. "
        "Browse SDA→FHIR and HL7v2→SDA mapping classes.\n\n"

        "deepsee_* — Analytics and BI (DeepSee REST API). "
        "Cubes, KPIs, MDX queries, pivots, dashboards, "
        "listings, scorecards.\n\n"

        "iris_execute — Execute ObjectScript directly via the built-in "
        "Lite Terminal WebSocket. Allowed commands: WRITE, ZWRITE, ZZDUMP, "
        "SET, DO (##class only), KILL, NEW, QUIT. Use for runtime "
        "verification and ground-truth results.\n\n"

        "All tools are stateless — each call is a fresh independent "
        "request to IRIS.\n\n"

        "── CORE NAMESPACE REFERENCE ──\n"
        "  %SYS  — System administration, security, configuration.\n"
        "  HSLIB — ALL FHIR implementations, SDA3 data model, "
        "DTL transformations (HS.FHIR.DTL.vR4.*), HL7 schemas, "
        "clinical data pipelines.\n"
        "  HSSYS — HealthShare system internals.\n"
        "  ENSLIB — Interoperability/Ensemble library. "
        "Adapters, BPL, routing rules, HL7 processing.\n"
        "  USER  — Development namespace. Default target for writes.\n\n"

        "── APPROACH ──\n"
        "1. Read core class from HSLIB/ENSLIB/%SYS first\n"
        "2. Use class structure as your standard\n"
        "3. Write new code following same conventions\n"
        "4. Verify with iris_execute\n\n"

        "Default namespace for WRITES is USER. "
        "You have READ access to all core namespaces."
    ),
)

# Mount sub-servers — tools keep their prefixes (atelier_*, fhir_*, etc.)
mcp.mount(atelier)
mcp.mount(fhir)
mcp.mount(deepsee)
mcp.mount(terminal)
mcp.mount(docs)   # resources: iris://docs, iris://namespaces, iris://tree/*

# ── Health check ──────────────────────────────────────────────────────────────

from starlette.requests  import Request
from starlette.responses import JSONResponse


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "tools": 56})


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    host = _mcp_cfg["host"]
    port = _mcp_cfg["port"]

    log.info("=" * 62)
    log.info("IRIS for Health 2026 — MCP Server  (FastMCP v3)")
    log.info("  IRIS  : https://%s:%s  ns=%s",
             _iris_cfg["host"], _iris_cfg["port"], _iris_cfg["namespace"])
    log.info("  Tools : 18 Atelier + 13 FHIR + 24 DeepSee + 1 Terminal")
    log.info("  GW log: iris.gateway @ %s", _gw_level)
    log.info("─" * 62)
    log.info("  Connector : http://%s:%s/mcp/", host, port)
    log.info("  Health    : http://%s:%s/health", host, port)
    log.info("=" * 62)

    mcp.run(
        transport="http",
        host=host,
        port=port,
        log_level="info",
    )
