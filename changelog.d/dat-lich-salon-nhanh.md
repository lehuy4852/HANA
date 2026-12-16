---
bump: patch
title: Salon booking panel loads all busy times in one request, no lag between taps
---
## vi
### Sửa lỗi
- **Khung đặt lịch trên web salon hết trễ khi bấm chọn.** Trước đây web hỏi máy chủ lần lượt từng thợ cho từng ngày, chọn "Thợ nào cũng được" phải hỏi khoảng 70 lần, và mỗi lần bấm lại hỏi lại. Nay web chỉ hỏi một lần lúc mở khung đặt lịch, sau đó bấm dịch vụ, thợ, ngày, giờ đều hiện ngay. Lúc bấm Xác nhận, web vẫn hỏi lại máy chủ để chắc giờ đó còn trống.

## en
### Fixed
- **The salon web booking panel no longer lags between taps.** It used to ask the server one stylist and one day at a time, about 70 requests for "any stylist", and again on every tap. It now asks once when the panel opens, and choosing a service, stylist, day or time shows at once. On Confirm it still asks the server again to make sure the time is free.
