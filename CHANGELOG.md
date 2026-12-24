# Nhật ký cập nhật

***Tiếng Việt** · [English](CHANGELOG.en.md)*

Lịch sử phiên bản Hana. Bản mới nhất ở trên cùng. Xem ngay trong app tại **Cài đặt → Cập nhật**.

Định dạng: mỗi phiên bản là một khối `## [x.y.z] - ngày`, bên dưới nhóm thay đổi theo `### Thêm mới / Sửa lỗi / Cải thiện / Bảo mật`.

## [1.15.0] - 2026-12-24
### Thêm mới
- **Trợ lý tag cả nhóm hoặc tag từng người trên Zalo.** Khi gửi tin vào nhóm, trợ lý tag được tất cả (@All) hoặc đúng những người bạn nêu tên, và người được tag nhận thông báo như khi tag tay. Trợ lý kiểm tra người đó có trong nhóm trước khi gửi; không có thì tin không đi và trợ lý báo lại. Tag cả nhóm chỉ khi bạn yêu cầu.

## [1.14.0] - 2026-12-21
### Thêm mới
- **Trợ lý thêm và kích người trong nhóm Zalo.** Kết nối Zalo có thêm công cụ xem thành viên nhóm (tên, trưởng, phó nhóm, nick này có quyền kích người không), thêm người theo tài khoản Zalo hoặc số điện thoại, và kích người khỏi nhóm. Mỗi lần tối đa 10 người để Zalo không khoá nick. Trợ lý không bao giờ kích chính nick đó hay trưởng nhóm, và phải hỏi chủ trước khi làm. Muốn kích được thì nick phải là trưởng hoặc phó nhóm.
- **Trợ lý đặt và xoá nhắc hẹn trong nhóm Zalo.** Trợ lý xem danh sách nhắc hẹn, tạo nhắc hẹn mới (có lặp hằng ngày, tuần, tháng) và xoá nhắc hẹn. Giờ luôn tính theo giờ Việt Nam, kể cả khi máy chủ chạy giờ quốc tế.

## [1.13.0] - 2026-12-19
### Thêm mới
- **Sửa ảnh mẫu tóc ngay trong Web salon.** Tab Ảnh & video có khung "Ảnh mẫu tóc" hiện đúng các ảnh của mục "Tóc làm tại salon" trên web, kể cả ảnh có sẵn. Salon thêm ảnh, đổi thứ tự, tắt Hiện để giấu tạm hoặc xoá, bấm Lưu là web đổi theo.
- **Tab Nhân sự.** Mỗi thợ có ảnh chân dung đang dùng và nút Đổi ảnh để tải ảnh mới từ máy, cùng tên, chức danh và công tắc Hiện.
- **Tab Sản phẩm.** Sửa tên, hãng, mô tả, giá và ảnh của từng sản phẩm ở mục "Chăm tóc tại nhà", thêm hoặc xoá sản phẩm, đổi thứ tự.
### Sửa lỗi
- Ảnh salon tải lên với vị trí "Thư viện mẫu tóc" trước đây không hiện ở đâu trên web. Giờ các ảnh này nằm đầu mục "Tóc làm tại salon".

## [1.12.0] - 2026-12-16
### Thêm mới
- **Tự đăng bài từ thư mục Google Drive.** Mỗi Page của salon dán một link thư mục Drive. Trong đó mỗi bài là một thư mục con đặt tên theo ngày giờ đăng, ví dụ `18-12 19h00`, chứa 1-10 ảnh hoặc 1 video và một file `caption`. Hana quét 15 phút một lần (có nút Quét lại ngay), hiện các bài lên lịch tuần/tháng theo màu từng Page, và tới giờ thì tự đăng. Lúc đăng, Hana đọc lại thư mục nên sửa ảnh hay caption phút chót vẫn kịp.
- **Đăng video và Reels.** Video dọc dài 3-90 giây lên thành Reels, video khác lên thành video thường.
- **Báo rõ bài nào chưa đăng được và cách sửa.** Bài thiếu giờ, thiếu caption, không có ảnh, hay vừa có ảnh vừa có video sẽ hiện màu vàng kèm câu hướng dẫn, và không bị đăng. Bài có giờ đã qua lúc mới dán link thì không tự đăng. Mỗi bài có nút Mở thư mục trên Drive, Đăng ngay và Tạm hoãn.
- **Chọn mục cho từng tài khoản salon.** Ở Phân quyền nhân sự, mỗi tài khoản salon có hàng "Được vào mục" và các nút nhanh Chỉ Đăng bài, Lễ tân, Tất cả. Người chỉ được Đăng bài sẽ chỉ thấy đúng mục đó, kể cả trên điện thoại, và gõ link mục khác cũng không mở được. Tài khoản cũ vẫn giữ đủ mọi mục.

