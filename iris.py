"""
iris.py
-------
Async IRIS HTTP client — IRIS for Health 2024 / FastMCP v3.
Tier 2 only. Claude (Tier 3) never sees credentials, hostnames,
or any config value. All IRIS contact is through these helpers.

Security fixes applied:
  - safe(): two-pass encoding prevents %2F/%00 path traversal.
    IRIS system identifiers (%SYS, %Library.*) preserved per API spec.
    '..' path traversal segments now explicitly rejected.
    Input length capped at 512 chars.
  - _parse_response(): error detail sanitised, stack traces stripped.
  - HTTP helpers: bare raise replaced — exceptions never cross boundary.
  - FHIR POST/PUT: Content-Type: application/fhir+json enforced.
  - FHIR _search POST: Content-Type: application/x-www-form-urlencoded.
  - Credentials: warning logged if defaults detected at startup.
  - Gateway logging: every outgoing request and raw incoming response
    is logged at DEBUG level on the 'iris.gateway' logger.
    Auth headers are NEVER included in log output.
"""

import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import quote, urlencode

import httpx

log     = logging.getLogger("iris.client")
log_gw  = logging.getLogger("iris.gateway")   # raw request/response logger

# ── Config ────────────────────────────────────────────────────────────────────

_config_path = Path(__file__).parent / "config.json"
try:
    with _config_path.open() as _f:
        _cfg = json.load(_f)["iris"]
except (FileNotFoundError, KeyError, json.JSONDecodeError) as _e:
    raise RuntimeError(
        f"Failed to load IRIS config from {_config_path}: {_e}. "
        "Ensure config.json exists and contains an 'iris' key."
    ) from _e

BASE = os.environ.get(
    "IRIS_BASE_URL",
    f"https://{_cfg['host']}:{_cfg['port']}",
).rstrip("/")

_username = os.environ.get("IRIS_USERNAME") or _cfg.get("username", "")
_password = os.environ.get("IRIS_PASSWORD") or _cfg.get("password", "")

if _username in ("_SYSTEM", "") or _password in ("SYS", ""):
    log.warning(
        "IRIS credentials appear to be defaults (_SYSTEM/SYS) or empty. "
        "Set IRIS_USERNAME and IRIS_PASSWORD environment variables. "
        "Running as superuser is a security risk."
    )

AUTH       = (_username, _password)
NS         = os.environ.get("IRIS_NAMESPACE", _cfg.get("namespace", "USER"))
VERIFY_SSL = os.environ.get("IRIS_VERIFY_SSL", "false").lower() == "true"
TIMEOUT    = float(os.environ.get("IRIS_TIMEOUT", "30"))

FHIR_BASE = os.environ.get(
    "IRIS_FHIR_PATH",
    _cfg.get("fhir_path", "/csp/healthshare/{namespace}/fhir/r4"),
)

# IRIS system identifier: starts with % then a letter (%SYS, %Library.*)
_IRIS_SYSTEM_PREFIX = re.compile(r"^%[A-Za-z]")

# Max log body size sent to the gateway logger (DEBUG only)
_GW_LOG_BODY_LIMIT = int(os.environ.get("IRIS_GW_LOG_BODY", "4000"))


def fhir_path(namespace: str | None = None) -> str:
    ns = namespace or NS
    return FHIR_BASE.replace("{namespace}", ns)


def _clean(params: dict) -> dict | None:
    cleaned = {k: v for k, v in params.items() if v is not None}
    return cleaned if cleaned else None


def _encode_segment(segment: str) -> str:
    """
    Encode a URL path segment.
    Step 1: encode any pre-existing % to %25 (prevents %2F/%00 injection).
    Step 2: quote() keeping only dots (valid in IRIS class names).
    """
    step1 = segment.replace("%", "%25")
    return quote(step1, safe=".")


def safe(segment: str) -> str:
    """
    URL-encode a path segment preventing path traversal.

    IRIS system namespaces (%SYS, %Library.*) pass through with their
    leading % preserved per the Atelier API spec — they are literal in URLs.
    All other % signs are double-encoded to prevent injection.
    Null bytes are rejected outright.
    Dot-dot (..) segments are rejected to prevent directory traversal.
    Input is capped at 512 characters.
    """
    if not isinstance(segment, str):
        raise TypeError(f"safe() requires str, got {type(segment).__name__}")
    if not segment:
        return segment
    if len(segment) > 512:
        raise ValueError(
            f"Path segment too long ({len(segment)} chars, max 512): "
            f"{segment[:40]!r}…"
        )
    if "\x00" in segment or "%00" in segment.lower():
        raise ValueError(f"Null byte rejected in path segment: {segment!r}")

    # Reject dot-dot traversal BEFORE encoding
    # Covers: '..', '../foo', 'foo/..', 'foo/../bar'
    parts = segment.replace("\\", "/").split("/")
    if any(p == ".." for p in parts):
        raise ValueError(
            f"Path traversal (..) rejected in segment: {segment!r}"
        )

    if _IRIS_SYSTEM_PREFIX.match(segment):
        # Preserve leading %, encode the rest
        return "%" + _encode_segment(segment[1:])

    return _encode_segment(segment)


