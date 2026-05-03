"""
tools/deepsee.py
----------------
FastMCP v3 — IRIS DeepSee Analytics REST API (/api/deepsee/v1/).
All tools stateless: one fresh httpx connection per call.

Fixes (v2):
  - deepsee_kpi_action: destructiveHint corrected to True (actions can
    trigger workflows, send notifications, or update data)
  - idempotentHint: True added to all pure read tools
"""

import logging
from fastmcp import FastMCP, Context
from iris import NS, iris_get, iris_post, safe

log     = logging.getLogger("iris.deepsee")
deepsee = FastMCP("DeepSee")


# ── PING ──────────────────────────────────────────────────────────────────────

@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_ping(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Ping the DeepSee analytics engine. Use as health check before queries."""
    await ctx.debug(f"deepsee_ping ns={namespace}")
    result = await iris_get(f"/api/deepsee/v1/{safe(namespace)}/Info/ping")
    await ctx.info("deepsee_ping ok")
    return result


# ── CUBES ─────────────────────────────────────────────────────────────────────

@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_list_cubes(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """List all analytics cubes in namespace."""
    await ctx.debug(f"deepsee_list_cubes ns={namespace}")
    result = await iris_get(f"/api/deepsee/v1/{safe(namespace)}/Info/cubes")
    await ctx.info("deepsee_list_cubes ok")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_cube_info(
    cube: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Cube dimensions, measures, and hierarchies."""
    await ctx.debug(f"deepsee_cube_info cube={cube} ns={namespace}")
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Info/cube/{safe(cube)}"
    )
    await ctx.info(f"deepsee_cube_info ok cube={cube}")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_cube_models(
    cube: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Cube model/subject area definitions."""
    await ctx.debug(f"deepsee_cube_models cube={cube} ns={namespace}")
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Info/cube/{safe(cube)}/models"
    )
    await ctx.info(f"deepsee_cube_models ok cube={cube}")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_cube_members(
    cube: str,
    dimension: str,
    hierarchy: str,
    level: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Member values at a specific dimension/hierarchy/level.
    Useful for exploring data cardinality and building filter values.
    """
    await ctx.debug(
        f"deepsee_cube_members cube={cube} "
        f"{dimension}/{hierarchy}/{level} ns={namespace}"
    )
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Info/cube/{safe(cube)}"
        f"/members/{safe(dimension)}/{safe(hierarchy)}/{safe(level)}"
    )
    await ctx.info("deepsee_cube_members ok")
    return result


# ── KPIs ──────────────────────────────────────────────────────────────────────

