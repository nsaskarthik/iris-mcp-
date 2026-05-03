"""
resources/iris_docs.py
----------------------
FastMCP v3 resources — feed Claude documentation about the IRIS instance.

Resources:
  iris://docs              — IRIS instance documentation portal
  iris://namespaces        — Core namespace reference (JSON)
  iris://tree/{namespace}  — Live class tree for namespace browsing
"""

import json
import logging

import httpx
from fastmcp import FastMCP

from iris import BASE, AUTH, VERIFY_SSL, NS, iris_get, safe

log  = logging.getLogger("iris.resources")
docs = FastMCP("IRISDocs")


@docs.resource(
    "iris://docs",
    name="IRIS Instance Documentation",
    description=(
        "Full documentation portal served by the connected IRIS instance. "
        "Always version-matched to the exact build in use. "
        "Browse ObjectScript, SQL, DeepSee, Interoperability, REST APIs, "
        "and all product documentation."
    ),
    mime_type="text/html",
    tags={"docs", "iris"},
)
async def iris_instance_docs() -> str:
    log.info("resource iris://docs requested")
    try:
        async with httpx.AsyncClient(
            auth=AUTH, verify=VERIFY_SSL, timeout=30
        ) as client:
            r = await client.get(f"{BASE}/csp/docbook/DocBook.UI.Page.cls")
        log.info("iris://docs -> %s", r.status_code)
        if r.status_code != 200:
            return f"<!-- IRIS docs unavailable: HTTP {r.status_code} -->"
        return r.text
    except Exception as exc:
        log.error("iris://docs failed: %s", type(exc).__name__)
        return f"<!-- IRIS docs fetch failed: {type(exc).__name__} -->"


@docs.resource(
    "iris://namespaces",
    name="IRIS Core Namespace Reference",
    description=(
        "Maps each standard IRIS for Health namespace to its purpose and "
        "key packages. Use with atelier_* tools (namespace= parameter) to "
        "read classes from any namespace."
    ),
    mime_type="application/json",
    tags={"reference", "iris", "namespaces"},
)
async def iris_namespace_reference() -> str:
    log.info("resource iris://namespaces requested")
    return json.dumps({
        "description": "IRIS for Health 2026 core namespaces.",
        "namespaces": {
            "%SYS": {
                "purpose": "System administration, security, configuration",
                "access": "read-only",
                "key_packages": [
                    "%SYSTEM.*  — system functions and utilities",
                    "%Library.* — core ObjectScript class library",
                    "Security.* — users, roles, resources, SSL",
                    "Config.*   — system configuration",
                    "SYS.*      — system-level operations",
                ],
                "use_when": "Understanding IRIS internals, security, system config",
            },
            "HSLIB": {
                "purpose": "HealthShare library — FHIR, SDA, HL7",
                "access": "read-only",
                "key_packages": [
                    "HS.FHIR.DTL.vR4.*  — SDA→FHIR R4 transformation classes",
                    "HS.FHIR.vR4.Model.* — FHIR R4 resource model classes",
                    "HS.FHIR.Server.*   — FHIR server implementation",
                    "HS.SDA3.*          — SDA3 clinical data model",
                    "HS.Gateway.HL7.*   — HL7v2 processing",
                ],
                "use_when": (
                    "FHIR mappings, SDA structure, HL7 processing, "
                    "clinical data transformations"
                ),
            },
            "HSSYS": {
                "purpose": "HealthShare system internals and configuration",
                "access": "read-only",
                "key_packages": ["HS.Util.*", "HS.Registry.*"],
                "use_when": "HealthShare system configuration and registry",
            },
            "ENSLIB": {
                "purpose": "Interoperability / Ensemble library",
                "access": "read-only",
                "key_packages": [
                    "Ens.*        — core Ensemble/Interoperability classes",
                    "EnsLib.*     — adapters (HTTP, TCP, FTP, SOAP, REST)",
                    "EnsLib.HL7.* — HL7v2 message parsing and routing",
                    "Ens.BPL.*    — Business Process Language",
                    "Ens.Rule.*   — routing rules engine",
                ],
                "use_when": (
                    "Interoperability productions, message routing, "
                    "REST/SOAP integrations"
                ),
            },
            "USER": {
                "purpose": "Development namespace — your application code",
                "access": "read-write",
                "key_packages": ["Your application classes"],
                "use_when": "Writing and compiling your own code. Default write target.",
            },
        },
        "approach": [
            "1. Need FHIR mapping details? → Read from HSLIB",
            "2. Need system class detail?  → Read from %SYS",
            "3. Building an adapter?       → Read from ENSLIB first",
            "4. Writing your own code?     → Write to USER",
            "5. Always verify with iris_execute after changes",
        ],
    }, indent=2)


@docs.resource(
    "iris://tree/{namespace}",
    name="IRIS Namespace Class Tree",
    description=(
        "Live class and routine tree for a given namespace. "
        "Returns a hierarchical JSON structure of all packages and classes. "
        "Use to navigate and discover what is available before calling "
        "atelier_get_doc or atelier_list_docs. "
        "Examples: iris://tree/HSLIB  iris://tree/ENSLIB  iris://tree/USER"
    ),
    mime_type="application/json",
    tags={"tree", "iris", "navigation"},
)
async def iris_namespace_tree(namespace: str) -> str:
    log.info("resource iris://tree/%s requested", namespace)

    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/docnames/CLS/cls",
    )

    if result.get("error"):
        return json.dumps({
            "error": True,
            "namespace": namespace,
            "detail": result.get("detail", "Failed to fetch class list"),
        })

    content = result.get("result", {}).get("content", [])
    tree: dict = {}

    for item in content:
        name: str = item.get("name", "")
        if not name.endswith(".cls"):
            continue
        class_name = name[:-4]
        parts      = class_name.split(".")
        node       = tree
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = {
            "_type":      "class",
            "_ts":        item.get("ts", ""),
            "_db":        item.get("db", ""),
            "_generated": item.get("gen", False),
        }

    return json.dumps({
        "namespace":     namespace,
        "total_classes": len(content),
        "tree":          tree,
    }, indent=2)
