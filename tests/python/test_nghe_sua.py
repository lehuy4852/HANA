"""Sửa chữ nghe nhầm theo ngữ cảnh (nghe_sua.sua) và gợi ý hotwords cho Whisper.

    python tests/run.py nghe_sua

Vì sao file này tồn tại (0.59.24): người dùng nói lẫn Việt - Anh, máy nghe chép tên trợ lý và
tên công cụ thành từ gần âm rồi Hana trả lời bám nghĩa đen. Lớp này sửa trước khi câu đi vào bộ
não. Ranh giới quan trọng: không đổi tên người thứ ba ("nhắn cho Hanna"), không đổi tên riêng
hai chữ ("Hannah Montana"), không đụng câu không liên quan, và không sửa gì thì trả y nguyên.

Tên trợ lý "Hana" KHÔNG so mờ theo âm (hai tiếng "ha", "na" quá thường gặp trong tiếng Việt):
chỉ sửa theo danh sách cách viết đã biết nghe_sua.NAME_VARIANTS; bản bị tách hai tiếng ("Ha na",
"Hà Na") chỉ sửa ở vị trí GỌI TÊN. Tên gần âm với tên cũ ("David", "Jarvis") giờ là người khác,
phải giữ nguyên. Từ vựng khác (OpenRouter, Pancake, Groq...) vẫn so mờ theo âm như trước.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401

import nghe_sua  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


TV = ["Hana"]
S = lambda s, tv=TV: nghe_sua.sua(s, tv)   # noqa: E731

# ---- 1. Khoá âm (dùng cho từ vựng so mờ): các cách chép cùng một tên phải về cùng một khoá ----
for w in ("David", "Davis", "Jarvis", "Gia vít", "Ja vịt", "Đa vít", "javist"):
    check(f"khoá âm của {w!r} trùng David", nghe_sua.khoa_am(w) == nghe_sua.khoa_am("David"))
check("Java KHÔNG trùng khoá David", nghe_sua.khoa_am("Java") != nghe_sua.khoa_am("David"))
check("khoá âm của Hana chỉ có 3 chữ, trùng cả 'ăn na': lý do tên trợ lý không so mờ",
      nghe_sua.khoa_am("Hana") == nghe_sua.khoa_am("ăn na") and len(nghe_sua.khoa_am("Hana")) < nghe_sua.KHOA_MIN_MO)
check("danh sách cách viết đã biết của tên",
      nghe_sua.ASSISTANT_NAME == "Hana"
      and nghe_sua.NAME_VARIANTS == ("Hanna", "Hannah", "Ha-na", "Ha na", "Hà Na"))

# ---- 2. Gọi tên: cách viết LIỀN đã biết thì sửa ở mọi vị trí ----
check("đầu câu: Hanna -> Hana", S("Hanna mở trang việc giúp anh") == "Hana mở trang việc giúp anh")
check("hey Hannah", S("hey Hannah, doanh thu hôm nay bao nhiêu") == "hey Hana, doanh thu hôm nay bao nhiêu")
check("cuối câu: cảm ơn Hanna", S("cảm ơn Hanna") == "cảm ơn Hana")
check("Ha-na (gạch nối) -> Hana", S("Ha-na ơi mở lịch") == "Hana ơi mở lịch")
check("sai hoa thường: hana, HANA -> Hana", S("hana ơi mở lịch") == "Hana ơi mở lịch"
      and S("HANA mở lịch") == "Hana mở lịch")
check("Hanna giữa câu", S("hôm nay hanna thấy sao") == "hôm nay Hana thấy sao")
check("sửa nhiều chỗ trong một câu",
      S("Hanna ơi, Hannah nghe rõ không") == "Hana ơi, Hana nghe rõ không")
check("giữ nguyên xuống dòng và dấu câu quanh chỗ sửa",
      S("Ok Hanna.\nMở trang cài đặt!") == "Ok Hana.\nMở trang cài đặt!")

# ---- 3. Bị tách HAI TIẾNG ("Ha na", "Hà Na"): CHỈ sửa ở vị trí gọi tên ----
check("Ha na ơi (đầu câu + ơi) -> Hana", S("Ha na ơi, tóm tắt email") == "Hana ơi, tóm tắt email")
check("Hà Na à / này (đầu câu)", S("Hà Na à, mấy giờ rồi") == "Hana à, mấy giờ rồi"
      and S("hà na này mai họp mấy giờ") == "Hana này mai họp mấy giờ")
check("Hà na, (đầu câu + dấu phẩy) -> Hana", S("Hà na, đọc tin mới") == "Hana, đọc tin mới")
check("đầu câu thứ hai cũng là đầu câu", S("Xong rồi. Ha na ơi mở lịch") == "Xong rồi. Hana ơi mở lịch")
for dau in ("hey", "hi", "hello", "ê", "này", "alo", "chào", "xin chào"):
    check(f"sau {dau!r}: ha na -> Hana", S(f"{dau} ha na mở trang việc") == f"{dau} Hana mở trang việc")
for s in ("ha na", "Hà Na", "hôm qua ha na đi chơi", "mua ha na về ăn", "Ha na mở lịch", "cảm ơn ha na",
          "anh bảo ha na ơi mở lịch"):
    check(f"hai tiếng KHÔNG ở vị trí gọi tên giữ nguyên: {s!r}", S(s) == s)

# ---- 3b. Tiếng Việt thường ngày KHÔNG được thành tên trợ lý (bản so mờ từng đổi "ăn na" thành "Hana") ----
for s in ("hả", "hai cái này na ná nhau", "ha ha vui quá", "hạ giá xuống", "Hà Nam mưa to", "anh ở Hà Nội",
          "hàng về chưa", "hà cớ gì phải thế", "đi Hạ Long chơi", "được nha", "Hanoi đẹp lắm", "han",
          "chị Hà đến chưa", "Hà ơi mở cửa", "Hà", "em thích ăn na lắm", "hả na ná nhau à", "hạ na xuống",
          "Anna gửi mail chưa", "Hả Na ơi", "ha ná ơi", "Hà, na này ngon quá", "hà nam ơi"):
    check(f"tiếng Việt thường ngày giữ nguyên: {s!r}", S(s) == s)
    check(f"... kể cả với bộ từ vựng đầy đủ: {s!r}", nghe_sua.sua(s, nghe_sua.fix_vocabulary({})) == s)

# ---- 3c. Tên gần âm với TÊN CŨ giờ là người khác: giữ nguyên ----
for s in ("David mở trang việc giúp anh", "hey David, doanh thu hôm nay bao nhiêu", "cảm ơn David",
          "Jarvis ơi mở lịch", "mở Jarvis OS giúp anh", "Davis ơi", "Gia vít ơi, tóm tắt email",
          "hôm nay ja vịt thấy sao", "Đa vít cho anh xem lịch", "Gia vị ơi, mấy giờ rồi", "Cha vít, đọc tin mới",
          "cho gia vị vào nồi rồi đun"):
    check(f"tên cũ / gần âm tên cũ giữ nguyên: {s!r}", S(s) == s)

# ---- 4. Không sửa bừa ----
GIU = [
    "nhắn cho Hanna là tôi đến muộn",           # người thứ ba
    "gặp Hannah lúc 3 giờ",
    "Hannah Montana hát hay",                    # tên riêng hai chữ
    "mở file hanna.txt",                         # tên file, email, link: nguyên văn
    "email hanna@example.com",
    "nhắn cho David là tôi đến muộn",
    "David Beckham đá bóng hay",
    "học Java với anh Nam",                      # Java không phải Hana
    "đọc file README.md và mở https://github.com/x",
    "doanh thu tháng này bao nhiêu",
    "",
]
for s in GIU:
    check(f"giữ nguyên: {s[:40]!r}", S(s) == s)
check("không có gì sửa thì trả CÙNG đối tượng", S("xin chào") == "xin chào")
check("đã đúng Hana thì không đổi gì", S("Hana ơi mở lịch") == "Hana ơi mở lịch")
check("chạy hai lần ra cùng kết quả (idempotent)",
      S("Hanna ơi Ha-na nghe không") == "Hana ơi Hana nghe không"
      and S(S("Hanna ơi Ha-na nghe không")) == S("Hanna ơi Ha-na nghe không"))
check("bộ từ vựng rỗng: trả y nguyên", nghe_sua.sua("Hanna ơi", []) == "Hanna ơi")
check("bộ từ vựng không có tên trợ lý: không sửa tên", nghe_sua.sua("Hanna ơi", ["OpenRouter"]) == "Hanna ơi")
check("cách viết người dùng tự khai làm từ riêng thì là của họ",
      nghe_sua.sua("Hannah ơi mở lịch", ["Hana", "Hannah"]) == "Hannah ơi mở lịch")

# ---- 5. Từ vựng người dùng khai: nhiều từ, cụm hai tiếng ----
TV2 = ["Hana", "OpenRouter", "Pancake"]
check("Open Router (tách) -> OpenRouter",
      S("đổi bộ não sang open router đi", TV2) == "đổi bộ não sang OpenRouter đi")
check("Pan cake -> Pancake", S("xem đơn trên pan cake", TV2) == "xem đơn trên Pancake")
check("Bánh kếp không thành Pancake", S("ăn bánh kếp", TV2) == "ăn bánh kếp")
check("từ vựng khác vẫn so mờ ở vị trí gọi tên, tên trợ lý sửa cùng lượt",
      S("hanna ơi mở pan cake", TV2) == "Hana ơi mở Pancake")

# ---- 6. Rút bộ từ vựng từ settings + gợi ý cho Whisper ----
cfg = {"voice": {"hotwords": "OpenRouter, Pancake\n hana ; Zalo,, Pancake"}}
tv = nghe_sua.vocabulary(cfg)
check("Hana luôn đứng đầu, không nhân đôi dù người dùng gõ 'hana'", tv[0] == "Hana" and tv.count("Hana") == 1
      and not any(t.lower() == "hana" for t in tv[1:]))
check("tách bằng phẩy, chấm phẩy, xuống dòng; bỏ trùng", tv == ["Hana", "OpenRouter", "Pancake", "Zalo"])
check("không có cài đặt vẫn có Hana", nghe_sua.vocabulary({}) == ["Hana"])
check("gợi ý Whisper là danh sách ngăn phẩy, khép dấu chấm",
      nghe_sua.goi_y_whisper(tv, ky_thuat=()) == "Hana, OpenRouter, Pancake, Zalo.")
check("gợi ý rỗng khi không có từ", nghe_sua.goi_y_whisper([], ky_thuat=()) == "")

# ---- 7. Mồi thêm từ tiếng Anh hay nói xen (0.64.67: "GitHub Actions" thành "huyết áp Action") ----
gy = nghe_sua.goi_y_whisper(tv)
check("mặc định mồi kèm từ tiếng Anh thông dụng", "GitHub Actions" in gy and "deploy" in gy)
check("từ người dùng khai đứng CUỐI (Whisper chỉ giữ phần cuối prompt)",
      gy.endswith("Hana, OpenRouter, Pancake, Zalo."))
gy2 = nghe_sua.goi_y_whisper(["Hana", "github"])
check("không nhân đôi từ người dùng đã khai (không phân biệt hoa thường)",
      [x.strip(" .").lower() for x in gy2.split(",")].count("github") == 1 and gy2.endswith("Hana, github."))
dai = ["Tu%02d dai dai dai dai" % i for i in range(20)]      # ~460 ký tự, chừa chỗ cho vài từ mồi
gy3 = nghe_sua.goi_y_whisper(dai)
check("quá trần thì bỏ bớt từ mồi chung, giữ nguyên từ người dùng",
      gy3.endswith(", ".join(dai) + ".") and len(gy3) <= nghe_sua.MAX_GOI_Y
      and gy3.startswith("GitHub") and "email" not in gy3)
check("vừa trần thì nằm trong MAX_GOI_Y", len(nghe_sua.goi_y_whisper(tv)) <= nghe_sua.MAX_GOI_Y)
check("từ mồi chung KHÔNG đi vào lớp sửa mờ", "GitHub" not in nghe_sua.vocabulary(cfg))

if _fails:
    print("\nFAIL:", len(_fails), _fails)
    raise SystemExit(1)
print("\nOK - nghe_sua")