@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_list_kpis(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """List all KPIs in namespace."""
    await ctx.debug(f"deepsee_list_kpis ns={namespace}")
    result = await iris_get(f"/api/deepsee/v1/{safe(namespace)}/Info/kpis")
    await ctx.info("deepsee_list_kpis ok")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_kpi_info(
    kpi: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """KPI metadata — filters, properties, available actions."""
    await ctx.debug(f"deepsee_kpi_info kpi={kpi} ns={namespace}")
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Info/kpi/{safe(kpi)}"
    )
    await ctx.info(f"deepsee_kpi_info ok kpi={kpi}")
    return result


# ── PIVOTS ────────────────────────────────────────────────────────────────────

@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_list_pivots(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """List all saved pivot tables."""
    await ctx.debug(f"deepsee_list_pivots ns={namespace}")
    result = await iris_get(f"/api/deepsee/v1/{safe(namespace)}/Info/pivots")
    await ctx.info("deepsee_list_pivots ok")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_pivot_info(
    pivot: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Pivot table definition — MDX query, row/column dims, filters."""
    await ctx.debug(f"deepsee_pivot_info pivot={pivot} ns={namespace}")
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Info/pivot/{safe(pivot)}"
    )
    await ctx.info(f"deepsee_pivot_info ok pivot={pivot}")
    return result


# ── DASHBOARDS ────────────────────────────────────────────────────────────────

@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_list_dashboards(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """List all dashboards."""
    await ctx.debug(f"deepsee_list_dashboards ns={namespace}")
    result = await iris_get(f"/api/deepsee/v1/{safe(namespace)}/Info/dashboards")
    await ctx.info("deepsee_list_dashboards ok")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_dashboard_info(
    dashboard: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Dashboard definition — widget layout, data sources, filter controls."""
    await ctx.debug(f"deepsee_dashboard_info dashboard={dashboard} ns={namespace}")
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Info/dashboard/{safe(dashboard)}"
    )
    await ctx.info(f"deepsee_dashboard_info ok dashboard={dashboard}")
    return result


# ── FOLDERS / SCORECARDS / WIDGETS / LISTINGS ─────────────────────────────────

@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_list_folders(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Analytics folder hierarchy."""
    await ctx.debug(f"deepsee_list_folders ns={namespace}")
    result = await iris_get(f"/api/deepsee/v1/{safe(namespace)}/Info/folders")
    await ctx.info("deepsee_list_folders ok")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_scorecard_info(
    scorecard: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Scorecard definition — rows, KPI targets, thresholds, colour indicators."""
    await ctx.debug(f"deepsee_scorecard_info scorecard={scorecard} ns={namespace}")
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Info/scorecard/{safe(scorecard)}"
    )
    await ctx.info(f"deepsee_scorecard_info ok scorecard={scorecard}")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_list_widgets(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """List all widget definitions."""
    await ctx.debug(f"deepsee_list_widgets ns={namespace}")
    result = await iris_get(f"/api/deepsee/v1/{safe(namespace)}/Info/widgets")
    await ctx.info("deepsee_list_widgets ok")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": True})
async def deepsee_list_listings(
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """List all detail listing definitions (row-level data sources)."""
    await ctx.debug(f"deepsee_list_listings ns={namespace}")
    result = await iris_get(f"/api/deepsee/v1/{safe(namespace)}/Info/listings")
    await ctx.info("deepsee_list_listings ok")
    return result


# ── MDX EXECUTION ─────────────────────────────────────────────────────────────

@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": False, "openWorldHint": False})
async def deepsee_mdx_execute(
    mdx: str,
    namespace: str = NS,
    max_rows: int = 1000,
    max_cols: int = 100,
    ctx: Context = None,
) -> dict:
    """
    Execute a raw MDX query against a cube.
    Returns a two-dimensional result set with axis metadata.
    Example:
      SELECT {[Measures].[Count]} ON 0,
             [DateOfSale].[YearSold].Members ON 1
      FROM [MyCube]
    """
    await ctx.debug(f"deepsee_mdx_execute ns={namespace} max_rows={max_rows}")
    await ctx.info(f"MDX: {mdx[:120]}")
    result = await iris_post(
        f"/api/deepsee/v1/{safe(namespace)}/Data/MDXExecute",
        {"MDX": mdx, "MaxRows": max_rows, "MaxCols": max_cols},
    )
    await ctx.info("deepsee_mdx_execute ok")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": False, "openWorldHint": False})
async def deepsee_mdx_drillthrough(
    mdx: str,
    namespace: str = NS,
    max_rows: int = 500,
    ctx: Context = None,
) -> dict:
    """
    MDX DRILLTHROUGH — row-level source data behind an aggregate cell.
    MDX must start with DRILLTHROUGH.
    """
    await ctx.debug(f"deepsee_mdx_drillthrough ns={namespace} max_rows={max_rows}")
    result = await iris_post(
        f"/api/deepsee/v1/{safe(namespace)}/Data/MDXDrillthrough",
        {"MDX": mdx, "MaxRows": max_rows},
    )
    await ctx.info("deepsee_mdx_drillthrough ok")
    return result


# ── PIVOT / LISTING / KPI EXECUTION ──────────────────────────────────────────

@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": False, "openWorldHint": False})
async def deepsee_pivot_execute(
    pivot: str,
    namespace: str = NS,
    filters: dict | None = None,
    max_rows: int = 1000,
    ctx: Context = None,
) -> dict:
    """
    Execute a saved pivot table and return its data grid.
    filters: optional runtime overrides e.g.
             {'[DateOfSale].[YearSold]': '[2023]'}
    """
    await ctx.debug(f"deepsee_pivot_execute pivot={pivot} ns={namespace}")
    result = await iris_post(
        f"/api/deepsee/v1/{safe(namespace)}/Data/PivotExecute",
        {"Pivot": pivot, "Filters": filters or {}, "MaxRows": max_rows},
    )
    await ctx.info(f"deepsee_pivot_execute ok pivot={pivot}")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": False, "openWorldHint": False})
async def deepsee_listing_execute(
    listing: str,
    namespace: str = NS,
    filters: dict | None = None,
    max_rows: int = 500,
    ctx: Context = None,
) -> dict:
    """Execute a detail listing — returns row-level source records."""
    await ctx.debug(f"deepsee_listing_execute listing={listing} ns={namespace}")
    result = await iris_post(
        f"/api/deepsee/v1/{safe(namespace)}/Data/ListingExecute",
        {"Listing": listing, "Filters": filters or {}, "MaxRows": max_rows},
    )
    await ctx.info(f"deepsee_listing_execute ok listing={listing}")
    return result


@deepsee.tool(annotations={"readOnlyHint": True, "idempotentHint": False, "openWorldHint": False})
async def deepsee_kpi_execute(
    kpi: str,
    namespace: str = NS,
    filters: dict | None = None,
    ctx: Context = None,
) -> dict:
    """Evaluate a KPI — returns computed values and trend indicators."""
    await ctx.debug(f"deepsee_kpi_execute kpi={kpi} ns={namespace}")
    result = await iris_post(
        f"/api/deepsee/v1/{safe(namespace)}/Data/KPIExecute",
        {"KPI": kpi, "Filters": filters or {}},
    )
    await ctx.info(f"deepsee_kpi_execute ok kpi={kpi}")
    return result


@deepsee.tool(annotations={
    "readOnlyHint":   False,
    "destructiveHint": True,   # Actions can trigger workflows, send notifications, update data
    "openWorldHint":  True,
})
async def deepsee_kpi_action(
    kpi: str,
    action: str,
    namespace: str = NS,
    selected_items: list[str] | None = None,
    ctx: Context = None,
) -> dict:
    """
    Invoke a KPI server-side action (defined on the KPI class).
    Actions can trigger workflows, send notifications, or update data.
    """
    await ctx.debug(f"deepsee_kpi_action kpi={kpi} action={action} ns={namespace}")
    result = await iris_post(
        f"/api/deepsee/v1/{safe(namespace)}/Data/ActionExecute",
        {"KPI": kpi, "Action": action, "SelectedItems": selected_items or []},
    )
    await ctx.info(f"deepsee_kpi_action ok kpi={kpi} action={action}")
    return result


# ── CUBE MAINTENANCE ──────────────────────────────────────────────────────────

@deepsee.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def deepsee_cube_refresh(
    cube: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Refresh cube in-memory cache. Safe — no data rebuild."""
    await ctx.debug(f"deepsee_cube_refresh cube={cube} ns={namespace}")
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Action/Refresh",
        cubeName=cube,
    )
    await ctx.info(f"deepsee_cube_refresh ok cube={cube}")
    return result


@deepsee.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def deepsee_cube_synchronize(
    cube: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Sync cube with new source data. Incremental — adds new/modified records only."""
    await ctx.debug(f"deepsee_cube_synchronize cube={cube} ns={namespace}")
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Action/Synchronize",
        cubeName=cube,
    )
    await ctx.info(f"deepsee_cube_synchronize ok cube={cube}")
    return result


@deepsee.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
async def deepsee_build_indices(
    cube: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """Rebuild cube dimension indices. Non-destructive — fact data preserved."""
    await ctx.debug(f"deepsee_build_indices cube={cube} ns={namespace}")
    result = await iris_get(
        f"/api/deepsee/v1/{safe(namespace)}/Action/BuildIndices",
        cubeName=cube,
    )
    await ctx.info(f"deepsee_build_indices ok cube={cube}")
    return result
