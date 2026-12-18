from __future__ import annotations

import argparse
import json
from collections.abc import Callable

from src.fake_llm import call_fake_llm
from src.llm_client import get_llm
from src.schemas import SupportTriage
from src.tools import TOOL_SCHEMAS, TOOLS
from src.triage import classify_message

AGENT_SYSTEM_PROMPT = """
Bạn là trợ lý chăm sóc khách hàng của shop cầu lông NNT Badminton.
Quy tắc bắt buộc:
- Luôn trả lời bằng tiếng Việt lịch sự, ngắn gọn, chính xác.
- Khi cần kiểm tra đơn hàng hoặc tồn kho/giá sản phẩm, BẮT BUỘC gọi Tool để lấy dữ liệu thật, không tự bịa số liệu.
- Nếu Tool báo không tìm thấy đơn hàng hoặc hết hàng, hãy báo trung thực theo đúng kết quả Tool (kèm gợi ý nếu có), KHÔNG cố gọi lặp lại cùng một lệnh y hệt.
""".strip()


# ---------------------------------------------------------------------------
# 1. Bộ phát hiện lặp (dựa trên s1_04)
# ---------------------------------------------------------------------------
class LoopDetector:
    """Theo dõi 2 tín hiệu lặp: trùng (tool, tham số) hoặc trùng kết quả liên tiếp."""

    def __init__(self, max_repeat: int = 3) -> None:
        self.max_repeat = max_repeat
        self.action_counts: dict[tuple[str, str], int] = {}
        self.recent_observations: list[str] = []

    def is_repeated_action(self, tool_name: str, args: dict) -> bool:
        args_key = json.dumps(args, sort_keys=True, ensure_ascii=False)
        key = (tool_name, args_key)
        self.action_counts[key] = self.action_counts.get(key, 0) + 1
        return self.action_counts[key] >= self.max_repeat

    def is_repeated_observation(self, obs_text: str) -> bool:
        self.recent_observations.append(obs_text)
        if len(self.recent_observations) < self.max_repeat:
            return False
        return len(set(self.recent_observations[-self.max_repeat :])) == 1


# ---------------------------------------------------------------------------
# 2. Các hàm trợ giúp nhỏ — mỗi hàm làm đúng 1 việc
# ---------------------------------------------------------------------------
def _make_result(
    answer: str,
    stop_reason: str,
    steps: int,
    triage: SupportTriage | None,
    tool_history: list[dict],
) -> dict:
    """Đóng gói kết quả trả về theo 1 khuôn thống nhất."""
    return {
        "answer": answer,
        "stop_reason": stop_reason,
        "steps": steps,
        "triage": triage.model_dump() if triage is not None else None,
        "tool_calls": tool_history,
    }


def _check_triage_gate(triage: SupportTriage, log: Callable[[str], None]) -> dict | None:
    """Cửa vào: nếu câu hỏi ngoài phạm vi hoặc thiếu dữ liệu thì dừng ngay (0 bước)."""
    if triage.status == "out_of_scope":
        log("[Stop] reason=out_of_scope | steps=0")
        return _make_result(
            answer=(
                "Xin lỗi, mình là trợ lý của shop cầu lông NNT Badminton nên chỉ hỗ trợ các câu hỏi về "
                "vợt, giày, phụ kiện cầu lông và đơn hàng của shop nhé!"
            ),
            stop_reason="out_of_scope",
            steps=0,
            triage=triage,
            tool_history=[],
        )

    if triage.status == "insufficient_data":
        log("[Stop] reason=insufficient_data | steps=0")
        return _make_result(
            answer=(
                "Để shop NNT kiểm tra chính xác cho bạn, vui lòng cung cấp thêm mã đơn hàng "
                "(dạng NNTxxxx, ví dụ NNT1024) hoặc số điện thoại đặt hàng nhé!"
            ),
            stop_reason="insufficient_data",
            steps=0,
            triage=triage,
            tool_history=[],
        )

    return None


def _call_real_llm(messages: list[dict]) -> dict:
    """Gọi LLM thật (Gemini / FIT Qwen) kèm danh sách TOOL_SCHEMAS."""
    resp = get_llm().chat_completion(
        messages=messages,
        tools=TOOL_SCHEMAS,
        max_tokens=2048,
    )
    msg = resp.choices[0].message
    tool_calls = []
    for tc in msg.tool_calls or []:
        try:
            args = json.loads(tc.function.arguments or "{}")
        except json.JSONDecodeError:
            args = None
        tool_calls.append({"id": tc.id, "name": tc.function.name, "args": args})

    return {
        "content": (msg.content or "").strip(),
        "tool_calls": tool_calls,
    }


