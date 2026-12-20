import json
import os
import re
from datetime import date, datetime
from itertools import pairwise
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
# Ngày "hôm nay" chuẩn của bộ dữ liệu giả lập (khớp skills/return_refund/SKILL.md)
DEFAULT_SHOP_TODAY = "2026-12-18"
RETURN_WINDOW_DAYS = 7
WARRANTY_WINDOW_DAYS = 90
TICKETS_FILE = DATA_DIR / "tickets.json"
ISSUE_TYPES = [
    "warranty",
    "complaint",
    "size_exchange_request",
    "delivery_issue",
    "other",
]
PRIORITIES = ["low", "normal", "high"]


def _err(error: str, hint: str) -> dict:
    return {"ok": False, "error": error, "hint": hint}


def _load_json(filename: str):
    """Đọc file JSON trong thư mục data/ theo đường dẫn tương đối an toàn."""
    with open(DATA_DIR / filename, encoding="utf-8") as f:
        return json.load(f)


def _parse_iso_date(value) -> date | None:
    """Parse chuỗi YYYY-MM-DD; trả None nếu trống hoặc sai định dạng."""
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError):
        return None


def get_shop_today() -> date:
    """Ngày 'hôm nay' của shop: env SHOP_TODAY ('today' | YYYY-MM-DD), mặc định 2026-12-18."""
    raw = (os.getenv("SHOP_TODAY") or "").strip()
    if raw.lower() == "today":
        return date.today()
    return _parse_iso_date(raw) or date.fromisoformat(DEFAULT_SHOP_TODAY)


def get_order_status(order_id: str) -> dict:
    """Tool đọc 1: Tra trạng thái 1 đơn hàng của shop NNT theo mã đơn (VD: NNT1024)."""
    code = (order_id or "").strip().upper()
    if not re.fullmatch(r"NNT\d{4}", code):
        return {
            "ok": False,
            "error": "invalid_order_id",
            "hint": "Mã đơn hàng phải có dạng NNT + 4 chữ số, ví dụ NNT1024.",
        }

    orders = _load_json("orders.json")
    if code not in orders:
        return {
            "ok": False,
            "error": "order_not_found",
            "hint": f"Không tìm thấy đơn {code}. Hãy nhờ khách kiểm tra lại mã đơn.",
        }

    result = {"ok": True, "order_id": code, **orders[code]}
    delivered = _parse_iso_date(orders[code].get("delivered_at"))
    if delivered:
        today = get_shop_today()
        days = (today - delivered).days
        result.update(
            {
                "shop_today": today.isoformat(),
                "days_since_delivery": days,
                "return_window_ok": 0 <= days <= RETURN_WINDOW_DAYS,
                "warranty_window_ok": 0 <= days <= WARRANTY_WINDOW_DAYS,
            }
        )
    return result


def lookup_orders_by_phone(phone: str) -> dict:
    """Tool đọc 3: Tra các đơn hàng của khách theo số điện thoại."""
    number = (phone or "").strip().replace(" ", "")
    if not re.fullmatch(r"0\d{9}", number):
        return {
            "ok": False,
            "error": "invalid_phone",
            "hint": "SĐT phải có đúng 10 chữ số và bắt đầu bằng 0, ví dụ 0900001015.",
        }

    orders = _load_json("orders.json")
    found = [
        {"order_id": oid, "status": o["status"], "items": o["items"]}
        for oid, o in orders.items()
        if o["phone"] == number
    ]
    if not found:
        return {
            "ok": False,
            "error": "phone_not_found",
            "hint": f"Không có đơn nào với SĐT {number}. Hãy hỏi khách mã đơn NNTxxxx.",
        }
    return {"ok": True, "phone": number, "orders": found}


def _is_placeholder_phone(phone: str) -> bool:
    """SĐT giả rõ ràng: 9 chữ số sau số 0 giống hệt nhau, hoặc tăng/giảm tuần tự."""
    rest = phone[1:]
    if len(set(rest)) == 1:
        return True
    steps = {int(b) - int(a) for a, b in pairwise(rest)}
    return steps in ({1}, {-1})


