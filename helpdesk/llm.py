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
        # Một số server không trả id cho tool call; tự đặt id để ghép đúng tool result
        calls = [ToolCall(id=c.id or f"call_{i}", name=c.function.name,
                          arguments=c.function.arguments or "{}")
                 for i, c in enumerate(msg.tool_calls or [])]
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
        return self._act(user_text, messages)

    def _act(self, goal: str, messages: list[dict]) -> Reply:
        """Chọn hành động tiếp theo từ goal và các observation đã có, như một model thật.

        Cố ý mô phỏng một điểm yếu hay gặp: khi tra booking không thấy, model "cứng đầu"
        tra lại đúng mã đó thay vì đọc hint. Đây là kịch bản để bộ phát hiện lặp bắt được.
        """
        results = self._tool_results(messages)
        step = sum(1 for m in messages if m["role"] == "assistant") + 1
        bid = BOOKING_IN_TEXT.search(goal)
        phone = PHONE_IN_TEXT.search(goal)
        date = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", goal)
        iso = f"{date.group(3) or '2026'}-{int(date.group(2)):02d}-{int(date.group(1)):02d}" if date else None

        if bid:
            order_id = re.sub(r"[\s\-]", "", bid.group(0)).upper()
            bookings = [r for n, _, r in results if n == "lookup_booking"]
            if not bookings or not bookings[-1].get("ok"):
                args = {"order_id": order_id}
                if phone:
                    args["phone"] = re.sub(r"[\s.\-]", "", phone.group(0))
                return self._call(step, "lookup_booking", args)
            b = bookings[-1]
            avail = [r for n, _, r in results if n == "check_availability"]
            if iso and not avail:
                return self._call(step, "check_availability",
                                  {"tour_code": b["tour_code"], "departure_date": iso})
            return Reply(content=self._answer_booking(b, avail[-1] if avail else None, goal))

        dest = next((d for d in ["Đà Lạt", "Phú Quốc", "Hà Giang", "Cần Thơ"]
                     if d.lower() in goal.lower()), None)
        avail = [r for n, _, r in results if n == "check_availability"]
        if dest and not avail:
            args = {"destination": dest}
            if iso:
                args["departure_date"] = iso
            return self._call(step, "check_availability", args)
        if avail:
            return Reply(content=self._answer_availability(avail[-1]))
        return Reply(content="Bạn cho mình xin mã booking (dạng MT + 5 số) hoặc điểm đến bạn quan tâm nhé.")

    @staticmethod
    def _call(step: int, name: str, args: dict) -> Reply:
        return Reply(tool_calls=[ToolCall(id=f"call_{step}", name=name,
                                          arguments=json.dumps(args, ensure_ascii=False))])

    @staticmethod
    def _tool_results(messages: list[dict]) -> list[tuple[str, dict, dict]]:
        """Ghép mỗi ToolMessage với lời gọi tương ứng qua tool_call_id."""
        pending: dict[str, tuple[str, dict]] = {}
        out = []
        for m in messages:
            for c in m.get("tool_calls") or []:
                pending[c["id"]] = (c["function"]["name"], json.loads(c["function"]["arguments"]))
            if m["role"] == "tool" and m["tool_call_id"] in pending:
                name, args = pending[m["tool_call_id"]]
                out.append((name, args, json.loads(m["content"])))
        return out

    @staticmethod
    def _vnd(n: int) -> str:
        return f"{n:,}".replace(",", ".") + "đ"

    def _answer_booking(self, b: dict, avail: dict | None, goal: str) -> str:
        d = b["departure_date"].split("-")
        text = (f"Chào anh/chị {b['customer_name']}, booking {b['booking_id']} là tour {b['tour_name']}, "
                f"khởi hành {d[2]}/{d[1]}/{d[0]}, {b['pax']} khách, trạng thái: {b['status']}. ")
        if b["remaining_vnd"] == 0:
            text += f"Anh/chị đã thanh toán đủ {self._vnd(b['total_vnd'])}. "
        else:
            text += (f"Tổng tiền {self._vnd(b['total_vnd'])}, còn phải thanh toán "
                     f"{self._vnd(b['remaining_vnd'])}. ")
        text += f"Điểm đón: {b['pickup']}."
        if avail is not None:
            if not avail.get("ok"):
                text += f" Về chỗ trống: {avail.get('message')}"
            else:
                dep = avail["tours"][0]["departures"][0]
                want = re.search(r"thêm (\d+)", goal)
                need = int(want.group(1)) if want else 1
                ok = "đủ" if dep["seats_left"] >= need else "không đủ"
                text += (f" Đợt {dep['date']} còn {dep['seats_left']} chỗ, {ok} cho thêm {need} người "
                         f"(giá {self._vnd(avail['tours'][0]['price_vnd'])}/người).")
        return text

    def _answer_availability(self, avail: dict) -> str:
        if not avail.get("ok"):
            return f"{avail.get('message')} {avail.get('hint', '')}".strip()
        lines = []
        for t in avail["tours"]:
            deps = ", ".join(f"{d['date']}: còn {d['seats_left']} chỗ" for d in t["departures"])
            lines.append(f"{t['tour_name']} ({self._vnd(t['price_vnd'])}/người): {deps}")
        return "Lịch khởi hành và chỗ trống: " + "; ".join(lines) + "."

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
