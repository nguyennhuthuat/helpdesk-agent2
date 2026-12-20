from __future__ import annotations

import argparse
import json
import uuid

from langgraph.checkpoint.memory import MemorySaver

from src.graph_agent import (
    LoopDetector,
    build_agent_graph,
    resume_approval,
    run_turn,
)

__all__ = ["LoopDetector", "run_agent"]


def run_agent(
    user_message: str,
    *,
    history_summary: str | None = None,
    budget: int = 6,
    fake: bool = False,
    demo_loop: bool = False,
    verbose: bool = True,
) -> dict:
    """Wrapper tương thích ngược cho chạy đơn lượt độc lập (dùng MemorySaver tạm)."""
    graph = build_agent_graph(checkpointer=MemorySaver())
    thread_id = f"oneshot-{uuid.uuid4().hex[:8]}"
    if history_summary:
        user_message = f"[Ngữ cảnh trước]: {history_summary}\n{user_message}"
    out = run_turn(
        thread_id,
        user_message,
        budget=budget,
        fake=fake,
        demo_loop=demo_loop,
        graph=graph,
    )
    if verbose:
        _print_turn_trace(out)
    return out


def _print_turn_trace(out: dict) -> None:
    """In tóm tắt Triage và các Tool đã gọi trong lượt để dễ theo dõi & quay demo."""
    triage = out.get("triage")
    if triage:
        print(
            f"[Triage] status={triage.get('status')} | intent={triage.get('intent')} "
            f"| order_id={triage.get('order_id')} | phone={triage.get('phone')}"
        )
    for tc in out.get("tool_calls", []):
        args_str = json.dumps(tc.get("args"), ensure_ascii=False)
        res_str = json.dumps(tc.get("result"), ensure_ascii=False)
        transport = tc.get("transport")
        label = f"Tool ({transport})" if transport else "Tool"
        print(f"[Step {tc.get('step')}] {label}: {tc.get('tool')}({args_str})")
        print(f"         Result: {res_str}")
    cc = out.get("citation_check")
    if cc:
        print(
            f"[Citation] ok={cc['ok']} | found={cc['found_citations']} "
            f"| invalid={cc['invalid_citations']} | retried={cc['retried']}"
        )
    vr = out.get("verifier_result")
    if vr:
        print(f"[Verifier] passed={vr.get('passed')} | action={vr.get('action')}")
    ho = out.get("handoff")
    if ho:
        print(f"[Handoff] handoff_id={ho.get('handoff_id')}")


def _prompt_hitl_approval(
    session_id: str,
    pending: dict,
    *,
    reviewer: str,
    budget: int,
    fake: bool,
) -> dict:
    """Hiển thị khung [A] Duyệt / [R] Từ chối khi đồ thị tạm dừng tại interrupt()."""
    args = pending.get("args") or {}
    print("\n" + "=" * 62)
    print("[CHỐT DUYỆT HITL - CẦN NHÂN VIÊN XÁC NHẬN TRƯỚC KHI GHI]")
    print(f"- Phiên chat : {session_id}")
    print(f"- Công cụ    : {pending.get('tool')}")
    print(f"- Mã đơn     : {args.get('order_id', 'N/A')}")
    if args.get("amount_vnd") is not None:
        print(f"- Số tiền    : {args.get('amount_vnd'):,}đ")
    if args.get("target_variant"):
        print(f"- Đổi sang   : {args.get('target_variant')}")
    print(f"- Lý do      : {args.get('reason', '')}")
    print("=" * 62)

    while True:
        raw_choice = input("Nhân viên chọn [A] Duyệt / [R] Từ chối: ").strip().lower()
        if raw_choice in {"a", "approve", "approved", "duyet", "duyệt"}:
            decision = "approved"
            break
        if raw_choice in {"r", "reject", "rejected", "tu choi", "từ chối"}:
            decision = "rejected"
            break
        print("Vui lòng nhập 'A' (Duyệt) hoặc 'R' (Từ chối).")

    note = input("Ghi chú kiểm duyệt (nhấn Enter để bỏ qua): ").strip()
    return resume_approval(
        session_id,
        decision=decision,
        reviewer=reviewer,
        note=note,
        budget=budget,
        fake=fake,
    )


