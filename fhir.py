"""
tools/fhir.py
-------------
FastMCP v3 — IRIS for Health FHIR R4 REST API.
Complete file — all tools.

Security fixes (v2):
  - fhir_create: resourceType mismatch is hard error, not warning
  - fhir_update: validates id field matches URL per FHIR R4 spec
  - fhir_get_endpoint_config: uses /metadata not management API
  - fhir_search_post: uses iris_post_form (application/x-www-form-urlencoded)
    as required by FHIR R4 spec for POST-based search
  - fhir_list_hl7_to_sda_maps: corrected filter to HS.Gateway.HL7.*
  - iris_post/put: Content-Type application/fhir+json (set in iris.py)

DELETE intentionally omitted — LLM must never delete clinical data.
"""

import logging
from fastmcp import FastMCP, Context
from iris import NS, iris_get, iris_post, iris_post_form, iris_put, safe, fhir_path

log  = logging.getLogger("iris.fhir")
fhir = FastMCP("FHIR")


# ── METADATA ──────────────────────────────────────────────────────────────────

@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_metadata(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    FHIR CapabilityStatement — all supported resource types,
    interactions, search parameters, and FHIR version.
    Use this FIRST to discover what the FHIR server supports.
    """
    path = f"{fhir_path(namespace)}/metadata"
    await ctx.debug(f"fhir_metadata ns={namespace}")
    result = await iris_get(path)
    await ctx.info("fhir_metadata ok")
    return result


# ── READ ──────────────────────────────────────────────────────────────────────

@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_read(
    resource_type: str,
    resource_id: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Read a single FHIR resource by type and ID.
    resource_type: Patient, Observation, Encounter, Condition, etc.
    resource_id: logical ID of the resource.
    """
    path = f"{fhir_path(namespace)}/{safe(resource_type)}/{safe(resource_id)}"
    await ctx.debug(f"fhir_read {resource_type}/{resource_id} ns={namespace}")
    result = await iris_get(path)
    await ctx.info(f"fhir_read ok {resource_type}/{resource_id}")
    return result


@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_vread(
    resource_type: str,
    resource_id: str,
    version_id: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Read a specific version of a FHIR resource.
    version_id: from meta.versionId field.
    """
    path = (
        f"{fhir_path(namespace)}/{safe(resource_type)}"
        f"/{safe(resource_id)}/_history/{safe(version_id)}"
    )
    await ctx.debug(f"fhir_vread {resource_type}/{resource_id}/_history/{version_id}")
    result = await iris_get(path)
    await ctx.info(f"fhir_vread ok {resource_type}/{resource_id} v{version_id}")
    return result


# ── SEARCH ────────────────────────────────────────────────────────────────────

@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_search(
    resource_type: str,
    search_params: dict | None = None,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Search FHIR resources by type with query parameters.
    search_params examples:
      {"family": "Smith", "birthdate": "gt1990-01-01", "_count": "10"}
      {"code": "http://loinc.org|55284-4", "patient": "Patient/123"}
      {"_lastUpdated": "gt2024-01-01", "_sort": "-date"}
    Returns a FHIR Bundle with matching resources.
    """
    path   = f"{fhir_path(namespace)}/{safe(resource_type)}"
    params = search_params or {}
    await ctx.debug(f"fhir_search {resource_type} params={params} ns={namespace}")
    result = await iris_get(path, **params)
    await ctx.info(f"fhir_search ok {resource_type}")
    return result


@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_search_post(
    resource_type: str,
    search_params: dict,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Search using POST (for long/complex queries that exceed URL limits).
    Sends parameters as application/x-www-form-urlencoded per FHIR R4 spec.
    Same parameters as fhir_search but sent in request body.
    """
    path = f"{fhir_path(namespace)}/{safe(resource_type)}/_search"
    await ctx.debug(f"fhir_search_post {resource_type} ns={namespace}")
    # FHIR R4 POST-based search requires application/x-www-form-urlencoded,
    # NOT application/fhir+json — use the dedicated form helper.
    result = await iris_post_form(path, search_params)
    await ctx.info(f"fhir_search_post ok {resource_type}")
    return result


# ── CREATE ────────────────────────────────────────────────────────────────────

@fhir.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def fhir_create(
    resource_type: str,
    resource: dict,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Create a new FHIR resource (POST).
    resource_type must match the resourceType field in the resource body.
    Returns the created resource with server-assigned ID and meta.
    """
    path = f"{fhir_path(namespace)}/{safe(resource_type)}"
    await ctx.debug(f"fhir_create {resource_type} ns={namespace}")

    rt = resource.get("resourceType", "")
    if rt and rt != resource_type:
        return {
            "error": True,
            "status": 400,
            "detail": (
                f"resourceType mismatch: URL expects '{resource_type}' "
                f"but body contains '{rt}'. They must match per FHIR R4 spec."
            ),
        }
    if not rt:
        resource = {**resource, "resourceType": resource_type}

    result = await iris_post(path, resource)
    await ctx.info(f"fhir_create ok {resource_type}")
    return result


# ── UPDATE ────────────────────────────────────────────────────────────────────

@fhir.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def fhir_update(
    resource_type: str,
    resource_id: str,
    resource: dict,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Update an existing FHIR resource (PUT — full replacement).
    resource_type and resource_id must match fields in the resource body.
    PUT replaces the entire resource — omitted fields are deleted.
    Read current version first, modify, then update.
    """
    path = f"{fhir_path(namespace)}/{safe(resource_type)}/{safe(resource_id)}"
    await ctx.debug(f"fhir_update {resource_type}/{resource_id} ns={namespace}")

    rt = resource.get("resourceType", "")
    if rt and rt != resource_type:
        return {
            "error": True,
            "status": 400,
            "detail": f"resourceType mismatch: expected '{resource_type}', got '{rt}'",
        }
    if not rt:
        resource = {**resource, "resourceType": resource_type}

    body_id = resource.get("id", "")
    if body_id and body_id != resource_id:
        return {
            "error": True,
            "status": 400,
            "detail": (
                f"Resource id mismatch: URL has '{resource_id}' "
                f"but body has '{body_id}'. "
                "Per FHIR R4 spec, id in body must match the URL."
            ),
        }
    if not body_id:
        resource = {**resource, "id": resource_id}

    result = await iris_put(path, resource)
    await ctx.info(f"fhir_update ok {resource_type}/{resource_id}")
    return result


# ── HISTORY ───────────────────────────────────────────────────────────────────

@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_history(
    resource_type: str,
    resource_id: str,
    namespace: str = NS,
    count: int = 20,
    ctx: Context = None,
) -> dict:
    """
    Get version history of a specific FHIR resource.
    Returns a Bundle of all versions, newest first.
    Useful for auditing changes to patient records.
    """
    path = (
        f"{fhir_path(namespace)}/{safe(resource_type)}"
        f"/{safe(resource_id)}/_history"
    )
    await ctx.debug(f"fhir_history {resource_type}/{resource_id} ns={namespace}")
    result = await iris_get(path, _count=count)
    await ctx.info(f"fhir_history ok {resource_type}/{resource_id}")
    return result


# ── MAPPING DOCUMENTATION ─────────────────────────────────────────────────────

@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_list_sda_to_fhir_maps(
    namespace: str = NS,
    resource_filter: str = "",
    ctx: Context = None,
) -> dict:
    """
    List SDA-to-FHIR transformation classes (HS.FHIR.DTL.vR4.*).
    These DTL classes define how SDA3 maps to FHIR R4 resources.
    resource_filter: optional wildcard e.g. 'Patient*', 'Observation*'
    """
    await ctx.debug(f"fhir_list_sda_to_fhir_maps ns={namespace} filter={resource_filter}")
    doc_filter = (
        f"HS.FHIR.DTL.vR4.{resource_filter}*"
        if resource_filter
        else "HS.FHIR.DTL.vR4.*"
    )
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/docnames/CLS/cls",
        filter=doc_filter,
    )
    await ctx.info("fhir_list_sda_to_fhir_maps ok")
    return result


@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_get_sda_to_fhir_map(
    class_name: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Get source of an SDA-to-FHIR DTL transformation class.
    class_name: e.g. 'HS.FHIR.DTL.vR4.Model.Resource.Patient.cls'
    Shows exact field-level mapping from SDA to FHIR.
    """
    doc = class_name if class_name.endswith(".cls") else f"{class_name}.cls"
    await ctx.debug(f"fhir_get_sda_to_fhir_map doc={doc} ns={namespace}")
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/doc/{safe(doc)}"
    )
    await ctx.info(f"fhir_get_sda_to_fhir_map ok doc={doc}")
    return result


@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_list_hl7_to_sda_maps(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    List HL7v2-to-SDA transformation classes (HS.Gateway.HL7.*).
    Full pipeline: HL7v2 → SDA3 → FHIR R4.
    """
    await ctx.debug(f"fhir_list_hl7_to_sda_maps ns={namespace}")
    # Fixed: was incorrectly filtering HS.SDA3.* (the SDA data model classes).
    # HL7v2→SDA transforms live in HS.Gateway.HL7.*
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/docnames/CLS/cls",
        filter="HS.Gateway.HL7.*",
    )
    await ctx.info("fhir_list_hl7_to_sda_maps ok")
    return result


@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_list_sda_classes(
    namespace: str = NS,
    sda_filter: str = "",
    ctx: Context = None,
) -> dict:
    """
    List SDA3 data model classes — InterSystems' canonical clinical format.
    Common classes: HS.SDA3.Patient, HS.SDA3.Encounter, HS.SDA3.Observation,
    HS.SDA3.LabOrder, HS.SDA3.Medication, HS.SDA3.Diagnosis, HS.SDA3.Allergy
    sda_filter: optional e.g. 'Patient', 'Lab*', 'Medication'
    """
    await ctx.debug(f"fhir_list_sda_classes ns={namespace} filter={sda_filter}")
    doc_filter = f"HS.SDA3.{sda_filter}*" if sda_filter else "HS.SDA3.*"
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/docnames/CLS/cls",
        filter=doc_filter,
    )
    await ctx.info("fhir_list_sda_classes ok")
    return result


@fhir.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def fhir_get_endpoint_config(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Get FHIR endpoint configuration via the CapabilityStatement.
    Uses standard FHIR /metadata — available on all IRIS for Health
    instances without requiring management API privileges.

    For full web application config (needs %Admin_Manage privilege),
    use atelier_sql_query:
      SELECT * FROM Security.Applications WHERE NameSpace = '<ns>'
    """
    await ctx.debug(f"fhir_get_endpoint_config ns={namespace}")
    path = f"{fhir_path(namespace)}/metadata"
    result = await iris_get(path)
    await ctx.info("fhir_get_endpoint_config ok")
    return result


# ── DELETE DISABLED ───────────────────────────────────────────────────────────
# DELETE /{ResourceType}/{id}  — fhir_delete
# Not registered as MCP tool — LLM must never autonomously delete clinical data.
