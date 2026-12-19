from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re

from src.tools import DATA_DIR

MEMORY_DIR: Path = DATA_DIR / "memory"


def _sanitize_customer_id(customer_id: str) -> str:
    """Làm sạch định danh khách hàng (SĐT / mã khách) để tạo tên file JSON an toàn."""
    cleaned = re.sub(r"[^0-9A-Za-z_-]", "", (customer_id or "").strip())
    if not cleaned:
        raise ValueError("customer_id không hợp lệ hoặc để trống.")
    return cleaned


def _memory_path(customer_id: str) -> Path:
    return MEMORY_DIR / f"{_sanitize_customer_id(customer_id)}.json"


def save_fact(
    customer_id: str,
    key: str,
    value: str,
    source: str,
    date: str | None = None,
) -> dict:
    """Lưu hoặc cập nhật 1 fact của khách hàng kèm nguồn (source) và ngày (date)."""
    safe_id = _sanitize_customer_id(customer_id)
    clean_key = (key or "").strip()
    clean_value = str(value if value is not None else "").strip()
    clean_source = (source or "").strip()

    if not clean_key or not clean_value or not clean_source:
        raise ValueError("key, value và source đều không được để trống khi lưu fact.")

    fact_date = (date or "").strip() or datetime.now().strftime("%Y-%m-%d")
    fact = {
        "key": clean_key,
        "value": clean_value,
        "source": clean_source,
        "date": fact_date,
    }

    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    facts = get_customer_facts(safe_id)

    # Nếu key đã tồn tại thì cập nhật giá trị, nguồn và ngày mới nhất (upsert)
    updated = False
    for idx, existing in enumerate(facts):
        if existing.get("key") == clean_key:
            facts[idx] = fact
            updated = True
            break
    if not updated:
        facts.append(fact)

    payload = {
        "customer_id": safe_id,
        "updated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "facts": facts,
    }
    path = _memory_path(safe_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    return fact


def get_customer_facts(customer_id: str) -> list[dict]:
    """Đọc toàn bộ danh sách fact đã lưu của 1 khách hàng (trả [] nếu khách mới)."""
    try:
        path = _memory_path(customer_id)
    except ValueError:
        return []

    if not path.exists():
        return []

    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []

    if isinstance(raw, dict) and isinstance(raw.get("facts"), list):
        return raw["facts"]
    if isinstance(raw, list):
        return raw
    return []


def format_facts_for_prompt(customer_id: str) -> str:
    """Định dạng danh sách fact có nguồn & ngày thành đoạn văn bản nạp vào System Prompt."""
    facts = get_customer_facts(customer_id)
    if not facts:
        return ""

    safe_id = _sanitize_customer_id(customer_id)
    lines = [f"[Hồ sơ ghi nhớ khách hàng quay lại (customer_id={safe_id})]:"]
    for item in facts:
        lines.append(
            f"- {item.get('key')}: {item.get('value')} "
            f"(nguồn: {item.get('source')}, ngày: {item.get('date')})"
        )
    return "\n".join(lines)


def clear_customer_memory(customer_id: str) -> None:
    """Xóa toàn bộ bộ nhớ đã lưu của 1 khách hàng (dùng cho kiểm thử & reset eval)."""
    try:
        path = _memory_path(customer_id)
    except ValueError:
        return
    path.unlink(missing_ok=True)


if __name__ == "__main__":
    test_cid = "0900001015_test"
    clear_customer_memory(test_cid)

    try:
        print("=== [Phiên 1] Ghi nhớ thông tin khách hàng ===")
        f1 = save_fact(
            customer_id=test_cid,
            key="shoe_size",
            value="41",
            source="session:sess-phien-1",
            date="2026-12-18",
        )
        f2 = save_fact(
            customer_id=test_cid,
            key="preferred_tension_kg",
            value="10.5kg",
            source="order:NNT1024",
        )
        print("Đã lưu:", json.dumps([f1, f2], ensure_ascii=False, indent=2))

        print("\n=== [Phiên 2] Khách quay lại — Đọc lại fact từ ổ cứng ===")
        loaded = get_customer_facts(test_cid)
        assert len(loaded) == 2, f"Kỳ vọng 2 fact, nhận {len(loaded)}"
        assert loaded[0] == {
            "key": "shoe_size",
            "value": "41",
            "source": "session:sess-phien-1",
            "date": "2026-12-18",
        }, loaded[0]
        assert loaded[1]["source"] == "order:NNT1024" and bool(loaded[1]["date"]), loaded[1]

        prompt_block = format_facts_for_prompt(test_cid)
        print(prompt_block)
        assert "shoe_size: 41" in prompt_block
        assert "nguồn: session:sess-phien-1, ngày: 2026-12-18" in prompt_block

        # Kiểm chứng cập nhật (upsert) cùng key không tạo bản ghi trùng
        save_fact(
            customer_id=test_cid,
            key="shoe_size",
            value="42",
            source="session:sess-phien-2",
            date="2026-12-19",
        )
        updated_facts = get_customer_facts(test_cid)
        assert len(updated_facts) == 2 and updated_facts[0]["value"] == "42", updated_facts
        print("\n[OK] Kiểm chứng Phiên 1 -> Phiên 2 (đủ source & date) và Upsert thành công!")
    finally:
        clear_customer_memory(test_cid)
        assert get_customer_facts(test_cid) == []
