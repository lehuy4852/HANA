# Nhật ký cập nhật

***Tiếng Việt** · [English](CHANGELOG.en.md)*

Lịch sử phiên bản Hana. Bản mới nhất ở trên cùng. Xem ngay trong app tại **Cài đặt → Cập nhật**.

Định dạng: mỗi phiên bản là một khối `## [x.y.z] - ngày`, bên dưới nhóm thay đổi theo `### Thêm mới / Sửa lỗi / Cải thiện / Bảo mật`.

## [1.2.0] - 2026-12-02
### Thêm mới
- **Trang nhân sự đủ 8 tab chạy thật.** Hộp thư (xem khách nhắn gì và AI trả lời ra sao, trả lời thay AI, trả lại cho AI, "Sửa câu này & dạy lại"), Nhóm trực (đúng phần "Bot trả lời ai" của khung Sửa bot), Lịch gửi tin (hằng tuần hoặc một lần, gửi ngay, bỏ một lần, nhật ký đã gửi; gửi đúng nguyên văn, tối đa 10 nơi mỗi lịch), Thông báo tạm thời có ngày hết hạn (hết hạn tự gỡ khỏi trợ lý), Chat huấn luyện (AI chỉ đề xuất, bấm Áp dụng mới lưu) và Lịch sử thay đổi của team cho trưởng team. Mỗi tab theo đúng ô quyền chủ đã tích.

## [1.1.1] - 2026-12-02
### Cải thiện
- **Trang nhân sự theo bố cục mới.** Cột trái có trợ lý của team (đang trực hay đang tắt) và người trong team; khung phải rộng với hàng tab Hộp thư, Chat huấn luyện, Nhóm trực, Lời dặn, Tài liệu, Lịch gửi tin, Chat thử, Lịch sử. Tab nào chưa được cấp quyền thì ẩn, tab đang làm ghi "sắp có". Lời dặn còn dính câu chat thừa ở đầu thì có dòng nhắc xoá.

## [1.1.0] - 2026-12-02
### Thêm mới
- **Phân quyền nhân sự.** Nâng cao > Phân quyền nhân sự: tạo team trong từng bộ não, giao bot cho team, thêm nhân sự (trưởng team hoặc thành viên) và tích từng quyền cho từng người. Nhân sự đăng nhập ở `/staff`, chỉ thấy bot của team mình và chỉ làm được những gì chủ đã tích. Mọi trang khác bị chặn. Khoá, đổi mật khẩu, đổi team hay xoá là người đó bị đăng xuất ngay.
- **Mức dùng có tiền theo ngày.** Ba ô mới ở đầu: đã tiêu từ đầu kỳ (tiền và token), trung bình mỗi ngày, dự kiến cả tháng so với giá gói.
- **Mức dùng theo từng trợ lý.** Bảng mới: mỗi trợ lý tốn bao nhiêu token, bao nhiêu tiền quy đổi, mỗi ngày bao nhiêu, chiếm bao nhiêu phần trăm và bao nhiêu tiền của gói tháng. Bot trực Zalo/Fanpage tính vào trợ lý làm bộ não của nó.

## [1.0.1] - 2026-12-01
### Thêm mới
- **Nút Đăng nhập tài khoản Claude.** Đăng nhập kiểu thường để Hana thấy và dùng được các kết nối đã gắn trên claude.ai (Facebook Ads, Google Drive, Pancake...).
### Sửa lỗi
- **Thanh bên hiện đủ mục.** Nhóm Nâng cao không còn bị cắt sau Terminal, thấy lại Cài đặt, Link chia sẻ, Tài khoản.

## [1.0.0] - 2026-12-01
### Thêm mới
- **Trang chủ việc làm sẵn.** Mở Hana là thấy ô gõ việc và các thẻ việc hay dùng: báo cáo đơn, viết bài đăng, xem hiệu quả quảng cáo, theo dõi trang đối thủ, tóm tắt video, trả lời khách.
- **Thanh bên gọn còn năm mục.** Trang chủ, Trò chuyện, Đội AI, Việc, Kết nối. Phần còn lại nằm trong nhóm Nâng cao.
