"""Schema Pydantic cho tính năng 1: phân loại ý định và trích mã booking, số điện thoại.

Schema là hợp đồng giữa model và code. Model trả JSON, Pydantic kiểm tra; sai ở field nào
thì lỗi ghi đúng tên field đó để gửi lại cho model sửa.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Intent = Literal[
    "booking_status",     # 1. tra cứu booking
    "tour_availability",  # 2. hỏi chỗ trống, lịch khởi hành
    "change_or_cancel",   # 3. đổi ngày, huỷ, hoàn tiền
    "policy_question",    # 4. hỏi chính sách
    "complaint",          # 5. khiếu nại
    "out_of_scope",       # không thuộc 5 loại trên
]

BOOKING_ID_RE = re.compile(r"^MT\d{5}$")
PHONE_RE = re.compile(r"^0\d{9}$")


class IntentResult(BaseModel):
    # extra="forbid": model bịa thêm field lạ thì báo lỗi, không lặng lẽ bỏ qua
    model_config = ConfigDict(extra="forbid")

    intent: Intent
    order_id: str | None = Field(
        default=None,
        description="Mã booking dạng MT + 5 chữ số, ví dụ MT10234. null nếu khách không nêu.",
    )
    phone: str | None = Field(
        default=None,
        description="Số điện thoại Việt Nam 10 số bắt đầu bằng 0. null nếu khách không nêu.",
    )
    reason: str = Field(description="Một câu ngắn giải thích vì sao chọn intent này")

    @field_validator("order_id", mode="before")
    @classmethod
    def normalize_order_id(cls, v):
        # Model thật đôi khi ghi null thành chuỗi "null" hoặc "None"
        if v is None or str(v).strip().lower() in ("", "null", "none"):
            return None
        # Khách hay gõ "mt 10234" hoặc "MT-10234"; chuẩn hoá trước rồi mới kiểm tra định dạng
        v = re.sub(r"[\s\-_.]", "", str(v)).upper()
        if not BOOKING_ID_RE.match(v):
            raise ValueError(f"order_id '{v}' sai định dạng, phải là MT + 5 chữ số")
        return v

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(cls, v):
        if v is None or str(v).strip().lower() in ("", "null", "none"):
            return None
        v = re.sub(r"[\s\-.()]", "", str(v))
        if v.startswith("+84"):
            v = "0" + v[3:]
        elif v.startswith("84") and len(v) == 11:
            v = "0" + v[2:]
        if not PHONE_RE.match(v):
            raise ValueError(f"phone '{v}' không phải số Việt Nam 10 chữ số")
        return v
