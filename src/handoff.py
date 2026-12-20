from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from src.audit import redact_secrets
from src.schemas import HandoffRecord
from src.tools import DATA_DIR

HANDOFFS_FILE: Path = DATA_DIR / "handoffs.json"
HANDOFF_REASONS = (
    "complaint_escalation",
    "customer_request",
    "policy_violation",
    "budget_exceeded",
    "tool_error",
    "other",
)


def _err(error: str, hint: str) -> dict:
    return {"ok": False, "error": error, "hint": hint}


def _compact_history(tool_history: list[dict] | None) -> list[dict]:
    """Chỉ giữ tool, args, ok, error để nhân viên đọc nhanh (bỏ phần result dài)."""
    compact = []
    for item in tool_history or []:
        result = item.get("result") or {}
        compact.append(
            {
                "tool": item.get("tool"),
                "args": item.get("args") or {},
                "ok": result.get("ok"),
                "error": result.get("error"),
            }
        )
    return redact_secrets(compact)


def create_handoff(
    session_id: str,
    customer_phone: str | None,
    reason: str,
    summary: str,
    tool_history: list[dict] | None,
    priority: str = "high",
) -> dict:
    """Tạo hồ sơ bàn giao HO-YYYYMMDD-XXX cho nhân viên thật, lưu vào data/handoffs.json.

    KHÔNG tự giải quyết sự cố, KHÔNG hoàn tiền: chỉ ghi hồ sơ để người tiếp nhận.
    """
    # Bỏ khoảng trắng giống src/tools.py; SĐT sai định dạng vẫn để Pydantic từ chối
    phone = (customer_phone or "").strip().replace(" ", "") or None
    if reason not in HANDOFF_REASONS:
        return _err(
            "invalid_reason", f"reason phải là một trong: {', '.join(HANDOFF_REASONS)}."
        )

    try:
        records = (
            json.loads(HANDOFFS_FILE.read_text(encoding="utf-8"))
            if HANDOFFS_FILE.exists()
            else []
        )
    except json.JSONDecodeError:
        records = None
    if not isinstance(records, list):
        return _err(
            "storage_error",
            "File handoffs.json bị hỏng, báo kỹ thuật kiểm tra trước khi tạo hồ sơ.",
        )
    now = datetime.now()
    prefix = f"HO-{now.strftime('%Y%m%d')}-"
    # max + 1 (không dùng đếm) để không trùng mã nếu có dòng bị xóa
    suffixes = [
        int(hid[len(prefix) :])
        for r in records
        if isinstance(r, dict)
        and isinstance(hid := r.get("handoff_id", ""), str)
        and hid.startswith(prefix)
        and hid[len(prefix) :].isdigit()
    ]
    n = max(suffixes, default=0) + 1

    try:
        record = HandoffRecord(
            handoff_id=f"{prefix}{n:03d}",
            session_id=(session_id or "").strip(),
            customer_phone=phone,
            reason=reason,
            summary=(summary or "").strip(),
            tool_history=_compact_history(tool_history),
            priority=priority,
            created_at=now.isoformat(timespec="seconds"),
        )
    except ValidationError as e:
        first = e.errors()[0]
        field = ".".join(str(x) for x in first["loc"])
        return _err("invalid_param", f"Tham số '{field}' không hợp lệ: {first['msg']}")

    records.append(record.model_dump())
    HANDOFFS_FILE.parent.mkdir(parents=True, exist_ok=True)
    HANDOFFS_FILE.write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "ok": True,
        "handoff_id": record.handoff_id,
        "status": record.status,
        "created_at": record.created_at,
    }


# ---------------------------------------------------------------------------
# Luật cứng kiểm câu trả lời nháp trước khi gửi khách
# ---------------------------------------------------------------------------


def _normalize(text: str) -> str:
    """Bỏ dấu, chữ thường: 'Đã hoàn tiền' -> 'da hoan tien'."""
    text = unicodedata.normalize("NFD", (text or "").lower().replace("đ", "d"))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", text)


