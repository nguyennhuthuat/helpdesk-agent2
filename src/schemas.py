from typing import Literal
from pydantic import BaseModel, Field, ConfigDict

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