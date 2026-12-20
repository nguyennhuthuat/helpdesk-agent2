"""MCP Server (stdio) expose 4 tool của shop NNT Badminton từ src/tools.py.

Chạy: uv run python -m src.mcp_server
LƯU Ý: Không print ra stdout — giao thức stdio dùng stdout cho JSON-RPC.
"""

import os
from pathlib import Path

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer

from src import tools

mcp = MCPServer("nnt-badminton-mcp")


def _apply_tickets_sandbox() -> None:
    """Nếu có env NNT_TICKETS_FILE thì ghi ticket vào file sandbox thay vì data/tickets.json."""
    path = (os.environ.get("NNT_TICKETS_FILE") or "").strip()
    if path:
        tools.TICKETS_FILE = Path(path)


_apply_tickets_sandbox()


@mcp.tool()
def get_order_status(order_id: str) -> dict:
    """Tra trạng thái, sản phẩm, mức căng cước và ngày giao dự kiến của MỘT đơn hàng
    shop NNT theo mã đơn (dạng NNT1024). Không dùng để hỏi tồn kho. Chỉ đọc.

    Args:
        order_id: Mã đơn hàng dạng NNT + 4 chữ số, ví dụ NNT1024.
    """
    return tools.get_order_status(order_id)


@mcp.tool()
def lookup_orders_by_phone(phone: str) -> dict:
    """Tìm tất cả đơn hàng của khách shop NNT theo số điện thoại. Dùng khi khách không
    nhớ mã đơn. Nếu đã có mã đơn NNTxxxx thì dùng get_order_status; hỏi tồn kho thì dùng
    check_inventory. Trả về danh sách đơn (mã đơn, trạng thái, sản phẩm). Chỉ đọc.

    Args:
        phone: SĐT khách, 10 chữ số bắt đầu bằng 0, ví dụ 0900001015.
    """
    return tools.lookup_orders_by_phone(phone)


@mcp.tool()
def check_inventory(query: str, variant: str | None = None) -> dict:
    """Kiểm tra tồn kho và giá bán của sản phẩm cầu lông shop NNT (vợt, giày, cước, cầu).
    Không dùng để tra đơn hàng. Chỉ đọc.

    Args:
        query: Tên hoặc mã sản phẩm, ví dụ 'StrikePro 77', 'CourtGrip S1', 'VOT-N77'.
        variant: Biến thể cụ thể nếu khách hỏi (tùy chọn), ví dụ '4U', '3U-G5', '41', 'Vàng'.
    """
    return tools.check_inventory(query, variant)


@mcp.tool()
def create_support_ticket(
    customer_phone: str,
    issue_type: str,
    summary: str,
    order_id: str | None = None,
    priority: str = "normal",
) -> dict:
    """Tạo phiếu hỗ trợ (ticket) để nhân viên shop NNT theo dõi vấn đề của khách: bảo hành,
    khiếu nại, đổi size, giao hàng. Dùng khi vấn đề cần người thật xử lý.
    KHÔNG hoàn tiền, KHÔNG đổi trả, KHÔNG hủy đơn. Trả về ticket_id; nếu khách đã có phiếu
    đang mở cho cùng vấn đề thì báo lỗi duplicate_ticket. Có ghi dữ liệu.

    Args:
        customer_phone: SĐT khách, 10 chữ số bắt đầu bằng 0.
        issue_type: Một trong warranty, complaint, size_exchange_request, delivery_issue, other.
        summary: Tóm tắt vấn đề của khách, 10 đến 300 ký tự.
        order_id: Mã đơn liên quan dạng NNTxxxx (tùy chọn).
        priority: Mức ưu tiên low | normal | high, mặc định normal.
    """
    _apply_tickets_sandbox()
    return tools.create_support_ticket(
        customer_phone, issue_type, summary, order_id, priority
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