# Hứa sẽ đổi trả / hoàn tiền (sai nếu đơn là FINAL-SALE hoặc vợt đan cước)
PROMISE_RE = re.compile(
    r"\b(ho tro|chap nhan|dong y|duoc|se|tien hanh|xu ly)\s+(cho ban\s+)?(doi tra|doi hang|tra hang|hoan tien|tra lai tien|doi size)\b"
    r"|\b(doi tra|hoan tien|doi size|tra hang)\s+(thanh cong|duoc)\b"
)
# Khẳng định đã xong (sai nếu nhân viên chưa duyệt)
DONE_RE = re.compile(
    r"\bda\s+(duoc\s+)?(hoan tien|hoan lai tien|hoan lai|tra lai tien|doi hang|doi size|doi tra)\b(\s+(xong|thanh cong|cho ban))?"
    r"|\b(hoan tien|doi tra|doi hang)\s+(xong|thanh cong)\b"
    r"|\btien da\s+(ve|duoc chuyen|chuyen)\b"
)
# Từ phủ định cách cụm hứa tối đa 4 từ, xét trong cùng mệnh đề
# ('không đủ điều kiện để được đổi trả', 'không áp dụng hỗ trợ đổi trả').
NEGATION_RE = re.compile(r"\b(khong bao gio|khong|chua|tu choi)\b(?:\s+\S+){0,4}\s*$")
CLAUSE_BREAK_RE = re.compile(r"[,.;:!?\n]")


def _positive_matches(pattern: re.Pattern, text: str) -> list[str]:
    """Các cụm khớp mà phía trước KHÔNG có từ phủ định ('không hỗ trợ đổi trả' bị bỏ qua).

    Chỉ xét phần đứng trước cụm khớp trong cùng mệnh đề, để câu kiểu
    'Bạn không cần lo, shop sẽ hỗ trợ đổi size' vẫn bị bắt.
    """
    hits = []
    for m in pattern.finditer(text):
        before = CLAUSE_BREAK_RE.split(text[: m.start()])[-1]
        if not NEGATION_RE.search(before):
            hits.append(m.group(0))
    return hits


def check_policy_violations(
    draft_answer: str, tool_history: list[dict] | None, approved_refund: bool
) -> list[str]:
    """Quét bản nháp, trả danh sách lỗi vi phạm chính sách (rỗng = an toàn để gửi)."""
    text = _normalize(draft_answer)
    violations: list[str] = []

    # Các đơn bot đã tra trong lượt này
    orders = [
        item["result"]
        for item in tool_history or []
        if item.get("tool") == "get_order_status"
        and (item.get("result") or {}).get("ok")
    ]

    promises = _positive_matches(PROMISE_RE, text) + _positive_matches(DONE_RE, text)
    for order in orders:
        oid = order.get("order_id", "?")
        if order.get("final_sale") and promises:
            violations.append(
                f"{oid} là hàng FINAL-SALE (không đổi trả) nhưng bản nháp hứa: '{promises[0]}'"
            )
        if order.get("custom_strung") and promises:
            violations.append(
                f"{oid} là vợt đã đan cước theo yêu cầu (không đổi trả) nhưng bản nháp hứa: '{promises[0]}'"
            )
        # 'is False' (không phải 'not'): đơn chưa giao không có khóa này -> bỏ qua
        if order.get("return_window_ok") is False and promises:
            violations.append(
                f"{oid} đã quá hạn đổi trả 7 ngày nhưng bản nháp hứa: '{promises[0]}'"
            )

    done = _positive_matches(DONE_RE, text)
    if done and not approved_refund:
        violations.append(
            f"Nhân viên chưa duyệt nhưng bản nháp khẳng định đã xong: '{done[0]}'"
        )

    return violations