def _handle_one_query(
    session_id: str,
    query: str,
    customer_id: str | None,
    *,
    budget: int,
    fake: bool,
    demo_loop: bool,
    reviewer: str,
) -> str | None:
    """Xử lý trọn vẹn 1 câu hỏi của khách (kể cả bước dừng duyệt HITL nếu có)."""
    out = run_turn(
        session_id,
        query,
        customer_id=customer_id,
        budget=budget,
        fake=fake,
        demo_loop=demo_loop,
    )
    _print_turn_trace(out)

    if out.get("interrupted"):
        resumed = _prompt_hitl_approval(
            session_id,
            out.get("pending_approval") or {},
            reviewer=reviewer,
            budget=budget,
            fake=fake,
        )
        print(f"\nTrợ lý ({resumed['stop_reason']}):\n{resumed['answer']}\n")
        return resumed.get("customer_id") or customer_id

    print(f"\nTrợ lý ({out['stop_reason']}):\n{out['answer']}\n")
    return out.get("customer_id") or customer_id


def main() -> None:
    parser = argparse.ArgumentParser(
        description="NNT Badminton Helpdesk Agent CLI (LangGraph Multi-turn + HITL)"
    )
    parser.add_argument(
        "--session",
        type=str,
        default=None,
        help="Mã phiên chat (thread_id) để nhớ hội thoại nhiều lượt (mặc định tự sinh).",
    )
    parser.add_argument(
        "--customer",
        type=str,
        default=None,
        help="Định danh khách hàng (thường là SĐT 10 số, ví dụ 0900001015).",
    )
    parser.add_argument(
        "--reviewer",
        type=str,
        default="staff_nnt",
        help="Tên nhân viên duyệt HITL (mặc định: staff_nnt).",
    )
    parser.add_argument("--fake", action="store_true", help="Chạy offline không gọi API thật.")
    parser.add_argument("--budget", type=int, default=6, help="Ngân sách bước tối đa (mặc định 6).")
    parser.add_argument(
        "--demo-loop",
        action="store_true",
        help="Dùng kèm --fake: giả lập kẹt lặp để kiểm chứng LoopDetector dừng ở lần thứ 3.",
    )
    parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="Chạy nhanh 1 câu hỏi (bỏ trống để vào chế độ chat nhiều lượt).",
    )
    args = parser.parse_args()

    session_id = args.session or f"sess-{uuid.uuid4().hex[:8]}"
    customer_id = args.customer

    # Chế độ 1 câu lệnh đơn (--query)
    if args.query is not None:
        query = args.query.strip()
        if not query:
            print("Vui lòng nhập nội dung cho --query.")
            raise SystemExit(1)
        print(f"[Session: {session_id} | Customer: {customer_id or 'guest'}]")
        print(f"Khách: {query}")
        _handle_one_query(
            session_id,
            query,
            customer_id,
            budget=args.budget,
            fake=args.fake,
            demo_loop=args.demo_loop,
            reviewer=args.reviewer,
        )
        return

    # Chế độ chat tương tác nhiều lượt
    print("=" * 62)
    print("NNT BADMINTON HELPDESK AGENT (Chế độ chat nhiều lượt)")
    print(f"Session : {session_id} | Customer: {customer_id or 'chưa định danh'}")
    print("Gõ 'exit' hoặc 'quit' để kết thúc phiên chat.")
    print("=" * 62)

    while True:
        try:
            query = input("Khách: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nKết thúc phiên chat. Tạm biệt!")
            break

        if not query:
            continue
        if query.lower() in {"exit", "quit", "q"}:
            print("Kết thúc phiên chat. Tạm biệt!")
            break

        customer_id = _handle_one_query(
            session_id,
            query,
            customer_id,
            budget=args.budget,
            fake=args.fake,
            demo_loop=args.demo_loop,
            reviewer=args.reviewer,
        )


if __name__ == "__main__":
    main()
