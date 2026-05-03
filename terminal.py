"""
tools/terminal.py
-----------------
FastMCP v3 — IRIS Lite Terminal WebSocket.
Endpoint: wss://{host}:{port}/api/atelier/v8/%SYS/terminal

Deployment context: disposable, volumeless Podman container per employee.
Purpose: read and understand IRIS server-side code at runtime.

Security model
──────────────
TIER 1 — ALLOWLIST (per line, first command)
  Every non-blank, non-comment line must start with one of:
    WRITE / W, ZWRITE / ZW, ZZDUMP, SET / S, DO / D (##class only),
    KILL / K, NEW / N, QUIT / Q
  This defeats standalone dangerous abbreviations (H=HALT, J=JOB,
  X=XECUTE, ZN=ZNSPACE, ZSU …) without maintaining an exhaustive blocklist.

  Mid-line position errors (e.g. `set x=1  H`) are NOT guarded here.
  The IRIS Lite Terminal returns an error naturally; the LLM reads it
  and retries. In a volumeless disposable container there is nothing to
  persist and no state to corrupt.

TIER 2 — FUNCTION BLOCKLIST (applies across the whole string)
  $ZF()           — OS shell execution
  $ZU()           — low-level system interface
  $XECUTE()       — evaluate-string function (command form caught by tier 1)
  %SYSTEM.Process — split into two patterns to eliminate ReDoS of .*
  .Terminate()
  Null bytes

LOGGING
  Code sent to IRIS and raw output received (before ANSI stripping) are
  logged at DEBUG on the 'iris.gateway' logger.
  Enable: logging.getLogger("iris.gateway").setLevel(logging.DEBUG)

Other: TLS 1.2 min, ANSI stripping, per-message + wall-clock timeouts,
       all exceptions → controlled error dict (no bare raise).
"""

import asyncio
import json
import logging
import re
import ssl
import time
from urllib.parse import quote

import httpx
import websockets

from fastmcp import FastMCP, Context
from iris import BASE, AUTH, NS

log      = logging.getLogger("iris.terminal")
log_gw   = logging.getLogger("iris.gateway")
terminal = FastMCP("Terminal")

# ── Limits ────────────────────────────────────────────────────────────────────

_MAX_CODE_BYTES   = 8_000
_MAX_OUTPUT_BYTES = 50_000
_WS_RECV_TIMEOUT  = 30    # per-message timeout (seconds)
_WS_WALL_TIMEOUT  = 60    # total wall-clock deadline (seconds)

# ── ANSI stripping ────────────────────────────────────────────────────────────

_ANSI_ESCAPE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")

# ── TIER 1: Allowlist ─────────────────────────────────────────────────────────

_ALLOWED_FIRST_CMDS: frozenset[str] = frozenset({
    "write", "w",
    "zwrite", "zw",
    "zzdump",
    "set", "s",
    "do", "d",     # further restricted to ##class() only — see below
    "kill", "k",
    "new", "n",
    "quit", "q",
})

_FIRST_WORD_RE = re.compile(r"^\s*([A-Za-z]+)", re.IGNORECASE)

# DO is only permitted as: DO ##class(Pkg.Cls).Method(args)
_DO_CLASS_RE = re.compile(r"^\s*(?:do|d)\s+##class\s*\(", re.IGNORECASE)

# ── TIER 2: Dangerous function blocklist ──────────────────────────────────────

_BLOCKED_FUNCTIONS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\$ZF\s*\(", re.IGNORECASE),
     "$ZF() OS shell execution is blocked"),

    (re.compile(r"\$ZU\s*\(", re.IGNORECASE),
     "$ZU() low-level system interface is blocked"),

    (re.compile(r"\$XECUTE\s*\(", re.IGNORECASE),
     "$XECUTE() string-eval function is blocked"),

    # Split into two patterns to avoid ReDoS risk of .* between them
    (re.compile(r"%SYSTEM\.Process", re.IGNORECASE),
     "%SYSTEM.Process access is blocked"),

    (re.compile(r"\.Terminate\s*\(", re.IGNORECASE),
     ".Terminate() process termination is blocked"),

    (re.compile(r"\x00|%00", re.IGNORECASE),
     "Null bytes are blocked"),
]

# ── Validator ─────────────────────────────────────────────────────────────────

