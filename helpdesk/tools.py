"""Tính năng 2: hai Tool chỉ đọc trên dữ liệu JSON giả.

lookup_booking      tra đơn hàng: tra một booking theo mã, đối chiếu số điện thoại
check_availability  tra tồn kho: số chỗ còn trống của các đợt khởi hành

Tham số của mỗi tool khai báo bằng Pydantic. Từ đó sinh tool schema gửi cho model,
và execute_tool dùng chính model đó để kiểm tra tham số trước khi chạy.
Lỗi luôn trả về dạng dict có "hint" để model biết bước tiếp theo, không ném exception.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .schemas import BOOKING_ID_RE, PHONE_RE

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

STATUS_VI = {
    "confirmed": "đã xác nhận",
    "deposit_paid": "đã đặt cọc, chưa thanh toán đủ",
    "pending_payment": "chờ thanh toán",
    "completed": "đã đi xong",
    "cancelled": "đã huỷ",
}


def _load(name: str) -> list[dict]:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _fold(s: str) -> str:
    """'Đà Lạt', 'da lat', 'ĐÀ LẠT' đều thành 'da lat'."""
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower().strip()


def _normalize_phone(v: str) -> str:
    v = re.sub(r"[\s\-.()]", "", v)
    if v.startswith("+84"):
        v = "0" + v[3:]
    elif v.startswith("84") and len(v) == 11:
        v = "0" + v[2:]
    return v


class LookupBookingArgs(BaseModel):
    """Tra một booking tour theo mã booking. Dùng khi khách hỏi trạng thái, thanh toán, giờ và điểm đón."""
    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(description="Mã booking dạng MT + 5 chữ số, ví dụ MT10234")
    phone: str | None = Field(default=None, description="Số điện thoại khách cung cấp, để đối chiếu chủ booking")

    @field_validator("order_id")
    @classmethod
    def check_order_id(cls, v: str) -> str:
        v = re.sub(r"[\s\-_.]", "", v).upper()
        if not BOOKING_ID_RE.match(v):
            raise ValueError("order_id phải có dạng MT + 5 chữ số")
        return v

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = _normalize_phone(v)
        if not PHONE_RE.match(v):
            raise ValueError("phone phải là số Việt Nam 10 chữ số")
        return v


def lookup_booking(order_id: str, phone: str | None = None) -> dict[str, Any]:
    booking = next((b for b in _load("bookings.json") if b["booking_id"] == order_id), None)
    if booking is None:
        return {"ok": False, "error": "not_found",
                "message": f"Không có booking {order_id} trong hệ thống.",
                "hint": "Đừng tra lại cùng mã. Hỏi khách kiểm tra lại mã trong email xác nhận, "
                        "hoặc chuyển nhân viên."}
    if phone and phone != booking["phone"]:
        # Không lộ thông tin booking cho người không chứng minh được là chủ booking
        return {"ok": False, "error": "phone_mismatch",
                "message": "Số điện thoại không khớp với booking.",
                "hint": "Không tiết lộ chi tiết booking. Đề nghị khách dùng số điện thoại đã đặt tour."}
    tour = next((t for t in _load("inventory.json") if t["tour_code"] == booking["tour_code"]), {})
    return {
        "ok": True,
        "booking_id": booking["booking_id"],
        "customer_name": booking["customer_name"],
        "tour_code": booking["tour_code"],
        "tour_name": tour.get("tour_name", booking["tour_code"]),
        "departure_date": booking["departure_date"],
        "pax": booking["pax"],
        "status": STATUS_VI.get(booking["status"], booking["status"]),
        "total_vnd": booking["total_vnd"],
        "remaining_vnd": booking["total_vnd"] - booking["paid_vnd"],
        "pickup": booking["pickup"],
    }


class CheckAvailabilityArgs(BaseModel):
    """Xem số chỗ còn trống của tour theo mã tour hoặc điểm đến, có thể lọc theo ngày khởi hành."""
    model_config = ConfigDict(extra="forbid")

    tour_code: str | None = Field(default=None, description="Mã tour, ví dụ DL3N2D")
    destination: str | None = Field(default=None, description="Điểm đến, ví dụ 'Đà Lạt'")
    departure_date: date | None = Field(default=None, description="Ngày khởi hành dạng YYYY-MM-DD")


def check_availability(tour_code: str | None = None, destination: str | None = None,
                       departure_date: date | None = None) -> dict[str, Any]:
    if not tour_code and not destination:
        return {"ok": False, "error": "missing_argument",
                "message": "Cần tour_code hoặc destination.",
                "hint": "Hỏi khách muốn đi đâu, hoặc lấy tour_code từ kết quả lookup_booking."}
    all_tours = _load("inventory.json")
    tours = all_tours
    if tour_code:
        tours = [t for t in tours if t["tour_code"] == tour_code.strip().upper()]
    if destination:
        q = _fold(destination)
        tours = [t for t in tours if q in _fold(t["destination"]) or _fold(t["destination"]) in q]
    if not tours:
        names = ", ".join(f"{t['destination']} ({t['tour_code']})" for t in all_tours)
        return {"ok": False, "error": "tour_not_found",
                "message": "Không có tour khớp yêu cầu.",
                "hint": f"Công ty chỉ có các tour: {names}."}
    result = []
    for t in tours:
        deps = t["departures"]
        if departure_date:
            deps = [d for d in deps if d["date"] == departure_date.isoformat()]
        result.append({
            "tour_code": t["tour_code"],
            "tour_name": t["tour_name"],
            "price_vnd": t["price_vnd"],
            "departures": [{"date": d["date"], "seats_left": d["seats_total"] - d["seats_booked"]}
                           for d in deps],
        })
    if departure_date and not any(r["departures"] for r in result):
        return {"ok": False, "error": "no_departure_on_date",
                "message": f"Không có đợt khởi hành ngày {departure_date.isoformat()}.",
                "hint": "Gọi lại không kèm departure_date để xem các ngày có tour."}
    return {"ok": True, "tours": result}


TOOLS: dict[str, tuple[Callable[..., dict], type[BaseModel]]] = {
    "lookup_booking": (lookup_booking, LookupBookingArgs),
    "check_availability": (check_availability, CheckAvailabilityArgs),
}


def tool_schemas() -> list[dict]:
    """Tool schema chuẩn OpenAI, sinh từ docstring và model Pydantic của từng tool."""
    out = []
    for name, (_, args_model) in TOOLS.items():
        params = args_model.model_json_schema()
        params.pop("title", None)
        params.pop("description", None)
        out.append({"type": "function", "function": {
            "name": name,
            "description": (args_model.__doc__ or "").strip(),
            "parameters": params,
        }})
    return out


def execute_tool(name: str, raw_args: str | dict) -> dict[str, Any]:
    """Harness chạy tool: kiểm tra tên, parse JSON, kiểm tra schema, rồi mới gọi hàm."""
    if name not in TOOLS:
        return {"ok": False, "error": "unknown_tool",
                "message": f"Không có tool tên '{name}'.",
                "hint": f"Chỉ được dùng: {', '.join(TOOLS)}."}
    fn, args_model = TOOLS[name]
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        parsed = args_model.model_validate(args)
    except json.JSONDecodeError as e:
        return {"ok": False, "error": "bad_json", "message": str(e),
                "hint": "arguments phải là một object JSON hợp lệ."}
    except ValidationError as e:
        return {"ok": False, "error": "invalid_arguments",
                "message": "; ".join(f"{'.'.join(map(str, x['loc'])) or 'arguments'}: {x['msg']}"
                                     for x in e.errors()),
                "hint": "Sửa tham số theo schema của tool rồi gọi lại."}
    return fn(**parsed.model_dump())


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description="Gọi thử tool như harness sẽ gọi")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("booking", help="lookup_booking")
    b.add_argument("order_id")
    b.add_argument("--phone")
    a = sub.add_parser("avail", help="check_availability")
    a.add_argument("--tour-code")
    a.add_argument("--destination")
    a.add_argument("--date", help="YYYY-MM-DD")
    sub.add_parser("schema", help="in tool schema gửi cho model")
    ns = p.parse_args()

    if ns.cmd == "schema":
        out = tool_schemas()
    elif ns.cmd == "booking":
        out = execute_tool("lookup_booking", {"order_id": ns.order_id, "phone": ns.phone})
    else:
        args = {k: v for k, v in {"tour_code": ns.tour_code, "destination": ns.destination,
                                  "departure_date": ns.date}.items() if v is not None}
        out = execute_tool("check_availability", args)
    print(json.dumps(out, ensure_ascii=False, indent=2))
