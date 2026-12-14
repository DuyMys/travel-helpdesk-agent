"""Chạy 3 câu hỏi mẫu và lưu toàn bộ trace vào runs/buoi1.txt.

    python run_buoi1.py            # model giả lập, không cần API key
    python run_buoi1.py --real     # model thật theo .env
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from helpdesk.agent import run_agent
from helpdesk.llm import make_llm

QUESTIONS = [
    # 1 tool là đủ
    "Chào shop, mình là Lan, booking MT10234, sđt 0903.456.789. "
    "Cho mình hỏi đã thanh toán đủ chưa và mấy giờ xe đón?",
    # 2 tool nối nhau: tour_code của tool thứ hai lấy từ kết quả tool thứ nhất
    "Mình có booking MT10251. Tour đó đợt khởi hành 27/12/2026 còn chỗ cho thêm 2 người nữa không?",
    # mã không tồn tại: agent phải dừng và báo không làm được
    "Kiểm tra giúp mình booking MT99999 với, sđt 0912 000 111.",
]


def main() -> None:
    p = argparse.ArgumentParser(description="Chạy 3 câu hỏi mẫu của lab buổi 1")
    p.add_argument("--real", action="store_true", help="dùng model thật trong .env")
    p.add_argument("--budget", type=int, default=6, help="số bước tối đa mỗi câu")
    p.add_argument("--out", default="runs/buoi1.txt")
    a = p.parse_args()

    llm = make_llm(a.real)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []

    def log(s: str = "") -> None:
        print(s)
        lines.append(s)

    log("Helpdesk Agent Mây Trắng Travel - 3 câu hỏi mẫu")
    log(f"Thời điểm chạy: {datetime.now():%Y-%m-%d %H:%M:%S}")
    log(f"Model: {llm.name} | Ngân sách: {a.budget} bước | Bộ phát hiện lặp: bật")

    for i, q in enumerate(QUESTIONS, 1):
        log("")
        log("=" * 80)
        log(f"Câu {i}: {q}")
        log("-" * 80)
        r = run_agent(q, llm, budget=a.budget, log=log)
        log("-" * 80)
        log(f"stop_reason: {r.stop_reason} | số bước: {r.steps} | số lần gọi tool: {len(r.tool_calls)}")
        log(f"Trả lời: {r.answer}")

    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nĐã lưu {out}")


if __name__ == "__main__":
    main()
