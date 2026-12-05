---
bump: minor
title: "Salon account: import the salon's own customer list (name, phone, date of birth, last visit)"
---
## vi
### Thêm mới
- Trang Khách hàng của tài khoản salon có nút Nhập danh sách khách: tải file Excel (.xlsx), CSV hoặc dán thẳng từ Excel/Google Sheet. Cột: tên, số điện thoại, ngày sinh, ngày đến gần nhất. Hana tự đoán cột, cho xem trước, báo dòng lỗi, tự sửa số điện thoại bị Excel mất số 0, gộp khách trùng số.
- Khách nhập vào được Chăm khách tự động nhận ra luôn: chúc sinh nhật đúng ngày, mời quay lại khi quá số ngày kể từ lần cuối đến.
## en
### Added
- Salon account Customers page: import the salon's own customer list from an Excel file (.xlsx), a CSV, or rows pasted from Excel/Google Sheets. Columns: name, phone, date of birth, last visit. Columns are guessed, a preview shows bad rows, phone numbers that lost their leading 0 in Excel are mended, and a known phone merges into the existing customer.
- Imported customers feed automatic customer care: birthday wishes on the day and invitations back after the set number of days since the last visit.
