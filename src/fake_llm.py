"""Model giả lập chạy offline (--fake) tách riêng để src/agent.py luôn gọn gàng, dễ đọc."""

from __future__ import annotations

import json
import re

STATUS_VI = {
    "cho_xac_nhan": "chờ xác nhận",
    "dang_dan_vot": "đang đan vợt",
    "dang_giao": "đang giao hàng",
    "da_giao": "đã giao thành công",
    "da_huy": "đã hủy",
}

PRODUCT_PATTERNS = [
    ("StrikePro 77", r"strikepro\s*77|vot-n77"),
    ("AeroLite 10", r"aerolite\s*10|vot-n10"),
    ("SwiftFlex 55", r"swiftflex\s*55|vot-n55"),
    ("Thunder 99", r"thunder\s*99|vot-n99"),
    ("CourtGrip S1", r"courtgrip\s*s1|giày\s*s1|giay\s*s1|giay-s1"),
    ("FeatherStep S2", r"featherstep\s*s2|giày\s*s2|giay\s*s2|giay-s2"),
    ("Snap-63", r"snap-?63|cuoc-63"),
    ("Dura-65", r"dura-?65|cuoc-65"),
    ("Tour Pro", r"tour\s*pro|cau-pro"),
    ("DryGrip", r"drygrip|qc-01"),
    ("CourtPack B1", r"courtpack\s*b1|balo-b1"),
    ("AeroDry T1", r"aerodry\s*t1|ao-t1"),
]


def _propose_tool_calls(user_message: str) -> list[dict]:
    """Bước 1 giả lập: quét mã đơn và tên sản phẩm trong câu hỏi để đề xuất Tool Call."""
    calls: list[dict] = []
    lower = user_message.lower()

    order_ids = [f"NNT{m}" for m in re.findall(r"\bNNT(\d{4})\b", user_message, re.IGNORECASE)]
    if not order_ids:
        order_ids = [f"NNT{m}" for m in re.findall(r"(?:đơn|don)\s*#?\s*(\d{4})\b", lower)]

    for i, oid in enumerate(dict.fromkeys(order_ids), start=1):
        calls.append({"id": f"call_order_{i}", "name": "get_order_status", "args": {"order_id": oid}})

    for idx, (prod_name, pat) in enumerate(PRODUCT_PATTERNS, start=1):
        match = re.search(pat, lower)
        if not match:
            continue

        window = lower[match.end() : match.end() + 25]
        args: dict[str, str] = {"query": prod_name}
        if m_u := re.search(r"\b([345]u(?:-g5)?)\b", window):
            args["variant"] = m_u.group(1).upper()
        elif m_size := re.search(r"size\s*(\d{2})\b", window):
            args["variant"] = m_size.group(1)

        calls.append({"id": f"call_inv_{idx}", "name": "check_inventory", "args": args})

    return calls


def _summarize_tool_results(tool_results: list[dict]) -> str:
    """Bước 2 giả lập: ghép kết quả thật từ Tool thành câu trả lời tiếng Việt."""
    lines = ["Dưới đây là thông tin shop NNT vừa kiểm tra trên hệ thống:"]

    for res in tool_results:
        if not res.get("ok"):
            lines.append(f"- Không tra cứu được ({res.get('error')}): {res.get('hint')}")
        elif "order_id" in res:
            st = STATUS_VI.get(res["status"], res["status"])
            if res["status"] == "da_huy":
                extra = f"lý do hủy: {res.get('cancel_reason', 'N/A')}"
            elif "eta" in res:
                extra = f"dự kiến giao {res['eta']}"
            else:
                extra = f"đã giao ngày {res.get('delivered_at', 'N/A')}"
            lines.append(
                f"- Đơn {res['order_id']} ({res['customer_name']}): trạng thái '{st}', "
                f"sản phẩm {', '.join(res['items'])}, tổng {res['total_vnd']:,}đ ({extra})."
            )
        elif "sku" in res:
            if "variant" in res:
                if res["in_stock"]:
                    lines.append(
                        f"- {res['name']} ({res['sku']}) bản/size {res['variant']}: "
                        f"CÒN {res['quantity']} sản phẩm, giá {res['price_vnd']:,}đ."
                    )
                else:
                    avail = res.get("available_variants")
                    avail_note = f" (các biến thể shop đang có: {', '.join(avail)})" if avail else ""
                    lines.append(
                        f"- {res['name']} ({res['sku']}) bản/size {res['variant']}: "
                        f"HẾT HÀNG / không có sẵn{avail_note}."
                    )
            else:
                stock_str = ", ".join(f"{k}: {v}" for k, v in res["stock"].items())
                lines.append(
                    f"- {res['name']} ({res['sku']}), giá {res['price_vnd']:,}đ — tồn kho: {stock_str}."
                )

    return "\n".join(lines)


def call_fake_llm(
    messages: list[dict],
    user_message: str,
    step: int,
    *,
    demo_loop: bool = False,
) -> dict:
    """Hàm giả lập model cho chế độ --fake và --demo-loop."""
    if demo_loop:
        return {
            "content": "",
            "tool_calls": [
                {
                    "id": f"call_loop_{step}",
                    "name": "get_order_status",
                    "args": {"order_id": "NNT9999"},
                }
            ],
        }

    tool_results = [json.loads(m["content"]) for m in messages if m.get("role") == "tool"]
    if not tool_results:
        calls = _propose_tool_calls(user_message)
        if calls:
            return {"content": "", "tool_calls": calls}
        return {
            "content": (
                "Shop NNT đã tiếp nhận câu hỏi của bạn. Hiện hệ thống Lab 1 hỗ trợ tra cứu đơn hàng "
                "(mã NNTxxxx) và kiểm tra tồn kho vợt/giày/cước."
            ),
            "tool_calls": [],
        }

    return {"content": _summarize_tool_results(tool_results), "tool_calls": []}