def _sanitise_error_detail(text: str, max_len: int = 200) -> str:
    """
    Strip IRIS stack trace lines and internal diagnostics, then truncate.
    Only the first ERROR #NNNN message and HTTP status are surfaced.
    """
    if not text:
        return ""
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        # Keep first ERROR #NNN message, drop stack/debug lines
        if stripped.startswith("ERROR #") or stripped.startswith("error #"):
            lines.append(stripped)
            break                      # one error message is enough
        if line.startswith(">") or line.startswith("  >"):
            continue                   # IRIS stack trace — drop
        if stripped.startswith("<") or "Traceback" in stripped:
            continue                   # Python/XML artefacts — drop
    result = " | ".join(lines) if lines else f"HTTP error (see server logs)"
    return result[:max_len]


def _parse_response(r: httpx.Response, path: str) -> dict:
    """Parse IRIS response. Sanitise errors — no stack traces to caller."""
    # Log raw response before any processing
    _log_response(path, r.status_code, r.text)

    if r.status_code == 401:
        log.warning("AUTH FAILED %s -> 401", path)
        return {"error": True, "status": 401,
                "detail": "Authentication failed — check IRIS credentials"}
    if r.status_code == 403:
        log.warning("FORBIDDEN %s -> 403", path)
        return {"error": True, "status": 403,
                "detail": "Access denied — user lacks permission"}
    if r.status_code == 423:
        return {"error": True, "status": 423,
                "detail": "Document is locked by another session"}
    if r.status_code >= 400:
        log.warning("%s -> %s", path, r.status_code)
        detail = _sanitise_error_detail(r.text) if r.text else f"HTTP {r.status_code}"
        return {"error": True, "status": r.status_code, "detail": detail}

    ct = r.headers.get("content-type", "")
    if "json" in ct or "fhir+json" in ct:
        try:
            return r.json()
        except Exception:
            return {"raw": r.text[:500]}
    if "xml" in ct or "fhir+xml" in ct:
        return {"content_type": ct, "body": r.text}
    if "text/" in ct:
        return {"raw": r.text[:500]}
    return {"content_type": ct, "size": len(r.content)}


def _is_fhir(path: str) -> bool:
    return "/fhir/r4" in path


def _headers(fhir: bool = False) -> dict:
    if fhir:
        return {
            "Accept": "application/fhir+json",
            "Content-Type": "application/fhir+json",
        }
    return {"Accept": "application/json", "Content-Type": "application/json"}


# ── Gateway logging ───────────────────────────────────────────────────────────

def _log_request(method: str, path: str, body=None, params: dict | None = None) -> None:
    """
    Log the outgoing request to IRIS at DEBUG level.
    Never logs auth credentials or the hostname (path only).
    """
    if not log_gw.isEnabledFor(logging.DEBUG):
        return
    body_repr = ""
    if body is not None:
        try:
            body_str = json.dumps(body) if not isinstance(body, str) else body
        except Exception:
            body_str = repr(body)
        body_repr = f"  body={body_str[:_GW_LOG_BODY_LIMIT]!r}"
    params_repr = f"  params={params}" if params else ""
    log_gw.debug("→ IRIS %s %s%s%s", method, path, params_repr, body_repr)


def _log_response(path: str, status: int, raw_text: str) -> None:
    """
    Log the raw IRIS response BEFORE any sanitisation, at DEBUG level.
    This is what the LLM will ultimately receive (after sanitisation).
    """
    if not log_gw.isEnabledFor(logging.DEBUG):
        return
    truncated = raw_text[:_GW_LOG_BODY_LIMIT] if raw_text else ""
    ellipsis  = "…" if len(raw_text or "") > _GW_LOG_BODY_LIMIT else ""
    log_gw.debug("← IRIS %s  status=%s  body=%r%s", path, status, truncated, ellipsis)


# ── HTTP helpers ──────────────────────────────────────────────────────────────

