"""Tính năng 1: phân loại ý định ra JSON đúng schema IntentResult.

Quy trình giống Demo 1.1: gọi model ở JSON mode, Pydantic kiểm tra, sai thì gửi lại
thông báo lỗi kèm schema cho model sửa, tối đa max_retries lần. Hết lượt mà vẫn sai thì
trả None để harness chuyển cho người, thay vì đoán intent bằng substring.
"""
from __future__ import annotations

import json
import re

from pydantic import ValidationError

from .llm import strip_thinking
from .schemas import IntentResult

SYSTEM_PROMPT = """Bạn là bộ phân loại tin nhắn cho helpdesk của Mây Trắng Travel (công ty tour du lịch nội địa).
Chỉ trả về MỘT object JSON đúng schema sau, không thêm chữ nào khác:
{schema}

Ý nghĩa intent:
- booking_status: hỏi trạng thái booking, thanh toán, giờ/điểm đón
- tour_availability: hỏi tour còn chỗ, lịch khởi hành, giá
- change_or_cancel: đổi ngày, huỷ tour, hoàn tiền
- policy_question: hỏi chính sách đặt cọc, trẻ em, hành lý, giấy tờ
- complaint: khiếu nại về chuyến đi, hướng dẫn viên, khách sạn, xe
- out_of_scope: không liên quan dịch vụ du lịch của công ty
order_id là mã booking dạng MT + 5 chữ số. phone là số điện thoại của khách. Không có thì để null."""


def _extract_json(text: str) -> dict:
    text = strip_thinking(text)
    m = re.search(r"\{.*\}", text, re.DOTALL)  # model hay bọc JSON trong ```json ... ```
    if not m:
        raise ValueError("không tìm thấy object JSON trong câu trả lời")
    return json.loads(m.group(0))


def classify_intent(llm, message: str, max_retries: int = 2, log=print) -> IntentResult | None:
    schema = json.dumps(IntentResult.model_json_schema(), ensure_ascii=False)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT.format(schema=schema)},
        {"role": "user", "content": message},
    ]
    for attempt in range(1, max_retries + 2):
        reply = llm.chat(messages, json_mode=True)
        try:
            return IntentResult.model_validate(_extract_json(reply.content))
        except (ValueError, ValidationError) as e:
            log(f"  [intent] lần {attempt} sai schema: {e}".replace("\n", " | "))
            messages.append({"role": "assistant", "content": reply.content})
            messages.append({"role": "user", "content":
                             f"JSON vừa rồi không hợp lệ: {e}\nHãy trả lại đúng schema, chỉ JSON."})
    return None


if __name__ == "__main__":
    import argparse

    from .llm import make_llm

    p = argparse.ArgumentParser(description="Thử phân loại ý định một câu")
    p.add_argument("message")
    p.add_argument("--real", action="store_true", help="dùng model thật trong .env")
    a = p.parse_args()
    r = classify_intent(make_llm(a.real), a.message)
    print(r.model_dump_json(indent=2) if r else "Không phân loại được, chuyển nhân viên")
