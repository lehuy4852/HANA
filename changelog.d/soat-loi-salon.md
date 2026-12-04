---
bump: patch
title: Salon review fixes: safer salon web, no cross-device overwrite, stylist schedule fixes
---
## vi
### Bảo mật
- Chặn việc chèn mã độc qua tên thợ, tên dịch vụ và các ô chữ trên web salon.
- Link Zalo và Fanpage phải bắt đầu bằng https://.
- Ảnh và video tải lên được kiểm tra đúng loại file thật, giới hạn dung lượng chặt hơn.
- Tài khoản salon không còn tự bật được việc đưa web lên Google hay đổi giờ mở cửa của chủ.
### Sửa lỗi
- Hai máy cùng sửa web salon không còn ghi đè lên nhau (báo cần tải lại).
- Ô chọn thợ khi báo nghỉ đột xuất không còn tự nhảy về thợ đầu.
- Xoá ảnh chân dung thợ thì ảnh không tự hiện lại.
- Ngày nghỉ cố định trong tuần của thợ hiện đúng trên lịch đặt của khách.
- Bảng "Thợ hôm nay" tính đúng thợ rảnh khi lịch đã xong, giờ "Bận đến" mặc định hợp lý hơn.
- Nút đăng xuất hiện cả trên điện thoại; ẩn nút gọi khi salon chưa có số hotline.
## en
### Security
- Escape stylist names, services and other text on the salon web to block script injection.
- Zalo and Fanpage links must use https://.
- Uploads are checked by real file type with stricter size limits.
- Salon accounts can no longer enable Google indexing or change the owner's opening hours.
### Fixed
- Two devices editing the salon web no longer overwrite each other.
- Stylist picker for one-off leave keeps its selection.
- Deleted stylist portraits no longer come back.
- Weekly days off now show on the customer booking calendar.
- "Today's stylists" board counts finished bookings correctly; better default busy-until time.
- Logout shown on phones; call button hidden when there is no hotline.