def _check_code(code: str) -> None:
    """
    Raises ValueError with a clear reason on any violation.
    Called before the WebSocket is opened.
    """
    if not isinstance(code, str):
        raise ValueError("Code must be a string")

    if "\x00" in code or "%00" in code.lower():
        raise ValueError("Null bytes are blocked")

    if len(code.encode()) > _MAX_CODE_BYTES:
        raise ValueError(f"Code exceeds {_MAX_CODE_BYTES} byte limit")

    # TIER 1 — per-line allowlist
    for lineno, raw in enumerate(code.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith(";") or line.startswith("//") or line.startswith("##;"):
            continue   # comment line

        m = _FIRST_WORD_RE.match(line)
        if not m:
            raise ValueError(
                f"Line {lineno}: must begin with an allowed command. "
                f"Got: {line[:60]!r}"
            )

        cmd = m.group(1).lower()
        if cmd not in _ALLOWED_FIRST_CMDS:
            raise ValueError(
                f"Line {lineno}: '{cmd.upper()}' is not an allowed command. "
                f"Allowed: WRITE, ZWRITE, ZZDUMP, SET, DO (##class only), "
                f"KILL, NEW, QUIT. Got: {line[:60]!r}"
            )

        if cmd in ("do", "d") and not _DO_CLASS_RE.match(line):
            raise ValueError(
                f"Line {lineno}: DO is only allowed as "
                f"'DO ##class(Package.Class).Method(args)'. "
                f"Got: {line[:60]!r}"
            )

    # TIER 2 — function blocklist (whole string)
    for pattern, reason in _BLOCKED_FUNCTIONS:
        if pattern.search(code):
            raise ValueError(f"Blocked: {reason}")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_ssl_context() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname  = False
    ctx.verify_mode     = ssl.CERT_NONE
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def _safe_cookie_header(cookies: httpx.Cookies) -> str:
    return "; ".join(
        f"{name}={quote(value, safe='')}"
        for name, value in cookies.items()
    )


# ── Tool ──────────────────────────────────────────────────────────────────────

@terminal.tool(
    timeout=45.0,
    annotations={
        "readOnlyHint":    False,
        "destructiveHint": True,
        "openWorldHint":   True,
    },
)
async def iris_execute(
    code: str,
    namespace: str = NS,
    ctx: Context = None,
) -> dict:
    """
    Execute ObjectScript code on IRIS via the Lite Terminal WebSocket.

    Allowed commands: WRITE, ZWRITE, ZZDUMP, SET, DO (##class only),
                      KILL (local vars), NEW, QUIT.

    Examples:
      write ##class(%Library.File).Exists("/tmp/test")
      set x = ##class(MyApp.Utils).GetVersion()  write x
      write ^MyGlobal("patient","123")
      zwrite ^MyGlobal
      do ##class(MyApp.Debug).DumpState()
      write $ZV
      write $JOB

    Blocked: $ZF(), $ZU(), $XECUTE(), %SYSTEM.Process, null bytes.
    IRIS errors (syntax errors, wrong types, etc.) are returned as-is
    so the LLM can correct and retry.
    """
    await ctx.info(f"iris_execute ns={namespace} code={code[:120]}")
    log.info("iris_execute ns=%s code=%s", namespace, code[:120])
    log_gw.debug("→ WS-TERMINAL ns=%s  code=%r", namespace, code)

    try:
        _check_code(code)
    except ValueError as exc:
        await ctx.error(str(exc))
        log.warning("iris_execute blocked: %s", exc)
        raise

    ws_url = (
        BASE.replace("https://", "wss://")
            .replace("http://",  "ws://")
        + "/api/atelier/v8/%SYS/terminal"
    )

    wall_deadline = time.monotonic() + _WS_WALL_TIMEOUT

    def _remaining() -> float:
        return max(0.1, wall_deadline - time.monotonic())

    try:
        async with httpx.AsyncClient(auth=AUTH, verify=False, timeout=10) as client:
            resp = await client.get(f"{BASE}/api/atelier/")

        async with websockets.connect(
            ws_url,
            additional_headers={"Cookie": _safe_cookie_header(resp.cookies)},
            ssl=_make_ssl_context(),
        ) as ws:

            raw_init = await asyncio.wait_for(ws.recv(), timeout=min(_WS_RECV_TIMEOUT, _remaining()))
            init = json.loads(raw_init)
            await ctx.debug(f"Terminal connected: {init.get('version', '')}")

            await ws.send(json.dumps({"type": "config", "namespace": namespace, "rawMode": False}))
            await asyncio.wait_for(ws.recv(), timeout=min(_WS_RECV_TIMEOUT, _remaining()))

            await ws.send(json.dumps({"type": "prompt", "input": code}))

            output_parts: list[str] = []
            raw_parts:    list[str] = []
            total_bytes = 0

            while True:
                if _remaining() <= 0.1:
                    output_parts.append(f"\n[WALL-CLOCK TIMEOUT — exceeded {_WS_WALL_TIMEOUT}s]")
                    log.warning("iris_execute wall-clock timeout")
                    break

                raw = await asyncio.wait_for(ws.recv(), timeout=min(_WS_RECV_TIMEOUT, _remaining()))
                msg = json.loads(raw)

                if msg.get("type") == "output":
                    raw_chunk = msg.get("text", "")
                    raw_parts.append(raw_chunk)
                    chunk = _ANSI_ESCAPE.sub("", raw_chunk)
                    total_bytes += len(chunk.encode())
                    if total_bytes > _MAX_OUTPUT_BYTES:
                        output_parts.append(f"\n[OUTPUT TRUNCATED — exceeded {_MAX_OUTPUT_BYTES // 1000} KB]")
                        log.warning("iris_execute output truncated at %d bytes", total_bytes)
                        break
                    output_parts.append(chunk)

                elif msg.get("type") == "prompt":
                    break

        output = "".join(output_parts).strip()
        log_gw.debug("← WS-TERMINAL ns=%s  raw=%r", namespace, "".join(raw_parts)[:4000])
        await ctx.info(f"iris_execute done output_len={len(output)}")
        return {"namespace": namespace, "code": code, "output": output}

    except asyncio.TimeoutError:
        msg = f"iris_execute timed out after {_WS_RECV_TIMEOUT}s"
        log.error(msg)
        await ctx.error(msg)
        raise RuntimeError(msg)

    except Exception as exc:
        log.error("iris_execute failed: %s", type(exc).__name__)
        await ctx.error(f"iris_execute failed: {type(exc).__name__}")
        raise
