"""Hai loại model cùng một giao diện chat(messages, tools, json_mode) -> Reply.

RealLLM gọi endpoint chuẩn OpenAI của khoá (Qwen). FakeLLM chạy offline bằng luật cứng,
giống chế độ mặc định của thư mục demos/ trên lớp: không cần mạng, kết quả lặp lại được.
Phần còn lại của agent không biết mình đang nói chuyện với model nào.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # chuỗi JSON đúng như model sinh, có thể sai cú pháp; harness tự parse


@dataclass
class Reply:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)

    def as_message(self) -> dict[str, Any]:
        msg: dict[str, Any] = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            msg["tool_calls"] = [
                {"id": c.id, "type": "function",
                 "function": {"name": c.name, "arguments": c.arguments}}
                for c in self.tool_calls
            ]
        return msg


def strip_thinking(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    return text.strip()


class RealLLM:
    def __init__(self):
        from openai import OpenAI

        base_url = os.getenv("LLM_BASE_URL")
        api_key = os.getenv("LLM_API_KEY")
        if not base_url or not api_key:
            raise RuntimeError("Thiếu LLM_BASE_URL hoặc LLM_API_KEY trong .env (xem .env.example)")
        self.model = os.getenv("LLM_MODEL", "Qwen-27B")
        self.temperature = float(os.getenv("LLM_TEMPERATURE", "0.2"))
        self.disable_thinking = os.getenv("QWEN_DISABLE_THINKING", "true").lower() == "true"
        self.json_mode_ok = os.getenv("LLM_JSON_MODE", "true").lower() == "true"
        self.client = OpenAI(base_url=base_url, api_key=api_key, timeout=120)
        self.name = f"real:{self.model}"

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             json_mode: bool = False) -> Reply:
        kwargs: dict[str, Any] = {"model": self.model, "messages": messages,
                                  "temperature": self.temperature}
        if tools:
            kwargs["tools"] = tools
        if json_mode and self.json_mode_ok:
            kwargs["response_format"] = {"type": "json_object"}
        if self.disable_thinking:
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        try:
            resp = self.client.chat.completions.create(**kwargs)
        except Exception as e:
            # Một số server (vLLM/SGLang cấu hình khác nhau) từ chối response_format hoặc
            # chat_template_kwargs. Bỏ tham số bị từ chối và thử lại một lần; lỗi khác thì ném ra.
            err = str(e).lower()
            dropped = False
            if "response_format" in kwargs and ("response_format" in err or "json" in err):
                kwargs.pop("response_format")
                self.json_mode_ok = False
                dropped = True
            if "extra_body" in kwargs and ("chat_template" in err or "enable_thinking" in err):
                kwargs.pop("extra_body")
                self.disable_thinking = False
                dropped = True
            if not dropped:
                raise
            resp = self.client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message
        calls = [ToolCall(id=c.id, name=c.function.name, arguments=c.function.arguments or "{}")
                 for c in (msg.tool_calls or [])]
        return Reply(content=strip_thinking(msg.content), tool_calls=calls)


# ---------------------------------------------------------------------------
# FakeLLM: model giả lập bằng regex, chỉ đủ thông minh cho các câu hỏi mẫu
# ---------------------------------------------------------------------------

BOOKING_IN_TEXT = re.compile(r"\bMT[\s\-]?\d{5}\b", re.IGNORECASE)
# (?<!\w) và (?!\d): không cắt số điện thoại ra từ giữa một mã khác, ví dụ "MT10234 0903..."
PHONE_IN_TEXT = re.compile(r"(?<!\w)(?:\+84[\s.\-]?|0)\d{2,3}[\s.\-]?\d{3}[\s.\-]?\d{3,4}(?!\d)")

INTENT_KEYWORDS = [
    ("complaint", ["khiếu nại", "trễ", "thái độ", "tệ", "bực"]),
    ("change_or_cancel", ["huỷ", "hủy", "dời", "đổi ngày", "hoàn tiền"]),
    ("tour_availability", ["còn chỗ", "chỗ trống", "lịch khởi hành", "còn slot"]),
    ("policy_question", ["chính sách", "trẻ em", "hành lý", "đặt cọc", "giấy tờ"]),
]


class FakeLLM:
    name = "fake:offline-rules"

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             json_mode: bool = False) -> Reply:
        user_text = next(m["content"] for m in messages if m["role"] == "user")
        if json_mode:
            return Reply(content=json.dumps(self._classify(user_text), ensure_ascii=False))
        return Reply(content="(FakeLLM chưa hỗ trợ gọi tool ở bước này)")

    def _classify(self, text: str) -> dict:
        low = text.lower()
        intent, reason = "out_of_scope", "không khớp loại yêu cầu nào của công ty du lịch"
        for name, words in INTENT_KEYWORDS:
            hit = next((w for w in words if w in low), None)
            if hit:
                intent, reason = name, f"tin nhắn có cụm '{hit}'"
                break
        bid = BOOKING_IN_TEXT.search(text)
        if intent == "out_of_scope" and bid:
            intent, reason = "booking_status", "khách nêu mã booking và hỏi về booking đó"
        phone = PHONE_IN_TEXT.search(text)
        return {"intent": intent,
                "order_id": bid.group(0) if bid else None,
                "phone": phone.group(0) if phone else None,
                "reason": reason}


def make_llm(real: bool):
    return RealLLM() if real else FakeLLM()