## [1.11.1] - 2026-12-16
### Sửa lỗi
- **Khung đặt lịch trên web salon hết trễ khi bấm chọn.** Trước đây web hỏi máy chủ lần lượt từng thợ cho từng ngày, chọn "Thợ nào cũng được" phải hỏi khoảng 70 lần, và mỗi lần bấm lại hỏi lại. Nay web chỉ hỏi một lần lúc mở khung đặt lịch, sau đó bấm dịch vụ, thợ, ngày, giờ đều hiện ngay. Lúc bấm Xác nhận, web vẫn hỏi lại máy chủ để chắc giờ đó còn trống.

## [1.11.0] - 2026-12-16
### Thêm mới
- **Web salon Ngọc Trần Hair làm mới theo mẫu salon Hàn Quốc.** Gồm trang chủ, Giới thiệu (câu chuyện salon, 3 giá trị, lý do chọn salon), Đội ngũ 9 người có ảnh thật, Bảng giá thật theo độ dài tóc kèm bảng size, Sản phẩm, Đường đi và Hỏi đáp.
- **Trang đặt lịch riêng ngoctranhair.vn/datlich.** Khách vào thẳng là thấy khung đặt lịch. Đóng khung là xem tiếp được các trang khác.
- **Giờ nhận khách cuối.** Salon đóng cửa 19:30 nhưng vẫn nhận khách bắt đầu làm muộn nhất 18:00, kể cả dịch vụ dài làm quá giờ đóng cửa. Sau 18:00 chỉ nhận dịch vụ xong kịp trước 19:30.
### Cải thiện
- **Dữ liệu salon tự chuyển sang bản mới một lần.** Gồm 9 thợ, 5 dịch vụ kèm giá, hotline và giờ đóng cửa 19:30. Ca làm thật, thợ đang ẩn, ảnh đã tải lên và dịch vụ salon tự thêm đều được giữ nguyên. Riêng ngày nghỉ mẫu cũ (mỗi thợ một ngày) được bỏ, salon nhập lại ngày nghỉ thật trong mục Web salon.

## [1.10.0] - 2026-12-08
### Thêm mới
- Mục mới "Chăm sóc khách hàng" ở thanh bên gồm 5 nhánh: Zalo của salon, Khách hàng, Lịch chăm khách, Gửi tin ưu đãi, Kết quả chăm.
- "Zalo của salon": 3 thẻ (nick, trợ lý, nhóm báo động) và các công tắc. Salon tự đổi trợ lý sang "Trả lời mọi khách nhắn riêng", tự bật nhận kết bạn, báo phàn nàn và cho trợ lý đọc dữ liệu khách.
- Trợ lý Zalo đọc được dữ liệu khách salon tải lên. Mỗi khách có một hồ sơ riêng (lần làm, dịch vụ, thợ, sinh nhật, lịch sắp tới), chỉ đọc trong cuộc chat với chính khách đó. Ghi chú nội bộ không đưa cho trợ lý.
- Loại tin mới "Hỏi thăm tóc sau khi làm" (mặc định 3 ngày), có tin riêng cho khách uốn, khách nhuộm và khách làm dịch vụ khác.
- "Tự gửi" trong Lịch chăm khách. Trợ lý Zalo tự gửi tin chăm theo khung giờ salon chọn (mặc định 09:30, 15:00, 19:30), mỗi khung tối đa số tin đặt sẵn, mỗi tin cách nhau 40-90 giây. Số chưa có Zalo để lại cho salon gửi tay. Mặc định tắt.
- "Kết quả chăm": số tin đã gửi (tay hay trợ lý tự gửi), theo loại tin, khách nào quay lại đặt lịch sau đó, và tin nào trợ lý chưa gửi được.
- Đăng bài làm lại:
- Salon tự kết nối Google Drive riêng bằng Gmail của salon, rồi chọn ảnh đăng bài thẳng từ Drive. Hana chỉ đọc đúng ảnh salon chọn, không tải gì lên Drive, không giữ ảnh. Chủ Hana cài ứng dụng Google một lần.

