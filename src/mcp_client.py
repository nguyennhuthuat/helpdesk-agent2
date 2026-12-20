"""MCP Client adapter: gọi src/mcp_server.py qua giao thức stdio.

Mỗi lần gọi sẽ spawn 1 tiến trình con `python -m src.mcp_server`, bắt tay (initialize),
gọi tool rồi đóng. Kết quả luôn trả về dict theo Tool Contract ({'ok': ..., ...}).

Tự kiểm chứng: uv run python -m src.mcp_client
"""

import asyncio
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from src import tools

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
MCP_TOOL_NAMES = {
    "get_order_status",
    "lookup_orders_by_phone",
    "check_inventory",
    "create_support_ticket",
}


def _err(error: str, hint: str) -> dict:
    return {"ok": False, "error": error, "hint": hint}


def _build_server_params() -> StdioServerParameters:
    """Tham số spawn MCP Server; truyền NNT_TICKETS_FILE để tiến trình con ghi đúng sandbox."""
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.mcp_server"],
        cwd=str(PROJECT_ROOT),
        env={**os.environ, "NNT_TICKETS_FILE": str(tools.TICKETS_FILE)},
    )


def _run_async(coro):
    """Chạy coroutine đồng bộ; nếu đang có event loop chạy sẵn thì chạy trên thread riêng."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _attr(obj, snake: str, camel: str, default=None):
    """Đọc thuộc tính tương thích mcp 2.x (snake_case) và 1.x (camelCase)."""
    value = getattr(obj, snake, None)
    if value is None:
        value = getattr(obj, camel, None)
    return default if value is None else value


def _content_text(result) -> str:
    """Ghép phần text trong result.content (dùng cho thông báo lỗi)."""
    parts = [getattr(c, "text", "") for c in (getattr(result, "content", None) or [])]
    return " ".join(p for p in parts if p).strip()


def _parse_call_result(result) -> dict:
    """Chuyển CallToolResult (mcp 2.x) thành dict theo Tool Contract."""
    if _attr(result, "is_error", "isError", False):
        return _err("mcp_tool_error", _content_text(result) or "MCP tool báo lỗi.")

    structured = _attr(result, "structured_content", "structuredContent")
    if isinstance(structured, dict):
        inner = structured.get("result")
        if "ok" not in structured and isinstance(inner, dict):
            return inner
        return structured

    for item in getattr(result, "content", None) or []:
        text = getattr(item, "text", None)
        if text is not None:
            data = json.loads(text)
            if isinstance(data, dict):
                return data
            return _err("mcp_client_error", "Kết quả MCP không phải JSON object.")
    return _err("mcp_client_error", "Kết quả MCP không có nội dung text.")


async def _list_tools_async() -> list[dict]:
    async with (
        stdio_client(_build_server_params()) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        resp = await session.list_tools()
        return [
            {
                "name": t.name,
                "description": t.description or "",
                "inputSchema": _attr(t, "input_schema", "inputSchema", {}),
            }
            for t in resp.tools
        ]


async def _call_tool_async(name: str, args: dict) -> dict:
    async with (
        stdio_client(_build_server_params()) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        result = await session.call_tool(name, arguments=args)
        return _parse_call_result(result)


def list_mcp_tools() -> list[dict]:
    """Liệt kê các tool MCP Server đang expose."""
    return _run_async(_list_tools_async())


def call_mcp_tool(name: str, args: dict | None = None) -> dict:
    """Gọi 1 tool trên MCP Server qua stdio; mọi lỗi đều trả dict chuẩn, không raise."""
    if args is not None and not isinstance(args, dict):
        return _err("invalid_arguments", "args phải là dict (object JSON) hoặc None.")
    try:
        return _run_async(_call_tool_async(name, args or {}))
    except Exception as exc:  # noqa: BLE001 — transport / JSON / tiến trình con
        return _err("mcp_client_error", f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    import tempfile

    names = {t["name"] for t in list_mcp_tools()}
    print("Tools:", sorted(names))
    assert names >= MCP_TOOL_NAMES, f"Thiếu tool: {MCP_TOOL_NAMES - names}"

    order = call_mcp_tool("get_order_status", {"order_id": "NNT1024"})
    print("get_order_status:", order)
    assert order.get("ok") is True and order.get("order_id") == "NNT1024"

    inv = call_mcp_tool("check_inventory", {"query": "StrikePro 77", "variant": "4U"})
    print("check_inventory:", inv)
    assert inv.get("ok") is True and inv.get("quantity") == 4

    bad = call_mcp_tool("get_order_status", "NNT1024")  # type: ignore[arg-type]
    assert bad.get("error") == "invalid_arguments"

    real_tickets = tools.TICKETS_FILE
    real_before = real_tickets.read_bytes() if real_tickets.exists() else None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tools.TICKETS_FILE = Path(tmp) / "tickets_sandbox.json"
            ticket = call_mcp_tool(
                "create_support_ticket",
                {
                    "customer_phone": "0900001015",
                    "issue_type": "other",
                    "summary": "Kiểm thử MCP client ghi ticket vào sandbox.",
                },
            )
            print("create_support_ticket:", ticket)
            assert ticket.get("ok") is True, ticket
            saved = json.loads(tools.TICKETS_FILE.read_text(encoding="utf-8"))
            assert any(t["ticket_id"] == ticket["ticket_id"] for t in saved)
    finally:
        tools.TICKETS_FILE = real_tickets
    real_after = real_tickets.read_bytes() if real_tickets.exists() else None
    assert real_after == real_before, "data/tickets.json bị thay đổi!"

    print("OK: MCP client hoạt động, ticket ghi đúng sandbox.")