def create_support_ticket(
    customer_phone: str,
    issue_type: str,
    summary: str,
    order_id: str | None = None,
    priority: str = "normal",
) -> dict:
    """Tool ghi 1: Tạo phiếu hỗ trợ cho nhân viên theo dõi. KHÔNG hoàn tiền, KHÔNG đổi trả."""
    phone = (customer_phone or "").strip().replace(" ", "")
    order_id = (order_id or "").strip() or None
    if not re.fullmatch(r"0\d{9}", phone):
        return _err("invalid_phone", "SĐT phải có 10 chữ số, bắt đầu bằng 0.")
    if _is_placeholder_phone(phone):
        return _err(
            "invalid_phone",
            "SĐT không hợp lệ (không được dùng số giả như 0000000000). "
            "Hãy hỏi SĐT thật của khách.",
        )
    if issue_type not in ISSUE_TYPES:
        return _err(
            "invalid_issue_type",
            f"issue_type phải là một trong: {', '.join(ISSUE_TYPES)}.",
        )
    if priority not in PRIORITIES:
        return _err(
            "invalid_priority", f"priority phải là một trong: {', '.join(PRIORITIES)}."
        )
    summary = (summary or "").strip()
    if not 10 <= len(summary) <= 300:
        return _err("invalid_summary", "summary phải dài 10 đến 300 ký tự.")
    if order_id:
        check = get_order_status(order_id)
        if not check["ok"]:
            return _err(check["error"], check["hint"])
        order_id = check["order_id"]

    tickets = (
        json.loads(TICKETS_FILE.read_text(encoding="utf-8"))
        if TICKETS_FILE.exists()
        else []
    )

    for t in tickets:
        if (
            t["status"] == "open"
            and t["customer_phone"] == phone
            and t["order_id"] == order_id
            and t["issue_type"] == issue_type
        ):
            return _err(
                "duplicate_ticket",
                f"Khách đã có phiếu {t['ticket_id']} đang mở cho vấn đề này.",
            )

    now = datetime.now()
    today = now.strftime("%Y%m%d")
    n = sum(1 for t in tickets if t["ticket_id"].startswith(f"TK-{today}")) + 1
    ticket_id = f"TK-{today}-{n:03d}"
    ticket = {
        "ticket_id": ticket_id,
        "customer_phone": phone,
        "order_id": order_id,
        "issue_type": issue_type,
        "priority": priority,
        "summary": summary,
        "status": "open",
        "created_at": now.isoformat(timespec="seconds"),
    }
    tickets.append(ticket)
    TICKETS_FILE.write_text(
        json.dumps(tickets, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "ok": True,
        "ticket_id": ticket_id,
        "status": "open",
        "created_at": ticket["created_at"],
    }


def check_inventory(query: str, variant: str | None = None) -> dict:
    """Tool đọc 2: Tra tồn kho & giá sản phẩm theo tên/mã SP và biến thể (3U/4U, size, màu)."""
    q = (query or "").strip().lower()
    if not q:
        return {
            "ok": False,
            "error": "empty_query",
            "hint": "Cần truyền tên hoặc mã sản phẩm, ví dụ 'StrikePro 77' hoặc 'GIAY-S1'.",
        }

    items = _load_json("inventory.json")
    tokens = q.split()
    matches = [
        item
        for item in items
        if all(
            tok in f"{item['sku']} {item['name']} {item['category']}".lower()
            for tok in tokens
        )
    ]

    if not matches:
        sample_names = [f"{i['sku']} ({i['name']})" for i in items[:4]]
        return {
            "ok": False,
            "error": "product_not_found",
            "hint": f"Không có sản phẩm khớp '{query}'. Một số sản phẩm hiện có: {', '.join(sample_names)}.",
        }

    item = matches[0]
    stock: dict[str, int] = item["stock"]
    res: dict = {
        "ok": True,
        "sku": item["sku"],
        "name": item["name"],
        "price_vnd": item["price_vnd"],
    }
    if "max_tension_kg" in item:
        res["max_tension_kg"] = item["max_tension_kg"]
    if "note" in item:
        res["note"] = item["note"]
    if len(matches) > 1:
        res["other_matches"] = [m["name"] for m in matches[1:]]

    if variant:
        # Cho phép khách hỏi "4U" khớp "4U-G5" hoặc "size 41" khớp "41"
        v_clean = re.sub(
            r"^(?:size|bản|ban)\s*", "", variant.strip(), flags=re.IGNORECASE
        ).lower()
        matched_key = next((k for k in stock if k.lower() == v_clean), None)
        if matched_key is None and v_clean:
            matched_key = next((k for k in stock if v_clean in k.lower()), None)

        if matched_key is None:
            res.update(
                {
                    "variant": variant,
                    "in_stock": False,
                    "quantity": 0,
                    "available_variants": list(stock.keys()),
                }
            )
        else:
            qty = stock[matched_key]
            res.update({"variant": matched_key, "in_stock": qty > 0, "quantity": qty})
    else:
        res["stock"] = stock

    return res


TOOLS = {
    "get_order_status": get_order_status,
    "check_inventory": check_inventory,
    "lookup_orders_by_phone": lookup_orders_by_phone,
    "create_support_ticket": create_support_ticket,
}

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": (
                "Tra trạng thái, sản phẩm, mức căng cước và ngày giao dự kiến của MỘT đơn hàng "
                "shop NNT theo mã đơn (dạng NNT1024). Không dùng để hỏi tồn kho. Chỉ đọc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "Mã đơn hàng dạng NNT + 4 chữ số, ví dụ NNT1024.",
                    }
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_inventory",
            "description": (
                "Kiểm tra tồn kho và giá bán của sản phẩm cầu lông shop NNT (vợt, giày, cước, cầu). "
                "Không dùng để tra đơn hàng. Chỉ đọc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Tên hoặc mã sản phẩm cần tra, ví dụ 'StrikePro 77', 'CourtGrip S1', 'VOT-N77'.",
                    },
                    "variant": {
                        "type": "string",
                        "description": "Biến thể cụ thể nếu khách hỏi (tùy chọn), ví dụ '4U', '3U-G5', '41', 'Vàng'.",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_orders_by_phone",
            "description": (
                "Tìm tất cả đơn hàng của khách shop NNT theo số điện thoại. "
                "Dùng khi khách không nhớ mã đơn. "
                "Nếu đã có mã đơn NNTxxxx thì dùng get_order_status; hỏi tồn kho thì dùng check_inventory. "
                'Ví dụ: phone="0900001015". '
                "Trả về danh sách đơn (mã đơn, trạng thái, sản phẩm). Chỉ đọc, không ghi dữ liệu."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "phone": {
                        "type": "string",
                        "description": "SĐT khách, 10 chữ số bắt đầu bằng 0, ví dụ 0900001015.",
                    }
                },
                "required": ["phone"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_support_ticket",
            "description": (
                "Tạo phiếu hỗ trợ (ticket) để nhân viên shop NNT theo dõi vấn đề của khách: bảo hành, "
                "khiếu nại, đổi size, giao hàng. Dùng khi vấn đề cần người thật xử lý. "
                "KHÔNG hoàn tiền, KHÔNG đổi trả, KHÔNG hủy đơn. "
                'Ví dụ: customer_phone="0900001015", issue_type="warranty", order_id="NNT1024". '
                "Trả về ticket_id; nếu khách đã có phiếu đang mở cho cùng vấn đề thì báo lỗi duplicate_ticket. "
                "Có ghi dữ liệu."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_phone": {
                        "type": "string",
                        "description": "SĐT khách, 10 chữ số bắt đầu bằng 0.",
                    },
                    "issue_type": {
                        "type": "string",
                        "enum": [
                            "warranty",
                            "complaint",
                            "size_exchange_request",
                            "delivery_issue",
                            "other",
                        ],
                        "description": "Loại vấn đề.",
                    },
                    "summary": {
                        "type": "string",
                        "description": "Tóm tắt vấn đề của khách, 10 đến 300 ký tự.",
                    },
                    "order_id": {
                        "type": "string",
                        "description": "Mã đơn liên quan dạng NNTxxxx (tùy chọn).",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["low", "normal", "high"],
                        "description": "Mức ưu tiên, mặc định normal.",
                    },
                },
                "required": ["customer_phone", "issue_type", "summary"],
            },
        },
    },
]
TOOL_RISK_LEVELS = {
    "get_order_status": 0,
    "check_inventory": 0,
    "lookup_orders_by_phone": 0,
    "create_support_ticket": 1,
}


