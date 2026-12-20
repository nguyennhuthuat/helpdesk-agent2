from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SupportTriage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["classified", "insufficient_data", "out_of_scope"] = Field(
        description="classified nếu đủ thông tin, insufficient_data nếu thiếu dữ liệu, out_of_scope nếu ngoài phạm vi NNT"
)
    intent: Literal["order_lookup", "stock_check", "return_warranty", "product_policy_faq", "complaint_escalation"] | None = Field(
        default=None,
        description="Mục đích của khách hàng. Để null nếu không xác định được."
        )
    order_id: str | None = Field(default=None, pattern=r"^NNT\d{4}$", description="Mã đơn hàng dạng NNT + 4 chữ số (ví dụ: NNT1024). Để null nếu khách không cung cấp.")
    phone: str | None = Field(default=None, pattern=r"^0\d{9}$", description="Số điện thoại dạng 0 + 9 chữ số (ví dụ: 0123456789). Để null nếu khách không cung cấp.")
    reason: str = Field(max_length=500, description="Lý do triage. Tối đa 500 ký tự.")

    @model_validator(mode="after")
    def _check_consistency(self) -> SupportTriage:
        if self.status == "out_of_scope" and self.intent is not None:
            raise ValueError("Khi status='out_of_scope' thì intent phải là null.")
        if self.status == "classified" and self.intent is None:
            raise ValueError("Khi status='classified' thì intent không được để null.")
        if self.status == "insufficient_data" and (self.order_id is not None or self.phone is not None):
            raise ValueError(
                "Đã có order_id hoặc phone (chỉ cần 1 trong 2 là đủ), "
                "phải đặt status='classified' thay vì 'insufficient_data'."
            )
        return self


class HandoffRecord(BaseModel):
    """Hồ sơ bàn giao cho nhân viên thật (T15), lưu trong data/handoffs.json."""

    model_config = ConfigDict(extra="forbid")

    handoff_id: str = Field(pattern=r"^HO-\d{8}-\d{3}$", description="Mã hồ sơ dạng HO-YYYYMMDD-XXX")
    session_id: str = Field(min_length=1, description="Phiên chat cần nhân viên tiếp nhận")
    customer_phone: str | None = Field(default=None, pattern=r"^0\d{9}$", description="SĐT khách, null nếu chưa có")
    reason: Literal["complaint_escalation", "customer_request", "policy_violation", "budget_exceeded", "tool_error", "other"]
    summary: str = Field(min_length=10, max_length=500, description="Tóm tắt sự cố cho nhân viên")
    tool_history: list[dict] = Field(default_factory=list, description="Các tool bot đã gọi: tool, args, ok, error")
    priority: Literal["low", "normal", "high"] = "high"
    status: Literal["open", "in_progress", "closed"] = "open"
    created_at: str = Field(description="Thời điểm tạo, ISO 8601")
