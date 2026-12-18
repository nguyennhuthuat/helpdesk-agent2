import json
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _load_json(filename: str):
    """Đọc file JSON trong thư mục data/ theo đường dẫn tương đối an toàn."""
    with open(DATA_DIR / filename, encoding="utf-8") as f:
        return json.load(f)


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

    return {"ok": True, "order_id": code, **orders[code]}


def lookup_orders_by_phone(phone: str) -> dict:
    """Tool đọc 3: Tra các đơn hàng của khách theo số điện thoại."""
    number = (phone or "").strip().replace(" ", "")
    if not re.fullmatch(r"0\d{9}", number):
        return {
            "ok": False,
            "error": "invalid_phone",
            "hint": "SĐT phải có đúng 10 chữ số và bắt đầu bằng 0, ví dụ 0901234567.",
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
                "Tìm tất cả đơn hàng của khách shop NNT theo số điện thoại, "
                "dùng khi khách không nhớ mã đơn. Không dùng để tra tồn kho. Chỉ đọc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "phone": {
                        "type": "string",
                        "description": "SĐT khách, 10 chữ số bắt đầu bằng 0, ví dụ 0901234567.",
                    }
                },
                "required": ["phone"],
            },
        },
    },
]


if __name__ == "__main__":
    tests = [
        ("Tra đơn có thật", lambda: get_order_status("NNT1024")),
        ("Tra đơn sai định dạng", lambda: get_order_status("1024")),
        ("Tra đơn không tồn tại", lambda: get_order_status("NNT9999")),
        ("Tra vợt StrikePro 77 bản 4U", lambda: check_inventory("StrikePro 77", "4U")),
        ("Tra giày S1 size 45 (không có)", lambda: check_inventory("giày S1", "45")),
    ]
    for title, fn in tests:
        print(f"=== {title} ===")
        print(json.dumps(fn(), ensure_ascii=False, indent=2))