def _build_assistant_message(reply: dict) -> dict:
    """Tạo message `assistant` chuẩn (chỉ giữ role, content, tool_calls) để lưu lịch sử."""
    return {
        "role": "assistant",
        "content": reply["content"] or None,
        "tool_calls": [
            {
                "id": c["id"],
                "type": "function",
                "function": {
                    "name": c["name"],
                    "arguments": json.dumps(
                        c["args"] if isinstance(c["args"], dict) else {},
                        ensure_ascii=False,
                    ),
                },
            }
            for c in reply["tool_calls"]
        ],
    }


def _execute_one_tool(name: str, args: dict) -> dict:
    """Chạy đúng 1 Tool an toàn: chặn ảo giác tên tool và lỗi sai tham số."""
    if name not in TOOLS:
        return {
            "ok": False,
            "error": "unknown_tool",
            "hint": f"Tool '{name}' không tồn tại. Chỉ được gọi: {list(TOOLS.keys())}.",
        }
    if not isinstance(args, dict):
        return {
            "ok": False,
            "error": "invalid_arguments",
            "hint": f"Tham số gọi {name} phải là một JSON object (dict).",
        }
    try:
        return TOOLS[name](**args)
    except TypeError as err:
        return {"ok": False, "error": "invalid_arguments", "hint": f"Sai tham số gọi {name}: {err}"}
    except Exception as err:  # noqa: BLE001
        return {
            "ok": False,
            "error": "tool_execution_error",
            "hint": f"Lỗi khi chạy {name}: {err}. Hãy kiểm tra lại kiểu dữ liệu tham số (dùng chuỗi thay vì số).",
        }


def _run_tool_calls(
    tool_calls: list[dict],
    step: int,
    messages: list[dict],
    detector: LoopDetector,
    triage: SupportTriage,
    tool_history: list[dict],
    log: Callable[[str], None],
) -> dict | None:
    """Chạy toàn bộ Tool mà model đề xuất trong 1 bước; trả kết quả dừng nếu phát hiện lặp."""
    for call in tool_calls:
        name, args = call["name"], call["args"]
        log(f"[Tool Call] {name}({json.dumps(args, ensure_ascii=False)})")

        # Chặn lặp tín hiệu 1: gọi trùng (tool, args)
        if detector.is_repeated_action(name, args):
            log(f"[Stop] reason=loop_detected (lặp {name} lần thứ {detector.max_repeat}) -> chuyển nhân viên!")
            return _make_result(
                answer=(
                    "Hệ thống phát hiện thao tác tra cứu bị lặp lại mà chưa có thông tin mới. "
                    "Mình đã dừng xử lý tự động và chuyển yêu cầu này sang nhân viên shop NNT hỗ trợ bạn trực tiếp!"
                ),
                stop_reason="loop_detected",
                steps=step,
                triage=triage,
                tool_history=tool_history,
            )

        # Harness thực thi Tool và đóng gói Observation
        result = _execute_one_tool(name, args)
        obs_text = json.dumps(result, ensure_ascii=False)
        log(f"[Tool Result] {obs_text}")

        tool_history.append({"step": step, "tool": name, "args": args, "result": result})
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": obs_text})

        # Chặn lặp tín hiệu 2: 3 kết quả trả về liên tiếp giống hệt nhau
        if detector.is_repeated_observation(obs_text):
            log("[Stop] reason=repeated_observation -> chuyển nhân viên!")
            return _make_result(
                answer=(
                    "Hệ thống nhận kết quả tra cứu trùng lặp liên tiếp nên đã dừng lại. "
                    "Nhân viên shop NNT sẽ tiếp nhận và hỗ trợ bạn ngay!"
                ),
                stop_reason="repeated_observation",
                steps=step,
                triage=triage,
                tool_history=tool_history,
            )

    return None


