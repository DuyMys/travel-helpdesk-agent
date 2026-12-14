# Helpdesk Agent cho Mây Trắng Travel

Agent trả lời khách hàng cho Mây Trắng Travel, một công ty lữ hành hư cấu ở TP.HCM bán tour nội địa ngắn ngày (Đà Lạt, Phú Quốc, Hà Giang, Cần Thơ).

## Doanh nghiệp

Mây Trắng Travel nhận đặt tour qua fanpage và hotline. Mỗi lần đặt tour sinh ra một booking có mã dạng `MT` + 5 chữ số (ví dụ `MT10234`), gắn với số điện thoại của người đặt. Mỗi tour có nhiều đợt khởi hành, mỗi đợt có số chỗ giới hạn (16 đến 25 chỗ tuỳ tour).

## 5 loại yêu cầu khách hay gửi

| # | Loại yêu cầu | Ví dụ tin nhắn | Intent |
|---|---|---|---|
| 1 | Tra cứu booking: đã xác nhận chưa, thanh toán đủ chưa, giờ và điểm đón | "Booking MT10234 của mình đã thanh toán đủ chưa, mấy giờ xe đón?" | `booking_status` |
| 2 | Hỏi chỗ trống và lịch khởi hành của tour | "Tour Đà Lạt đợt 27/12 còn chỗ cho 2 người không?" | `tour_availability` |
| 3 | Đổi ngày khởi hành, huỷ tour, hỏi hoàn tiền | "Mình muốn dời booking MT10260 sang tuần sau" | `change_or_cancel` |
| 4 | Hỏi chính sách: đặt cọc, trẻ em, hành lý, giấy tờ | "Bé 5 tuổi có phải mua vé không?" | `policy_question` |
| 5 | Khiếu nại về chuyến đi: hướng dẫn viên, khách sạn, xe đón trễ | "Xe đón trễ 1 tiếng mà không ai báo" | `complaint` |

Tin nhắn không thuộc 5 loại trên (hỏi thời tiết,...) được gán intent `out_of_scope`.

NOTE:
Trong yêu cầu 03, "đơn hàng" ở đây là booking, còn "tồn kho" là số chỗ còn trống của từng đợt khởi hành.

## Chạy thử phân loại ý định

Cần Python 3.10 trở lên.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m helpdesk.intent "Booking MT10234, sđt 0903.456.789, mấy giờ xe đón?"
```

Lệnh trên dùng model giả lập, không cần mạng. Thêm `--real` để gọi model thật: copy `.env.example` thành `.env` rồi điền `LLM_API_KEY`.

## Chạy thử tool

Dữ liệu giả nằm trong `data/bookings.json` (5 booking) và `data/inventory.json` (4 tour, 10 đợt khởi hành). Hai tool chỉ đọc, không cần model và không cần mạng.

```
python -m helpdesk.tools booking MT10234 --phone 0903456789
python -m helpdesk.tools avail --destination "Đà Lạt" --date 2026-12-27
python -m helpdesk.tools schema
```

Lệnh cuối in tool schema mà agent sẽ gửi cho model ở yêu cầu 04.

## Chạy thử vòng lặp agent

```
python -m helpdesk.agent "Booking MT10234, sđt 0903.456.789, mấy giờ xe đón?"
python -m helpdesk.agent "Mình có booking MT10251. Đợt 27/12/2026 còn chỗ cho thêm 2 người không?"
python -m helpdesk.agent "Kiểm tra booking MT99999"
python -m helpdesk.agent "Kiểm tra booking MT99999" --no-loop-guard --budget 8
```

Câu thứ ba dừng ở lần gọi tool trùng thứ 3 vì bộ phát hiện lặp. Câu cuối tắt bộ phát hiện lặp nên agent gọi tool 8 lần rồi mới dừng vì hết ngân sách bước.

| `stop_reason` | Khi nào |
|---|---|
| `final_answer` | Model không gọi tool nữa và trả câu trả lời |
| `budget_exhausted` | Hết số bước (mặc định 6) hoặc quá 120 giây |
| `loop_detected` | Cùng tool và tham số lần thứ 3, cùng kết quả 3 lần, hoặc 4 lần gọi liên tiếp không có thông tin mới |
| `needs_human` | Đổi/huỷ, chính sách, khiếu nại: chưa có tool nên chuyển nhân viên |
| `out_of_scope` | Tin nhắn không liên quan dịch vụ của công ty |
| `llm_error` | Không gọi được model, ví dụ server trả 504 |

## Chạy 3 câu hỏi mẫu

```
python run_buoi1.py            # model giả lập, ghi runs/buoi1.txt
python run_buoi1.py --real     # model thật theo .env
```

| Câu | Kiểm tra điều gì | Kết quả mong đợi |
|---|---|---|
| Booking MT10234 đã thanh toán đủ chưa, mấy giờ đón | Gọi 1 tool rồi trả lời | `final_answer` ở bước 2 |
| Booking MT10251, đợt 27/12/2026 còn chỗ cho thêm 2 người không | 2 tool nối nhau, `tour_code` lấy từ kết quả tool đầu | `final_answer` ở bước 3 |
| Kiểm tra booking MT99999 | Mã không tồn tại | Dừng và chuyển nhân viên, không bịa thông tin |

Output của lần chạy gần nhất nằm trong `runs/buoi1.txt`, ghi rõ model đã dùng ở dòng đầu.
