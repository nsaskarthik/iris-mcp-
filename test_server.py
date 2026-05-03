"""
tests/test_server.py — updated for v2 security model.
Run: pytest tests/ -v
"""
import json
import pytest
from fastmcp.client import Client
from server import mcp

@pytest.fixture
async def client():
    async with Client(mcp) as c:
        yield c

async def test_tool_count(client):
    tools = await client.list_tools()
    assert len(tools) == 56, f"Expected 56, got {len(tools)}: {sorted(t.name for t in tools)}"

async def test_no_ctx_in_schema(client):
    for tool in await client.list_tools():
        assert "ctx" not in tool.inputSchema.get("properties", {}), \
            f"{tool.name} exposes 'ctx' in schema"

async def test_no_delete_tools(client):
    names = {t.name for t in await client.list_tools()}
    assert "atelier_delete_doc" not in names
    assert "fhir_delete" not in names

async def test_sql_destructive_annotated(client):
    tools = await client.list_tools()
    tool = next(t for t in tools if t.name == "atelier_sql_query")
    assert (tool.annotations or {}).get("destructiveHint") is True

async def test_kpi_action_destructive_annotated(client):
    tools = await client.list_tools()
    tool = next(t for t in tools if t.name == "deepsee_kpi_action")
    assert (tool.annotations or {}).get("destructiveHint") is True

# ── safe() ────────────────────────────────────────────────────────────────────

def test_safe_rejects_dot_dot():
    from iris import safe
    with pytest.raises(ValueError, match="traversal"):
        safe("..")
    with pytest.raises(ValueError, match="traversal"):
        safe("../etc")

def test_safe_rejects_null_byte():
    from iris import safe
    with pytest.raises(ValueError, match="Null byte"):
        safe("some\x00thing")

def test_safe_rejects_too_long():
    from iris import safe
    with pytest.raises(ValueError, match="too long"):
        safe("A" * 513)

def test_safe_preserves_system_ns():
    from iris import safe
    assert safe("%SYS") == "%SYS"
    assert safe("%Library.File.cls") == "%Library.File.cls"

def test_safe_normal():
    from iris import safe
    assert safe("USER") == "USER"

# ── terminal _check_code ──────────────────────────────────────────────────────

from tools.terminal import _check_code

# Allowed
def test_write_method():        _check_code('write ##class(%Library.File).Exists("/tmp")')
def test_write_global():        _check_code("write ^MyGlobal")
def test_write_special_var():   _check_code("write $ZV")
def test_dollar_job_ok():       _check_code("write $JOB")
def test_zwrite():              _check_code("zwrite ^MyGlobal")
def test_set_write():           _check_code("set x = 42  write x")
def test_do_class():            _check_code("do ##class(MyApp.Utils).Run()")
def test_multiline():           _check_code("set x = 1\nwrite x")
def test_comment_ok():          _check_code("; comment\nwrite $ZV")

# Tier 1 blocked — disallowed first command
def test_halt_blocked():
    with pytest.raises(ValueError, match="not an allowed command"): _check_code("HALT")
def test_halt_abbrev_blocked():
    with pytest.raises(ValueError, match="not an allowed command"): _check_code("H")
def test_job_blocked():
    with pytest.raises(ValueError, match="not an allowed command"): _check_code("JOB ^MyDaemon")
def test_job_abbrev_blocked():
    with pytest.raises(ValueError, match="not an allowed command"): _check_code("J ^BackgroundTask")
def test_xecute_blocked():
    with pytest.raises(ValueError, match="not an allowed command"): _check_code('XECUTE "HALT"')
def test_xecute_abbrev_blocked():
    with pytest.raises(ValueError, match="not an allowed command"): _check_code('X "HALT"')
def test_znspace_blocked():
    with pytest.raises(ValueError, match="not an allowed command"): _check_code('ZNSPACE "%SYS"')
def test_zsu_blocked():
    with pytest.raises(ValueError, match="not an allowed command"): _check_code('ZSU "Admin"')
def test_do_routine_blocked():
    with pytest.raises(ValueError, match="##class"): _check_code("DO ^MyRoutine")
def test_do_label_blocked():
    with pytest.raises(ValueError, match="##class"): _check_code("DO myLabel")

# Tier 2 blocked — dangerous functions
def test_zf_blocked():
    with pytest.raises(ValueError, match="ZF"):      _check_code('write $ZF(-1, "ls")')
def test_zu_blocked():
    with pytest.raises(ValueError, match="ZU"):      _check_code("write $ZU(0)")
def test_xecute_fn_blocked():
    with pytest.raises(ValueError, match="XECUTE"):  _check_code('write $XECUTE("HALT")')
def test_system_process_blocked():
    with pytest.raises(ValueError, match="SYSTEM"):  _check_code("write ##class(%SYSTEM.Process).CurrentDevice()")
def test_terminate_blocked():
    with pytest.raises(ValueError, match="Terminate"): _check_code("do ##class(%SYSTEM.Process).Terminate($JOB)")
def test_null_byte_blocked():
    with pytest.raises(ValueError, match="Null"):    _check_code("write \x00bad")

def test_code_too_large():
    from tools.terminal import _MAX_CODE_BYTES
    with pytest.raises(ValueError, match="limit"):
        _check_code("w 1\n" * (_MAX_CODE_BYTES // 4 + 1))

# ── atelier_cvs_operation ─────────────────────────────────────────────────────

async def test_cvs_invalid_op_rejected(client):
    result = await client.call_tool(
        "atelier_cvs_operation",
        {"doc_name": "MyApp.Cls", "operation": "delete"},
    )
    data = json.loads(result[0].text) if hasattr(result[0], "text") else result
    assert data.get("error") is True

async def test_cvs_valid_op_accepted_schema(client):
    tools = await client.list_tools()
    tool = next(t for t in tools if t.name == "atelier_cvs_operation")
    assert "operation" in tool.inputSchema.get("properties", {})

# ── FHIR validation ───────────────────────────────────────────────────────────

async def test_fhir_create_mismatch(client):
    result = await client.call_tool(
        "fhir_create",
        {"resource_type": "Patient", "resource": {"resourceType": "Observation"}},
    )
    data = json.loads(result[0].text) if hasattr(result[0], "text") else result
    assert data.get("error") is True
    assert "mismatch" in data.get("detail", "").lower()

async def test_fhir_update_id_mismatch(client):
    result = await client.call_tool(
        "fhir_update",
        {"resource_type": "Patient", "resource_id": "123",
         "resource": {"resourceType": "Patient", "id": "999"}},
    )
    data = json.loads(result[0].text) if hasattr(result[0], "text") else result
    assert data.get("error") is True
    assert "mismatch" in data.get("detail", "").lower()
