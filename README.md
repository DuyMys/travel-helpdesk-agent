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

## Chạy thử phân loại ý định (yêu cầu 02)

Cần Python 3.10 trở lên.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m helpdesk.intent "Booking MT10234, sđt 0903.456.789, mấy giờ xe đón?"
```

Lệnh trên dùng model giả lập, không cần mạng. Thêm `--real` để gọi model thật: copy `.env.example` thành `.env` rồi điền `LLM_API_KEY`.

## Chạy thử tool (yêu cầu 03)

Dữ liệu giả nằm trong `data/bookings.json` (5 booking) và `data/inventory.json` (4 tour, 10 đợt khởi hành). Hai tool chỉ đọc, không cần model và không cần mạng.

```
python -m helpdesk.tools booking MT10234 --phone 0903456789
python -m helpdesk.tools avail --destination "Đà Lạt" --date 2026-12-27
python -m helpdesk.tools schema
```

Lệnh cuối in tool schema mà agent sẽ gửi cho model ở yêu cầu 04.