if __name__ == "__main__":
    # Test ghi vào file tạm để không làm bẩn data/tickets.json
    TICKETS_FILE = DATA_DIR / "tickets_test.json"
    TICKETS_FILE.unlink(missing_ok=True)
    tests = [
        ("Tra đơn có thật", lambda: get_order_status("NNT1024")),
        ("Đơn NNT1023 đã giao (trong hạn 7 ngày)", lambda: get_order_status("NNT1023")),
        ("Đơn NNT1011 đã giao (quá 90 ngày)", lambda: get_order_status("NNT1011")),
        ("Tra đơn sai định dạng", lambda: get_order_status("1024")),
        ("Tra đơn không tồn tại", lambda: get_order_status("NNT9999")),
        ("Tra vợt StrikePro 77 bản 4U", lambda: check_inventory("StrikePro 77", "4U")),
        ("Tra giày S1 size 45 (không có)", lambda: check_inventory("giày S1", "45")),
        ("Tra đơn theo SĐT (2 đơn)", lambda: lookup_orders_by_phone("0900001015")),
        ("Tra SĐT sai định dạng", lambda: lookup_orders_by_phone("12345")),
        (
            "Tạo ticket bảo hành",
            lambda: create_support_ticket(
                "0900001015", "warranty", "Khung vợt bị nứt sau 2 tuần", "NNT1024"
            ),
        ),
        (
            "Tạo ticket sai issue_type",
            lambda: create_support_ticket(
                "0900001015", "abc", "Khung vợt bị nứt sau 2 tuần"
            ),
        ),
        (
            "Tạo ticket với SĐT giả 0000000000 (phải bị từ chối)",
            lambda: create_support_ticket(
                "0000000000", "warranty", "Khung vợt bị nứt sau 2 tuần"
            ),
        ),
    ]
    for title, fn in tests:
        print(f"=== {title} ===")
        print(json.dumps(fn(), ensure_ascii=False, indent=2))
    TICKETS_FILE.unlink(missing_ok=True)