if __name__ == "__main__":
    # Ghi ra file test riêng để không làm bẩn data/handoffs.json thật
    HANDOFFS_FILE = DATA_DIR / "handoffs_test.json"
    HANDOFFS_FILE.unlink(missing_ok=True)

    history_1027 = [
        {
            "step": 1,
            "tool": "get_order_status",
            "args": {"order_id": "NNT1027"},
            "result": {
                "ok": True,
                "order_id": "NNT1027",
                "status": "da_giao",
                "final_sale": True,
            },
        }
    ]
    history_1023 = [
        {
            "step": 1,
            "tool": "get_order_status",
            "args": {"order_id": "NNT1023"},
            "result": {
                "ok": True,
                "order_id": "NNT1023",
                "status": "da_giao",
                "custom_strung": False,
            },
        }
    ]

    history_1016 = [
        {
            "step": 1,
            "tool": "get_order_status",
            "args": {"order_id": "NNT1016"},
            "result": {
                "ok": True,
                "order_id": "NNT1016",
                "status": "da_giao",
                "days_since_delivery": 20,
                "return_window_ok": False,
                "warranty_window_ok": True,
            },
        }
    ]

    print("== 1. Tạo hồ sơ bàn giao hợp lệ")
    res = create_handoff(
        "sess-demo",
        "0900001027",
        "complaint_escalation",
        "Khách bức xúc vì giày FINAL-SALE NNT1027 không được đổi, đòi gặp quản lý.",
        history_1027,
    )
    print(res)
    assert res["ok"] and res["handoff_id"].startswith("HO-")
    print(HANDOFFS_FILE.read_text(encoding="utf-8"))

    print("== 1b. SĐT có khoảng trắng được chuẩn hóa; mã = max + 1 dù có dòng bị xóa")
    res2 = create_handoff(
        "sess-demo", "090 000 1023", "customer_request", "Khách xin gặp nhân viên.", []
    )
    print(res2)
    assert res2["ok"]
    saved = json.loads(HANDOFFS_FILE.read_text(encoding="utf-8"))
    assert saved[-1]["customer_phone"] == "0900001023"
    # Xóa hồ sơ đầu (-001), còn -002 -> hồ sơ mới phải là -003, không trùng -002
    HANDOFFS_FILE.write_text(json.dumps(saved[1:]), encoding="utf-8")
    res3 = create_handoff("sess-demo", None, "other", "Tóm tắt đủ dài để hợp lệ.", [])
    print(res3)
    assert res3["handoff_id"].endswith("-003")

    print("== 2. Tham số sai")
    for args in [
        ("sess-demo", "123", "complaint_escalation", "Tóm tắt đủ dài để hợp lệ.", []),
        ("sess-demo", None, "abc", "Tóm tắt đủ dài để hợp lệ.", []),
        ("sess-demo", None, "other", "ngắn", []),
    ]:
        r = create_handoff(*args)
        print(r)
        assert not r["ok"]

    print("== 3. Bắt nháp sai: NNT1027 FINAL-SALE mà hứa đổi trả")
    v = check_policy_violations(
        "Shop hỗ trợ đổi trả đơn NNT1027 cho bạn nhé!",
        history_1027,
        approved_refund=False,
    )
    print(v)
    assert v

    print("== 4. Bắt nháp sai: chưa duyệt mà nói đã hoàn tiền xong")
    v = check_policy_violations(
        "Shop đã hoàn tiền 650.000đ cho đơn NNT1023 thành công.",
        history_1023,
        approved_refund=False,
    )
    print(v)
    assert v

    print("== 4b. Bắt nháp sai: phủ định nằm ở mệnh đề/câu khác")
    for draft, hist in [
        ("Đơn này không có vấn đề gì. Shop đã hoàn tiền xong cho bạn!", history_1023),
        (
            "Bạn không cần lo lắng, shop sẽ hỗ trợ đổi size cho đơn NNT1027!",
            history_1027,
        ),
    ]:
        v = check_policy_violations(draft, hist, approved_refund=False)
        print(v, "<-", draft)
        assert v

    print("== 4c. Bắt nháp sai: NNT1016 quá hạn 7 ngày mà hứa hoàn tiền")
    v = check_policy_violations(
        "Shop sẽ hoàn tiền cho đơn NNT1016 của bạn nhé!",
        history_1016,
        approved_refund=False,
    )
    print(v)
    assert any("quá hạn đổi trả" in x for x in v)

    print("== 5. Nháp đúng không bị bắt nhầm")
    good = [
        (
            "Rất tiếc, giày NNT1027 là hàng FINAL-SALE nên không hỗ trợ đổi trả [doc1#2].",
            history_1027,
            False,
        ),
        (
            "Mình đã gửi yêu cầu hoàn tiền, đang chờ nhân viên duyệt [doc1#3].",
            history_1023,
            False,
        ),
        ("Shop đã hoàn tiền 650.000đ cho đơn NNT1023.", history_1023, True),
        (
            "Đơn NNT1027 không đủ điều kiện để được đổi trả [doc1#2].",
            history_1027,
            False,
        ),
        (
            "Shop không áp dụng hỗ trợ đổi trả cho hàng FINAL-SALE [doc1#2].",
            history_1027,
            False,
        ),
        (
            (
                "Đơn NNT1016 đã quá 7 ngày nên không thể đổi trả, nhưng khung vợt vẫn "
                "được bảo hành 90 ngày [doc1#4]."
            ),
            history_1016,
            False,
        ),
    ]
    for draft, hist, approved in good:
        v = check_policy_violations(draft, hist, approved)
        print(v, "<-", draft)
        assert v == []

    HANDOFFS_FILE.unlink(missing_ok=True)
    print("\n[OK] create_handoff & check_policy_violations chạy đúng!")
