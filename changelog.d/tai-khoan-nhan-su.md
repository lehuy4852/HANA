---
bump: minor
title: Staff teams with per-person permissions, usage money per day and per assistant
---
## vi
### Thêm mới
- **Phân quyền nhân sự.** Nâng cao > Phân quyền nhân sự: tạo team trong từng bộ não, giao bot cho team, thêm nhân sự (trưởng team hoặc thành viên) và tích từng quyền cho từng người. Nhân sự đăng nhập ở `/staff`, chỉ thấy bot của team mình và chỉ làm được những gì chủ đã tích. Mọi trang khác bị chặn. Khoá, đổi mật khẩu, đổi team hay xoá là người đó bị đăng xuất ngay.
- **Mức dùng có tiền theo ngày.** Ba ô mới ở đầu: đã tiêu từ đầu kỳ (tiền và token), trung bình mỗi ngày, dự kiến cả tháng so với giá gói.
- **Mức dùng theo từng trợ lý.** Bảng mới: mỗi trợ lý tốn bao nhiêu token, bao nhiêu tiền quy đổi, mỗi ngày bao nhiêu, chiếm bao nhiêu phần trăm và bao nhiêu tiền của gói tháng. Bot trực Zalo/Fanpage tính vào trợ lý làm bộ não của nó.

## en
### Added
- **Staff permissions.** Advanced > Staff permissions: create teams per brain, hand bots to a team, add staff (lead or member) and tick each person's permissions. Staff sign in at `/staff`, see only their team's bots and can do only what the owner ticked. Every other page is blocked. Locking, a new password, a team change or deleting signs them out at once.
- **Usage shows money per day.** Three new cards at the top: spent so far (money and tokens), average per day, month-end pace against the plan price.
- **Usage per assistant.** New table: tokens, API-price money, money per day, share and share of the monthly plan for each assistant. A chatbot counts toward the assistant that is its brain.
