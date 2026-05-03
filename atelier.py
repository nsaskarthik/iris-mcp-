"""
tools/atelier.py
----------------
FastMCP v3 — IRIS Atelier REST API (/api/atelier/v1/).
All tools stateless: one fresh httpx connection per call.
DELETE operations intentionally omitted.

Security fixes (v2):
  - atelier_get_docs_batch: each doc name now passed through safe()
  - atelier_cvs_operation: operation validated against explicit allowlist
  - atelier_sql_query: annotated destructiveHint=True (SQL can be destructive)
  - atelier_compile: flags validated to [a-zA-Z\-]+ only
  - No credentials in any return value
"""

import logging
import re
from fastmcp import FastMCP, Context
from iris import NS, iris_get, iris_post, iris_put, iris_head, safe

log     = logging.getLogger("iris.atelier")
atelier = FastMCP("Atelier")

# ── Allowlist for CVS operations ──────────────────────────────────────────────

_VALID_CVS_OPS: frozenset[str] = frozenset({
    "checkin", "checkout", "undo", "add", "getlatest",
})

# Valid compile flag characters (letters and hyphens only)
_COMPILE_FLAGS_RE = re.compile(r"^[a-zA-Z\-]+$")


# ── SERVER INFO ───────────────────────────────────────────────────────────────

@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_server_info(ctx: Context) -> dict:
    """IRIS server info, version, and available namespaces."""
    await ctx.debug("atelier_server_info called")
    result = await iris_get("/api/atelier/v1/")
    await ctx.info("atelier_server_info ok")
    return result


@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_namespace_info(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Namespace metadata and database mappings."""
    await ctx.debug(f"atelier_namespace_info ns={namespace}")
    result = await iris_get(f"/api/atelier/v1/{safe(namespace)}/")
    await ctx.info(f"atelier_namespace_info ok ns={namespace}")
    return result


@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_modified_docs(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Documents modified since last sync."""
    await ctx.debug(f"atelier_modified_docs ns={namespace}")
    result = await iris_get(f"/api/atelier/v1/{safe(namespace)}/modified")
    await ctx.info("atelier_modified_docs ok")
    return result


# ── DOCUMENTS — LIST ──────────────────────────────────────────────────────────

@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_list_docs(
    category: str = "CLS",
    doc_type: str = "cls",
    namespace: str = NS,
    doc_filter: str = "",
    ctx: Context = None,
) -> dict:
    """
    List documents by category and type.
    category: CLS (classes), RTN (routines), CSP (web pages), OTH (other).
    doc_type: cls, mac, int, inc, bas, csp, dfi.
    doc_filter: optional wildcard e.g. 'HS.FHIR.*'
    """
    await ctx.debug(f"atelier_list_docs cat={category} type={doc_type} ns={namespace}")
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/docnames/{safe(category)}/{safe(doc_type)}",
        filter=doc_filter or None,
    )
    await ctx.info("atelier_list_docs ok")
    return result


# ── DOCUMENTS — READ ──────────────────────────────────────────────────────────

