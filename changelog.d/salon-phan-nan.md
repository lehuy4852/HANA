---
bump: minor
title: "Salon account: Page complaints are handed to a person, with an alert on /salon and a Zalo group slot"
---
## vi
### Thêm mới
- Trợ lý trực Page của salon nhận ra khách phàn nàn (chê dịch vụ, chê thái độ, đòi làm lại hay hoàn tiền, dọa đánh giá xấu) và câu phải để người trả lời. Trợ lý không tự xử lý: Hana gửi khách một câu xin lỗi hoặc báo chờ (salon tự sửa được), dừng trợ lý ở cuộc chat đó và hiện báo động đỏ ở Tổng quan của trang salon, mỗi khách tối đa một báo động trong 30 phút.
- Chỗ nối nhóm Zalo nhận báo động trong Cài đặt của trang salon (chỉ chủ Hana nối). Khi đã nối, Hana tự gửi báo động theo mẫu cố định vào nhóm bằng nick Zalo của salon; trợ lý trực Page không có quyền gửi gì ra ngoài.
## en
### Added
- A salon's Page assistant recognises complaints (bad result, rude staff, asking for a redo or refund, threatening a bad review) and messages that need a person. The assistant does not handle them itself: Hana sends the customer a holding line the salon can edit, takes the assistant out of that chat and shows a red alert on the salon's Overview, at most one alert per customer per 30 minutes.
- A slot in the salon's Settings for the Zalo group that receives the alerts (only Hana's owner plugs it in). Once plugged in, Hana posts each alert to the group from the salon's Zalo nick with a fixed template; the Page assistant itself still cannot send anything outside the chat.