async def iris_get(path: str, **params) -> dict:
    url        = f"{BASE}{path}"
    cleaned    = _clean(params)
    _log_request("GET", path, params=cleaned)
    log.debug("GET %s", url)
    try:
        async with httpx.AsyncClient(
            auth=AUTH, verify=VERIFY_SSL, timeout=TIMEOUT,
            headers=_headers(_is_fhir(path)),
        ) as c:
            r = await c.get(url, params=cleaned)
        log.info("GET %s -> %s", path, r.status_code)
        return _parse_response(r, path)
    except httpx.TimeoutException:
        log.error("GET %s timed out", path)
        return {"error": True, "status": 408, "detail": f"Timed out after {TIMEOUT}s"}
    except httpx.ConnectError:
        log.error("GET %s connection failed", path)
        return {"error": True, "status": 503, "detail": "Connection failed"}
    except Exception as exc:
        log.error("GET %s unexpected: %s", path, type(exc).__name__)
        return {"error": True, "status": 500, "detail": f"Unexpected error: {type(exc).__name__}"}


async def iris_post(path: str, body, **params) -> dict:
    url  = f"{BASE}{path}"
    fhir = _is_fhir(path)
    _log_request("POST", path, body=body, params=_clean(params) or None)
    log.debug("POST %s", url)
    try:
        async with httpx.AsyncClient(
            auth=AUTH, verify=VERIFY_SSL, timeout=TIMEOUT,
        ) as c:
            if fhir:
                r = await c.post(
                    url,
                    content=json.dumps(body),
                    headers=_headers(fhir=True),
                    params=_clean(params),
                )
            else:
                r = await c.post(
                    url, json=body,
                    headers=_headers(fhir=False),
                    params=_clean(params),
                )
        log.info("POST %s -> %s", path, r.status_code)
        return _parse_response(r, path)
    except httpx.TimeoutException:
        return {"error": True, "status": 408, "detail": f"Timed out after {TIMEOUT}s"}
    except httpx.ConnectError:
        return {"error": True, "status": 503, "detail": "Connection failed"}
    except Exception as exc:
        log.error("POST %s unexpected: %s", path, type(exc).__name__)
        return {"error": True, "status": 500, "detail": f"Unexpected error: {type(exc).__name__}"}


async def iris_post_form(path: str, params: dict) -> dict:
    """
    POST with application/x-www-form-urlencoded body.
    Required for FHIR R4 POST-based search (/{type}/_search).
    """
    url = f"{BASE}{path}"
    _log_request("POST(form)", path, body=params)
    log.debug("POST(form) %s", url)
    try:
        async with httpx.AsyncClient(
            auth=AUTH, verify=VERIFY_SSL, timeout=TIMEOUT,
        ) as c:
            r = await c.post(
                url,
                content=urlencode(params),
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "application/fhir+json",
                },
            )
        log.info("POST(form) %s -> %s", path, r.status_code)
        return _parse_response(r, path)
    except httpx.TimeoutException:
        return {"error": True, "status": 408, "detail": f"Timed out after {TIMEOUT}s"}
    except httpx.ConnectError:
        return {"error": True, "status": 503, "detail": "Connection failed"}
    except Exception as exc:
        log.error("POST(form) %s unexpected: %s", path, type(exc).__name__)
        return {"error": True, "status": 500, "detail": f"Unexpected error: {type(exc).__name__}"}


async def iris_put(path: str, body, **params) -> dict:
    url  = f"{BASE}{path}"
    fhir = _is_fhir(path)
    _log_request("PUT", path, body=body, params=_clean(params) or None)
    log.debug("PUT %s", url)
    try:
        async with httpx.AsyncClient(
            auth=AUTH, verify=VERIFY_SSL, timeout=TIMEOUT,
        ) as c:
            if fhir:
                r = await c.put(
                    url,
                    content=json.dumps(body),
                    headers=_headers(fhir=True),
                    params=_clean(params),
                )
            else:
                r = await c.put(
                    url, json=body,
                    headers=_headers(fhir=False),
                    params=_clean(params),
                )
        log.info("PUT %s -> %s", path, r.status_code)
        return _parse_response(r, path)
    except httpx.TimeoutException:
        return {"error": True, "status": 408, "detail": f"Timed out after {TIMEOUT}s"}
    except httpx.ConnectError:
        return {"error": True, "status": 503, "detail": "Connection failed"}
    except Exception as exc:
        log.error("PUT %s unexpected: %s", path, type(exc).__name__)
        return {"error": True, "status": 500, "detail": f"Unexpected error: {type(exc).__name__}"}


async def iris_head(path: str) -> bool:
    url = f"{BASE}{path}"
    _log_request("HEAD", path)
    try:
        async with httpx.AsyncClient(
            auth=AUTH, verify=VERIFY_SSL, timeout=TIMEOUT,
        ) as c:
            r = await c.head(url)
        log_gw.debug("← IRIS HEAD %s  status=%s", path, r.status_code)
        return r.status_code == 200
    except Exception as exc:
        log.error("HEAD %s failed: %s", path, type(exc).__name__)
        return False