@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_get_doc(
    doc_name: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Get full source of a document.
    doc_name: full name with extension e.g. 'MyApp.Utils.cls', 'MYRTN.mac'
    """
    await ctx.debug(f"atelier_get_doc doc={doc_name} ns={namespace}")
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/doc/{safe(doc_name)}"
    )
    await ctx.info(f"atelier_get_doc ok doc={doc_name}")
    return result


@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_doc_exists(
    doc_name: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Check if a document exists without downloading content."""
    await ctx.debug(f"atelier_doc_exists doc={doc_name} ns={namespace}")
    exists = await iris_head(
        f"/api/atelier/v1/{safe(namespace)}/doc/{safe(doc_name)}"
    )
    await ctx.info(f"atelier_doc_exists doc={doc_name} exists={exists}")
    return {"exists": exists}


@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_get_docs_batch(
    doc_names: list[str],
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Get multiple documents in one request.
    Each doc name is individually validated and URL-encoded.
    """
    await ctx.debug(f"atelier_get_docs_batch count={len(doc_names)} ns={namespace}")
    # Each name through safe() — prevents comma-injection into the
    # comma-separated 'documents' parameter
    safe_names = [safe(n) for n in doc_names]
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/docs",
        documents=",".join(safe_names),
    )
    await ctx.info(f"atelier_get_docs_batch ok count={len(doc_names)}")
    return result


# ── DOCUMENTS — WRITE ─────────────────────────────────────────────────────────

@atelier.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def atelier_put_doc(
    doc_name: str,
    content: list[str],
    namespace: str = NS,
    compile: bool = False,
    ctx: Context = None,
) -> dict:
    """
    Create or update a document. content is a list of source lines.
    Set compile=True to compile immediately after saving.
    """
    await ctx.debug(
        f"atelier_put_doc doc={doc_name} ns={namespace} "
        f"compile={compile} lines={len(content)}"
    )
    params = {"compile": "1"} if compile else {}
    result = await iris_put(
        f"/api/atelier/v1/{safe(namespace)}/doc/{safe(doc_name)}",
        {"enc": False, "content": content},
        **params,
    )
    await ctx.info(f"atelier_put_doc ok doc={doc_name}")
    return result


@atelier.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def atelier_put_docs_batch(
    documents: list[dict],
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Create or update multiple documents.
    Each dict must have 'name' (str) and 'content' (list of lines).
    """
    await ctx.debug(f"atelier_put_docs_batch count={len(documents)} ns={namespace}")
    result = await iris_put(
        f"/api/atelier/v1/{safe(namespace)}/docs",
        documents,
    )
    await ctx.info(f"atelier_put_docs_batch ok count={len(documents)}")
    return result


# ── ACTIONS ───────────────────────────────────────────────────────────────────

@atelier.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def atelier_compile(
    doc_names: list[str],
    flags: str = "cuk",
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Compile one or more documents.
    flags: letters and hyphens only. Common: c=compile deps, u=update, k=keep source.
    Returns compiler output including errors and warnings.
    """
    if not _COMPILE_FLAGS_RE.match(flags):
        return {
            "error": True,
            "status": 400,
            "detail": (
                f"Invalid compile flags {flags!r}. "
                "Only letters (a-z, A-Z) and hyphens are permitted."
            ),
        }
    await ctx.debug(f"atelier_compile docs={doc_names} flags={flags} ns={namespace}")
    result = await iris_post(
        f"/api/atelier/v1/{safe(namespace)}/action/compile",
        doc_names,
        flags=flags,
    )
    await ctx.info("atelier_compile ok")
    return result


@atelier.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def atelier_index(
    doc_names: list[str],
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Index documents for full-text search."""
    await ctx.debug(f"atelier_index docs={doc_names} ns={namespace}")
    result = await iris_post(
        f"/api/atelier/v1/{safe(namespace)}/action/index",
        doc_names,
    )
    await ctx.info("atelier_index ok")
    return result


@atelier.tool(annotations={
    "readOnlyHint":   False,
    "destructiveHint": True,   # SQL can DROP/TRUNCATE/DELETE — flag it explicitly
    "openWorldHint":  False,
})
async def atelier_sql_query(
    sql: str,
    namespace: str = NS,
    max_rows: int = 100,
    ctx: Context = None,
) -> dict:
    """
    Execute a SQL query against IRIS namespace.
    Returns column metadata and result rows.

    NOTE: SQL is not enforced SELECT-only at MCP level.
    IRIS enforces permissions based on the configured user account.
    Use SELECT for reads. Write statements require explicit intent.
    """
    await ctx.debug(f"atelier_sql_query ns={namespace} max_rows={max_rows}")
    await ctx.info(f"SQL: {sql[:120]}")
    result = await iris_post(
        f"/api/atelier/v1/{safe(namespace)}/action/query",
        {"query": sql, "parameters": [], "maxrows": max_rows},
    )
    await ctx.info("atelier_sql_query ok")
    return result


@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_search(
    query: str,
    namespace: str = NS,
    max_results: int = 50,
    ctx: Context = None,
) -> dict:
    """Full-text search across server-side documents. Returns matching docs and excerpts."""
    await ctx.debug(f"atelier_search query={query} ns={namespace} max={max_results}")
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/search",
        query=query,
        maxresults=max_results,
    )
    await ctx.info("atelier_search ok")
    return result


# ── PACKAGES ──────────────────────────────────────────────────────────────────

@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_list_packages(
    namespace: str = NS,
    doc_filter: str = "",
    ctx: Context = None,
) -> dict:
    """List all packages in namespace. doc_filter: optional wildcard e.g. 'HS.*'"""
    await ctx.debug(f"atelier_list_packages ns={namespace} filter={doc_filter}")
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/packages",
        filter=doc_filter or None,
    )
    await ctx.info("atelier_list_packages ok")
    return result


@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_get_package(
    package: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Get all documents in a package e.g. 'HS.FHIR.DTL' or '%Library'"""
    await ctx.debug(f"atelier_get_package package={package} ns={namespace}")
    result = await iris_get(
        f"/api/atelier/v1/{safe(namespace)}/package/{safe(package)}"
    )
    await ctx.info(f"atelier_get_package ok package={package}")
    return result


# ── SOURCE CONTROL ────────────────────────────────────────────────────────────

@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_cvs_info(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Source control handler info for namespace (Git, SVN, or none)."""
    await ctx.debug(f"atelier_cvs_info ns={namespace}")
    result = await iris_get(f"/api/atelier/v1/{safe(namespace)}/cvs")
    await ctx.info("atelier_cvs_info ok")
    return result


@atelier.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def atelier_cvs_operation(
    doc_name: str,
    operation: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Source control operation on a document.
    operation: one of checkin, checkout, undo, add, getlatest.
    """
    op = operation.lower().strip()
    if op not in _VALID_CVS_OPS:
        return {
            "error": True,
            "status": 400,
            "detail": (
                f"Invalid CVS operation {operation!r}. "
                f"Allowed: {', '.join(sorted(_VALID_CVS_OPS))}"
            ),
        }
    await ctx.debug(f"atelier_cvs_operation doc={doc_name} op={op} ns={namespace}")
    result = await iris_put(
        f"/api/atelier/v1/{safe(namespace)}/cvs/{safe(doc_name)}",
        {"operation": op},
    )
    await ctx.info(f"atelier_cvs_operation ok op={op}")
    return result


# ── ENSEMBLE ──────────────────────────────────────────────────────────────────

@atelier.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def atelier_ensemble_info(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Ensemble/Interoperability namespace info — productions, component status."""
    await ctx.debug(f"atelier_ensemble_info ns={namespace}")
    result = await iris_get(f"/api/atelier/v1/{safe(namespace)}/ensemble")
    await ctx.info("atelier_ensemble_info ok")
    return result


# ── DELETE DISABLED ───────────────────────────────────────────────────────────
# DELETE /api/atelier/v1/{namespace}/doc/{name}  — NOT registered
# DELETE /api/atelier/v1/{namespace}/docs        — NOT registered
# LLM must never autonomously delete server-side code.
