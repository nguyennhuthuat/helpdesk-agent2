import argparse
import json
import os
import re
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import ValidationError

from src.schemas import SupportTriage

load_dotenv()

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "").strip().lower()
if not LLM_PROVIDER:
    LLM_PROVIDER = "gemini" if os.getenv("GEMINI_API_KEY") else "fit"

if LLM_PROVIDER == "gemini":
    API_KEY = os.getenv("GEMINI_API_KEY")
    BASE_URL = os.getenv(
        "GEMINI_BASE_URL",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
    )
    MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
elif LLM_PROVIDER == "fit":
    API_KEY = os.getenv("FIT_API_KEY")
    BASE_URL = os.getenv("FIT_BASE_URL")
    MODEL_NAME = os.getenv("FIT_MODEL") or os.getenv("MODEL_NAME")
else:
    raise ValueError(f"LLM_PROVIDER khong hop le: {LLM_PROVIDER!r}. Chi chon 'gemini' hoac 'fit'.")

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    """Chỉ khởi tạo client gọi server thật khi KHÔNG chạy ở chế độ --fake."""
    global _client
    if _client is None:
        if not API_KEY or not BASE_URL or not MODEL_NAME:
            raise ValueError(
                f"Thieu API key / BASE_URL / MODEL cho provider '{LLM_PROVIDER}' trong .env!"
            )
        _client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    return _client

def build_system_prompt() -> str:
    schema_str = json.dumps(
        SupportTriage.model_json_schema(),
        ensure_ascii=False,
        indent=2,
    )
    return f"""
Bạn là bộ phân loại yêu cầu (Support Triage) ở cửa tiếp nhận của shop cầu lông NNT Badminton.

NHIỆM VỤ:
Đọc tin nhắn của khách hàng và trả về DUY NHẤT một JSON object hợp lệ theo JSON Schema bên dưới.
TUYỆT ĐỐI không viết lời mở đầu, không giải thích ngoài JSON, không bọc trong ```json ... ```.

1. NĂM NHÓM INTENT HỢP LỆ:
- order_lookup: Tra cứu trạng thái đơn hàng, hỏi đơn giao tới đâu rồi.
- stock_check: Hỏi tồn kho sản phẩm (vợt 3U/4U, size giày, loại cước, ống cầu còn hay hết).
- return_warranty: Yêu cầu đổi size giày, đổi trả sản phẩm, hoàn tiền hoặc bảo hành khung vợt.
- product_policy_faq: Tư vấn chọn vợt/mức căng cước, hỏi bảng giá, phí ship, chính sách đổi trả/bảo hành.
- complaint_escalation: Khiếu nại giao sai/hàng hư hỏng, hoặc khách yêu cầu gặp quản lý/nhân viên thật.

2. QUY TẮC CHỌN STATUS:
- "out_of_scope": Câu hỏi không liên quan đến cầu lông hay shop NNT (VD: thời tiết, làm toán, viết văn) -> để intent là null.
- "insufficient_data": Khách muốn tra đơn (order_lookup) hoặc đổi trả/bảo hành đơn cụ thể (return_warranty) NHƯNG không cung cấp cả order_id lẫn phone -> vẫn giữ đúng intent, đặt status là "insufficient_data".
- "classified": Các trường hợp rõ ràng, đủ thông tin để xử lý bước tiếp theo.

3. QUY TẮC TRÍCH XUẤT & CHUẨN HÓA THỰC THỂ:
- order_id: Chuẩn hóa về dạng NNT + 4 chữ số (VD: khách ghi "đơn 1024" hoặc "nnt1024" -> "NNT1024"). Nếu không có mã đơn hợp lệ -> null.
- phone: Chuẩn hóa thành đúng 10 chữ số bắt đầu bằng 0, bỏ dấu cách/gạch ngang (VD: "0901 234 567" -> "0901234567"). Nếu không có -> null.
- reason: 1 câu tiếng Việt ngắn gọn giải thích lý do phân loại.

4. VÍ DỤ MẪU:
Input: "Shop kiểm tra giúp mình đơn 1024 với, SĐT 0901 234 567"
Output: {{"status": "classified", "intent": "order_lookup", "order_id": "NNT1024", "phone": "0901234567", "reason": "Khách muốn tra cứu đơn hàng NNT1024 kèm số điện thoại."}}

Input: "Mình muốn đổi size giày mới mua"
Output: {{"status": "insufficient_data", "intent": "return_warranty", "order_id": null, "phone": null, "reason": "Khách muốn đổi size giày nhưng chưa cung cấp mã đơn hàng hoặc số điện thoại."}}

Input: "Thời tiết TP.HCM hôm nay sao rồi?"
Output: {{"status": "out_of_scope", "intent": null, "order_id": null, "phone": null, "reason": "Câu hỏi thời tiết nằm ngoài phạm vi hỗ trợ của shop NNT."}}

JSON SCHEMA BẮT BUỘC:
{schema_str}
""".strip()

