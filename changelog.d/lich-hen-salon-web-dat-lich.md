---
bump: minor
title: Salon booking book with a public booking web on the salon's own domain and spoken alerts
---
## vi
### Thêm mới
- **Sổ lịch hẹn salon (trang /lich-hen).** Lịch xếp theo từng thợ, theo ngày. Lễ tân thêm lịch khách gọi điện hay đến thẳng, bấm Đã đến / Đã làm xong / Không đến / Huỷ, dời giờ hoặc đổi thợ. Hana không cho xếp trùng giờ của một thợ.
- **Web đặt lịch của salon chạy ngay trên Hana.** Web nằm ở /w/<salon>/ và trên tên miền riêng của salon (ngoctranhair.vn). Giờ trống lấy thẳng từ sổ lịch hẹn: khách đặt trên web thì lịch vào Hana ngay, lễ tân ghi lịch trong Hana thì web tự báo giờ đó đã kín. Tên miền salon chỉ mở được web salon, không vào được trang quản trị. Web nháp tạm ẩn khỏi Google cho tới khi salon chốt web (bật "cho_google").
- **Giọng đọc AI báo lịch mới.** Khách đặt trên web thì máy quầy kêu chuông rồi đọc thành lời tên khách, dịch vụ, giờ, thợ, và nhắc lại mỗi 2 phút cho tới khi lễ tân bấm "Đã nghe". Chuông Hana và thông báo đẩy lên điện thoại cũng báo cùng lúc.

## en
### Added
- **Salon booking book (the /lich-hen page).** Bookings laid out per stylist, per day. Reception adds phone and walk-in bookings, marks Arrived / Done / No-show / Cancelled, moves a time or a stylist. Hana refuses to double-book a stylist.
- **The salon's booking web runs on Hana.** It lives at /w/<salon>/ and on the salon's own domain (ngoctranhair.vn). Free times come straight from the booking book: a web booking lands in Hana at once, and a booking reception writes in Hana shows as taken on the web. The salon domain opens the salon web only, never the admin pages. A draft web stays hidden from search engines until the salon turns "cho_google" on.
- **Spoken alerts for new bookings.** A web booking makes the reception computer chime and read out the customer, service, time and stylist, repeating every 2 minutes until someone presses "Heard". The Hana bell and phone push notify at the same time.
