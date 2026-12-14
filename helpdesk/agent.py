"""Vòng lặp agent viết tay, dựa trên s1_03_agent_loop.py và s1_04_stop_conditions.py.

Một vòng gồm 5 chặng (slide "Vòng lặp AI Agent"):
  01 dựng ngữ cảnh       harness   messages
  02 chọn hành động      MODEL     llm.chat trả tool_calls hoặc câu trả lời cuối
  03 gọi tool            harness   execute_tool kiểm tra tên, schema rồi mới chạy
  04 ghi kết quả         harness   thêm tool message, ghi trace
  05 xét điều kiện dừng  harness   ngân sách, bộ phát hiện lặp, câu trả lời cuối
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import date

from .intent import classify_intent
from .loop_guard import LoopDetector
from .schemas import IntentResult
from .tools import execute_tool, tool_schemas

SYSTEM_PROMPT = """Bạn là nhân viên chăm sóc khách hàng của Mây Trắng Travel, công ty tour du lịch nội địa ở TP.HCM.
Hôm nay là {today}.
Quy tắc:
- Mọi thông tin về booking, giá, số chỗ PHẢI lấy từ tool. Không được tự bịa.
- Ngày truyền cho tool theo dạng YYYY-MM-DD.
- Nếu tool báo lỗi, đọc trường "hint" và làm theo; không gọi lại tool với đúng tham số cũ.
- Khi đã đủ thông tin, trả lời khách ngắn gọn bằng tiếng Việt, số tiền viết dạng 1.000.000đ."""

# Buổi 1 chưa có tool cho các loại này, nên chuyển người thay vì để model trả lời đoán
HUMAN_INTENTS = {"change_or_cancel", "policy_question", "complaint"}

@dataclass
class AgentResult:
    answer: str
    stop_reason: str
    steps: int
    intent: IntentResult | None
    tool_calls: list[dict] = field(default_factory=list)


def _short(obj, limit: int = 220) -> str:
    s = json.dumps(obj, ensure_ascii=False)
    return s if len(s) <= limit else s[:limit] + "..."


def _handoff(calls_log: list[dict]) -> str:
    """Dừng bất thường: báo cho khách và đưa kết quả dở dang cho nhân viên."""
    last = calls_log[-1]["result"] if calls_log else None
    detail = f" Kết quả gần nhất: {last.get('message', '')}" if isinstance(last, dict) else ""
    return "Mình chuyển yêu cầu sang nhân viên hỗ trợ để kiểm tra thêm." + detail


def run_agent(question: str, llm, budget: int = 6, max_seconds: float = 120,
              use_loop_guard: bool = True, log=print) -> AgentResult:
    started = time.monotonic()

    try:
        intent = classify_intent(llm, question, log=log)
    except Exception as e:
        log(f"  [lỗi model] {type(e).__name__}: {e}")
        return AgentResult("Hệ thống đang bận, mình chuyển bạn sang nhân viên hỗ trợ.",
                           "llm_error", 0, None)
    if intent is None:
        return AgentResult("Xin lỗi, mình chưa hiểu yêu cầu. Mình chuyển bạn sang nhân viên hỗ trợ.",
                           "needs_human", 0, None)
    log(f"  [intent] {intent.model_dump_json()}")

    if intent.intent == "out_of_scope":
        return AgentResult("Mình là trợ lý của Mây Trắng Travel, chỉ hỗ trợ được về tour và booking.",
                           "out_of_scope", 0, intent)
    if intent.intent in HUMAN_INTENTS:
        ref = f" (booking {intent.order_id})" if intent.order_id else ""
        return AgentResult(f"Yêu cầu loại {intent.intent}{ref} cần nhân viên xử lý. "
                           "Mình đã chuyển thông tin, nhân viên sẽ liên hệ bạn.",
                           "needs_human", 0, intent)

    user_content = (f"{question}\n\n[Thông tin đã trích: order_id={intent.order_id}, "
                    f"phone={intent.phone}]")
    messages = [{"role": "system", "content": SYSTEM_PROMPT.format(today=date.today().isoformat())},
                {"role": "user", "content": user_content}]
    guard = LoopDetector() if use_loop_guard else None
    schemas = tool_schemas()
    calls_log: list[dict] = []

    for step in range(1, budget + 1):
        if time.monotonic() - started > max_seconds:
            log(f"  [bước {step}] DỪNG, quá {max_seconds:.0f} giây")
            return AgentResult("Mình xử lý quá lâu. " + _handoff(calls_log),
                               "budget_exhausted", step - 1, intent, calls_log)
        try:
            reply = llm.chat(messages, tools=schemas)
        except Exception as e:
            log(f"  [bước {step}] lỗi model {type(e).__name__}: {e}")
            return AgentResult("Hệ thống đang bận. " + _handoff(calls_log),
                               "llm_error", step, intent, calls_log)
        messages.append(reply.as_message())

        if not reply.tool_calls:
            log(f"  [bước {step}] model trả lời cuối")
            return AgentResult(reply.content, "final_answer", step, intent, calls_log)

        for call in reply.tool_calls:
            log(f"  [bước {step}] model đề xuất {call.name}({call.arguments})")
            if guard:
                reason = guard.check_action(call.name, call.arguments)
                if reason:
                    log(f"  [bước {step}] DỪNG, {reason}")
                    return AgentResult(_handoff(calls_log), "loop_detected", step, intent, calls_log)
            obs = execute_tool(call.name, call.arguments)
            calls_log.append({"step": step, "tool": call.name, "args": call.arguments, "result": obs})
            log(f"  [bước {step}] observation: {_short(obs)}")
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(obs, ensure_ascii=False)})
            if guard:
                reason = guard.check_observation(obs)
                if reason:
                    log(f"  [bước {step}] DỪNG, {reason}")
                    return AgentResult(_handoff(calls_log), "loop_detected", step, intent, calls_log)

    log(f"  [hết ngân sách] đã dùng {budget}/{budget} bước mà chưa có câu trả lời")
    return AgentResult("Mình chưa xử lý xong trong giới hạn cho phép. " + _handoff(calls_log),
                       "budget_exhausted", budget, intent, calls_log)


if __name__ == "__main__":
    import argparse

    from .llm import make_llm

    p = argparse.ArgumentParser(description="Chạy agent cho một câu hỏi")
    p.add_argument("question")
    p.add_argument("--real", action="store_true", help="dùng model thật trong .env")
    p.add_argument("--budget", type=int, default=6, help="số bước tối đa")
    p.add_argument("--no-loop-guard", action="store_true", help="tắt bộ phát hiện lặp để so sánh")
    a = p.parse_args()
    r = run_agent(a.question, make_llm(a.real), budget=a.budget, use_loop_guard=not a.no_loop_guard)
    print(f"\nstop_reason={r.stop_reason} steps={r.steps}\n{r.answer}")