## [1.9.0] - 2026-12-07
### Thêm mới
- Tài khoản salon tự chọn nhóm Zalo nhận báo động phàn nàn: chọn nick Zalo của salon, Hana tự hiện danh sách nhóm của nick đó để bấm chọn, rồi Lưu và gửi thử. Vẫn nhập được mã nhóm bằng tay nếu cần.
- Chủ Hana tích nick Zalo nào thuộc salon; salon chỉ thấy và dùng các nick đó, không thấy nick khác của chủ.
- Hộp thư salon có thêm nút "Tất cả" để xem gộp tin của mọi Page và Zalo, cạnh nút chọn từng kênh.
- Mỗi cuộc chat có biểu tượng Facebook (chữ f tròn xanh) hoặc Zalo để biết tin đến từ đâu.

## [1.8.1] - 2026-12-06
### Sửa lỗi
- Khách phàn nàn trên Page mà trợ lý tự gửi luôn câu xin lỗi (hoặc câu báo chờ) của salon thay vì báo người, thì trước đây không có báo động nào. Nay Hana nhận ra câu đó, vẫn hiện báo động đỏ ở Tổng quan, dừng trợ lý ở cuộc chat và báo nhóm Zalo khi đã nối.

## [1.8.0] - 2026-12-05
### Thêm mới
- Trợ lý trực Page của salon nhận ra khách phàn nàn (chê dịch vụ, chê thái độ, đòi làm lại hay hoàn tiền, dọa đánh giá xấu) và câu phải để người trả lời. Trợ lý không tự xử lý: Hana gửi khách một câu xin lỗi hoặc báo chờ (salon tự sửa được), dừng trợ lý ở cuộc chat đó và hiện báo động đỏ ở Tổng quan của trang salon, mỗi khách tối đa một báo động trong 30 phút.
- Chỗ nối nhóm Zalo nhận báo động trong Cài đặt của trang salon (chỉ chủ Hana nối). Khi đã nối, Hana tự gửi báo động theo mẫu cố định vào nhóm bằng nick Zalo của salon; trợ lý trực Page không có quyền gửi gì ra ngoài.

## [1.7.0] - 2026-12-05
### Thêm mới
- Trang Khách hàng của tài khoản salon có nút Nhập danh sách khách: tải file Excel (.xlsx), CSV hoặc dán thẳng từ Excel/Google Sheet. Cột: tên, số điện thoại, ngày sinh, ngày đến gần nhất. Hana tự đoán cột, cho xem trước, báo dòng lỗi, tự sửa số điện thoại bị Excel mất số 0, gộp khách trùng số.
- Khách nhập vào được Chăm khách tự động nhận ra luôn: chúc sinh nhật đúng ngày, mời quay lại khi quá số ngày kể từ lần cuối đến.

## [1.6.1] - 2026-12-05
### Sửa lỗi
- Trang Đăng bài của tài khoản salon: nút chọn "Đăng ngay / Hẹn giờ" không còn đè lên chữ.

## [1.6.0] - 2026-12-05
### Thêm mới
- Tài khoản salon có trang Khách hàng: tự gom khách từ lịch hẹn theo số điện thoại, xem số lần đến, lần cuối, dịch vụ hay làm, thợ quen, ước chi; ghi chú, sinh nhật, nhãn cho từng khách.
- Chăm khách tự động: mỗi ngày tự lập danh sách khách cần nhắn (nhắc lịch ngày mai, cảm ơn khách hôm qua, hẹn lại khách không đến, mời khách lâu chưa quay lại, chúc sinh nhật) kèm tin viết sẵn; bấm Gửi Zalo hoặc SMS là xong. Tin mẫu sửa được.
- Gửi tin Zalo theo nhóm khách: tên từng khách tự điền, nhớ ai đã gửi.
- Đăng bài lên Page của salon (chữ + tối đa 10 ảnh), đăng ngay hoặc hẹn giờ. Chủ Hana chọn Page nào salon được đăng.
- Báo cáo: lịch hẹn, khách đến, không đến, doanh thu ước tính theo bảng giá, khách mới và quay lại, theo thợ, dịch vụ, nguồn, ngày, giờ.

## [1.5.1] - 2026-12-04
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