# ---------------------------------------------------------------------------
# 3. Hàm chính: Vòng lặp Agent gọn đúng 1 vòng for duy nhất!
# ---------------------------------------------------------------------------
def run_agent(
    user_message: str,
    *,
    history_summary: str | None = None,
    budget: int = 6,
    fake: bool = False,
    demo_loop: bool = False,
    verbose: bool = True,
) -> dict:
    """Chạy Helpdesk Agent: Triage -> Vòng lặp tối đa `budget` bước có LoopDetector."""

    def log(msg: str) -> None:
        if verbose:
            print(msg)

    # Bước 0: Phân loại cửa vào bằng Pydantic SupportTriage
    try:
        triage = classify_message(user_message, history_summary=history_summary, fake=fake)
    except ValueError as err:
        log(f"[Stop] reason=triage_failed | steps=0 | err={err}")
        return _make_result(
            answer=(
                "Xin lỗi, hệ thống chưa thể phân loại chính xác yêu cầu của bạn. "
                "Bạn vui lòng nhắn lại ngắn gọn hơn hoặc chờ nhân viên shop hỗ trợ nhé!"
            ),
            stop_reason="triage_failed",
            steps=0,
            triage=None,
            tool_history=[],
        )
    log(
        f"[Triage] status={triage.status} | intent={triage.intent} "
        f"| order_id={triage.order_id} | phone={triage.phone}"
    )
    if early_stop := _check_triage_gate(triage, log):
        return early_stop

    # Đưa kết quả phân loại đã chuẩn hóa từ Triage vào ngữ cảnh hệ thống cho Agent
    triage_context = (
        f"\n\n[Thông tin Triage đã chuẩn hóa] intent={triage.intent}, "
        f"order_id={triage.order_id}, phone={triage.phone}"
    )
    messages: list[dict] = [
        {"role": "system", "content": AGENT_SYSTEM_PROMPT + triage_context},
        {"role": "user", "content": user_message},
    ]
    detector = LoopDetector(max_repeat=3)
    tool_history: list[dict] = []

    # Vòng lặp chính (đúng 1 vòng for duy nhất!)
    for step in range(1, budget + 1):
        log(f"\n--- Step {step}/{budget} ---")
        reply = (
            call_fake_llm(messages, user_message, step, demo_loop=demo_loop)
            if fake
            else _call_real_llm(messages)
        )

        # Không gọi thêm Tool -> hoàn thành!
        if not reply["tool_calls"]:
            log(f"[Stop] reason=completed | steps={step}")
            return _make_result(reply["content"], "completed", step, triage, tool_history)

        # Lưu đề xuất gọi Tool của AI vào lịch sử, rồi Harness chạy từng Tool
        messages.append(_build_assistant_message(reply))
        if loop_stop := _run_tool_calls(
            reply["tool_calls"], step, messages, detector, triage, tool_history, log
        ):
            return loop_stop

    # Hết ngân sách bước mà vẫn chưa có câu trả lời cuối
    log(f"[Stop] reason=budget_exceeded | steps={budget}")
    return _make_result(
        answer=(
            f"Xin lỗi, trợ lý đã chạm giới hạn tối đa {budget} bước xử lý mà chưa hoàn tất câu trả lời. "
            "Mình đã ghi nhận các thông tin tra được để nhân viên shop NNT hỗ trợ tiếp cho bạn!"
        ),
        stop_reason="budget_exceeded",
        steps=budget,
        triage=triage,
        tool_history=tool_history,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chạy NNT Helpdesk Agent (Nhiệm vụ 04)")
    parser.add_argument("--fake", action="store_true", help="Chạy offline không gọi API thật")
    parser.add_argument("--budget", type=int, default=6, help="Ngân sách bước tối đa (mặc định 6)")
    parser.add_argument(
        "--demo-loop",
        action="store_true",
        help="Dùng kèm --fake: giả lập kẹt lặp để kiểm chứng LoopDetector dừng ở lần thứ 3",
    )
    parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="Câu hỏi của khách hàng (bỏ trống để nhập từ bàn phím)",
    )
    args = parser.parse_args()

    query = args.query if args.query is not None else input("Nhập câu hỏi của khách hàng: ").strip()
    if not query:
        print("Vui lòng nhập câu hỏi của khách hàng.")
        raise SystemExit(1)

    print(f"Khách: {query}")
    out = run_agent(query, budget=args.budget, fake=args.fake, demo_loop=args.demo_loop)
    print(f"\n[Trả lời cuối ({out['stop_reason']})]:\n{out['answer']}")