def _fake_llm_reply(message: str, attempt: int, *, demo_retry: bool = False) -> str:
    """Giả lập câu trả lời của LLM khi chạy offline (--fake) để test schema & vòng retry."""
    if demo_retry and attempt == 1:
        # Cố tình trả sai enum intent và thiếu tiền tố NNT ở order_id để thử vòng retry
        return json.dumps(
            {
                "status": "classified",
                "intent": "sai_nhan_intent",
                "order_id": "1025",
                "phone": None,
                "reason": "Cố tình sai khuôn lần 1 để kiểm tra Pydantic validation.",
            },
            ensure_ascii=False,
        )

    lower = message.lower()

    # Trích order_id (chuẩn hóa về NNTxxxx)
    order_id = None
    m_nnt = re.search(r"\bNNT(\d{4})\b", message, re.IGNORECASE)
    if m_nnt:
        order_id = f"NNT{m_nnt.group(1)}"
    else:
        m_num = re.search(r"(?:đơn|don|mã|ma)\s*#?\s*(\d{4})\b", lower)
        if m_num:
            order_id = f"NNT{m_num.group(1)}"

    # Trích số điện thoại 10 chữ số (bỏ khoảng trắng/gạch nối nếu có)
    phone = None
    m_phone = re.search(r"\b0(?:\s|-)?\d{3}(?:\s|-)?\d{3}(?:\s|-)?\d{3}\b", message)
    if m_phone:
        phone = re.sub(r"\D", "", m_phone.group(0))

    if any(k in lower for k in ["khiếu nại", "giao nhầm", "trầy", "hư hỏng", "quản lý", "nhân viên thật"]):
        payload = {
            "status": "classified",
            "intent": "complaint_escalation",
            "order_id": order_id,
            "phone": phone,
            "reason": "Khách khiếu nại sự cố đơn hàng hoặc yêu cầu gặp nhân viên thật.",
        }
    elif any(k in lower for k in ["đổi size", "đổi trả", "hoàn tiền", "bảo hành", "chật", "gãy"]):
        status = "classified" if (order_id or phone) else "insufficient_data"
        payload = {
            "status": status,
            "intent": "return_warranty",
            "order_id": order_id,
            "phone": phone,
            "reason": "Khách yêu cầu đổi trả/bảo hành"
            + (" kèm mã đơn/SĐT." if status == "classified" else " nhưng thiếu mã đơn và SĐT."),
        }
    elif any(k in lower for k in ["kiểm tra", "đơn hàng", "đơn ", "giao tới đâu", "trạng thái"]):
        status = "classified" if (order_id or phone) else "insufficient_data"
        payload = {
            "status": status,
            "intent": "order_lookup",
            "order_id": order_id,
            "phone": phone,
            "reason": "Khách muốn tra cứu đơn hàng"
            + (" kèm thông tin định danh." if status == "classified" else " nhưng chưa cung cấp mã đơn hay SĐT."),
        }
    elif any(k in lower for k in ["còn hàng", "còn không", "tồn kho", "size ", "3u", "4u"]):
        payload = {
            "status": "classified",
            "intent": "stock_check",
            "order_id": order_id,
            "phone": phone,
            "reason": "Khách hỏi tình trạng tồn kho vợt/giày/phụ kiện cầu lông.",
        }
    elif any(k in lower for k in ["vợt", "giày", "cước", "cầu lông", "đan", "giá", "ship", "chính sách", "nnt"]):
        payload = {
            "status": "classified",
            "intent": "product_policy_faq",
            "order_id": order_id,
            "phone": phone,
            "reason": "Khách hỏi tư vấn sản phẩm hoặc chính sách của shop NNT.",
        }
    else:
        payload = {
            "status": "out_of_scope",
            "intent": None,
            "order_id": None,
            "phone": phone,
            "reason": "Câu hỏi nằm ngoài phạm vi hỗ trợ của shop cầu lông NNT.",
        }

    return json.dumps(payload, ensure_ascii=False)


def classify_message(
    message: str,
    max_retries: int = 2,
    *,
    fake: bool = False,
    demo_retry: bool = False,
) -> SupportTriage:
    messages = [
        {"role": "system", "content": build_system_prompt()},
        {"role": "user", "content": message},
    ]

    for attempt in range(1, max_retries + 2):
        if fake:
            raw_text = _fake_llm_reply(message, attempt, demo_retry=demo_retry)
        else:
            resp = _get_client().chat.completions.create(
                model=MODEL_NAME,
                messages=messages,
                max_tokens=2048,
            )
            raw_text = (resp.choices[0].message.content or "").strip()

        try:
            return SupportTriage.model_validate_json(raw_text)
        except ValidationError as err:
            print(f"[Lần {attempt} lỗi]: {err}")
            if attempt == max_retries + 1:
                raise ValueError(f"That bai sau {attempt} lan thu.") from err

            else:  # output sai
                messages.append({"role": "assistant", "content": raw_text})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Output không hợp lệ, vui lòng chỉ trả về DUY NHẤT một JSON object hợp lệ "
                            f"theo JSON Schema đã cho. Lỗi: {err}"
                        ),
                    }
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chạy thử phân loại SupportTriage (Nhiệm vụ 02)")
    parser.add_argument("--fake", action="store_true", help="Chạy model giả lập offline không cần gọi server")
    parser.add_argument(
        "--demo-retry",
        action="store_true",
        help="Dùng kèm --fake: cố tình trả sai lần 1 để xem Pydantic báo lỗi và tự sửa ở lần 2",
    )
    args = parser.parse_args()

    samples = [
        "Shop kiểm tra giúp mình đơn NNT1024 giao tới đâu rồi, SĐT 0901234567",
        "Vợt NNT StrikePro 77 bản 4U còn hàng không shop?",
        "Mình muốn đổi size giày đơn 1025 bị chật",
        "Thời tiết TP.HCM hôm nay nắng hay mưa?",
    ]
    for text in samples:
        print("Khách:", text)
        result = classify_message(text, fake=args.fake, demo_retry=args.demo_retry)
        print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
        print("-" * 50)