## [1.5.0] - 2026-12-04
### Thêm mới
- **Giờ riêng cho ca thợ.** Bấm vào một ô ca làm để chọn Cả ngày, Sáng, Chiều, Nghỉ hoặc Giờ riêng (VD 10:00-18:00), có thể thêm giờ nghỉ giữa ca. Web chỉ cho khách đặt trong giờ thợ làm.
- **Bận theo giờ.** Mục nghỉ đột xuất giờ chọn được "Theo giờ" (VD thứ 5 Hiếu bận 10:00-12:00): web khoá đúng khung đó, các giờ khác vẫn nhận khách.
- **Thợ hôm nay.** Ở Tổng quan và Lịch hẹn có dải thợ cho biết ai đang rảnh, đang làm khách, đang bận tới mấy giờ. Lễ tân bấm vào thợ để chọn Bận 30 phút, Bận 1 tiếng, Bận đến giờ, Nghỉ hôm nay hoặc Rảnh lại: web khoá giờ đó ngay, hết giờ tự mở lại. Nếu đã có khách đặt vào giờ bận, Hana báo tên để gọi đổi lịch.
- Sổ lịch hẹn tô sọc màu cam khung thợ bận.

## [1.4.0] - 2026-12-04
### Thêm mới
- **Tài khoản salon.** Trong Phân quyền nhân sự, chọn "Tài khoản salon" cho một tài khoản nhân viên: người đó đăng nhập ở `/salon` và chỉ thấy đúng salon của mình (không vào được Hana của chủ, không xem được salon khác).
- **Tổng quan salon:** lịch hôm nay, khách sắp đến, lịch mới khách tự đặt trên web chưa ai xác nhận, khách đặt từ đâu trong 7 ngày.
- **Lịch hẹn** nằm ngay trong tài khoản salon, cùng màu với Hana; ô ngoài ca làm của thợ và ngày thợ nghỉ được tô sọc.
- **Hộp thư Page + Zalo:** xem tin nhắn của salon ở một chỗ, trả lời tay, bấm "Để người trả lời" hoặc "Giao lại cho trợ lý".
- **Web salon: sửa là web đổi ngay:** tải ảnh/video (ảnh tự thu nhỏ), chọn ảnh bìa, ảnh giới thiệu, thư viện; giờ mở cửa từng ngày; ca làm từng thợ (sáng/chiều/nghỉ); ngày nghỉ đột xuất; giá dịch vụ; hotline, Zalo, Facebook, dòng khuyến mãi. Có khung điện thoại xem trước. Đổi ca xong, Hana liệt kê những khách đã đặt rơi ra ngoài giờ làm để gọi báo.
- **Cài đặt:** chọn giọng đọc báo lịch, xem tên miền.
- Nhân viên có tài khoản salon mở trang chủ Hana sẽ tự được đưa về trang salon.

## [1.3.1] - 2026-12-04
### Sửa lỗi
- **Lịch tự động luôn chạy đúng bộ não đã tạo ra nó.** Trước đây, nếu tới giờ chạy mà màn hình đang mở bộ não khác, lịch sẽ lấy nhầm bộ não đó: báo "nằm ngoài bộ não đang làm việc" và mất công cụ Zalo của bộ não gốc. Giờ mỗi lịch, việc nền và mục tiêu luôn mang theo bộ não của nó (đủ file, công cụ, kết nối Zalo), dù màn hình đang mở bộ não nào.

## [1.3.0] - 2026-12-04
### Thêm mới
- **Sổ lịch hẹn salon (trang /lich-hen).** Lịch xếp theo từng thợ, theo ngày. Lễ tân thêm lịch khách gọi điện hay đến thẳng, bấm Đã đến / Đã làm xong / Không đến / Huỷ, dời giờ hoặc đổi thợ. Hana không cho xếp trùng giờ của một thợ.
- **Web đặt lịch của salon chạy ngay trên Hana.** Web nằm ở /w/<salon>/ và trên tên miền riêng của salon (ngoctranhair.vn). Giờ trống lấy thẳng từ sổ lịch hẹn: khách đặt trên web thì lịch vào Hana ngay, lễ tân ghi lịch trong Hana thì web tự báo giờ đó đã kín. Tên miền salon chỉ mở được web salon, không vào được trang quản trị. Web nháp tạm ẩn khỏi Google cho tới khi salon chốt web (bật "cho_google").
- **Giọng đọc AI báo lịch mới.** Khách đặt trên web thì máy quầy kêu chuông rồi đọc thành lời tên khách, dịch vụ, giờ, thợ, và nhắc lại mỗi 2 phút cho tới khi lễ tân bấm "Đã nghe". Chuông Hana và thông báo đẩy lên điện thoại cũng báo cùng lúc.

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
