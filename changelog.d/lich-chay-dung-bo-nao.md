---
bump: patch
title: Scheduled jobs always run on the brain that made them
---
## vi
### Sửa lỗi
- **Lịch tự động luôn chạy đúng bộ não đã tạo ra nó.** Trước đây, nếu tới giờ chạy mà màn hình đang mở bộ não khác, lịch sẽ lấy nhầm bộ não đó: báo "nằm ngoài bộ não đang làm việc" và mất công cụ Zalo của bộ não gốc. Giờ mỗi lịch, việc nền và mục tiêu luôn mang theo bộ não của nó (đủ file, công cụ, kết nối Zalo), dù màn hình đang mở bộ não nào.

## en
### Fixed
- **Scheduled jobs always run on the brain that made them.** A job that fired while the dashboard had another brain open used that brain instead: it reported a file "outside the working brain" and lost the original brain's Zalo tools. Every reminder, background task and goal now carries its own brain (files, tools, Zalo connection) whatever brain is on screen.
