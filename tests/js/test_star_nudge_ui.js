/* Thẻ mời tặng sao GitHub đã GỠ khỏi Hana: dashboard không còn nạp, không còn lối vào nào.

       node tests/js/test_star_nudge_ui.js

   Bản gốc (0.324.0) mời người dùng tặng sao cho repo GitHub của tác giả gốc ở các khoảnh khắc vui (thả tim, việc
   nền xong, cột mốc), có nút "Tặng sao" ở chân thanh bên và dòng "by ... Foundation" trỏ về trang của tác giả.
   Hana là bản fork dùng riêng, không có repo công khai nào để tặng sao, nên tính năng bị gỡ có chủ đích:
   dashboard/star-nudge.js và star-nudge.css đã xoá, index.html không còn nạp chúng.

   Test cũ canh "thẻ hiện đúng lúc". Test này canh điều ngược lại, và canh luôn chỗ dễ vỡ im lặng nhất khi gỡ một
   module: những chỗ CÒN gọi window.JavisStar (app.js, console.js) phải tự kiểm module có mặt hay không, không thì
   trang Cập nhật hay lượt chat vỡ vì gọi vào thứ không tồn tại. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const DASH = path.join(ROOT, "dashboard");
const rd = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");
const IDX = rd("dashboard/index.html");
// Thẻ thật, không tính chú thích: một dòng chú thích cũ còn nhắc tên file thì không nạp gì cả.
const IDX_THE = IDX.replace(/<!--[\s\S]*?-->/g, "");
const JS = fs.readdirSync(DASH).filter((f) => f.endsWith(".js")).map((f) => ({ ten: f, src: rd("dashboard/" + f) }));

const fails = [];
const check = (ten, ok, them) => {
  console.log((ok ? "ok   " : "FAIL ") + ten + (ok || them === undefined ? "" : "  [" + them + "]"));
  if (!ok) fails.push(ten);
};

// 1. File của tính năng không còn
check("đọc được các file .js của dashboard (" + JS.length + ")", JS.length > 50);
["star-nudge.js", "star-nudge.css"].forEach((f) => {
  check("dashboard/" + f + " đã xoá", !fs.existsSync(path.join(DASH, f)));
});

// 2. index.html không nạp, không có lối vào
check("index.html không còn thẻ nào nạp star-nudge", !/star-nudge/.test(IDX_THE));
check("index.html không còn dòng tác giả 'by ... Foundation' ở chân thanh bên",
  !/rf-author/.test(IDX_THE) && !/by (Javis|Hana) Foundation/i.test(IDX_THE));
check("index.html không còn link về trang hay repo của tác giả gốc", !/javisos\.com|blogminhquy/i.test(IDX_THE));
check("index.html không viết sẵn nút Tặng sao", !/rf-star|Tặng sao|Give a star/i.test(IDX_THE));

// 3. Không file nào còn dựng module hay nút của nó
const dinhNghia = JS.filter((f) => /window\.JavisStar\s*=/.test(f.src)).map((f) => f.ten);
check("không file nào còn định nghĩa window.JavisStar", dinhNghia.length === 0, dinhNghia.join(", "));
// Nút "Tặng sao" từng được star-nudge.js gắn class rf-star rồi nhét vào .rail-foot. install-nudge.js chỉ HỎI
// .rf-star để đứng phía trên nó (querySelector trả null thì insertBefore thành thêm vào cuối), nên được tha.
const dungNut = JS.filter((f) => /rf-star/.test(f.src.replace(/querySelector\("\.rf-star"\)/g, ""))).map((f) => f.ten);
check("không file nào còn dựng nút Tặng sao (rf-star)", dungNut.length === 0, dungNut.join(", "));
// Chuỗi star.* còn nằm trong từ điển (không ai đọc tới). Điều phải canh là không file nào còn GỌI chúng,
// vì gọi là chữ "Tặng sao" hiện lại trên giao diện.
const dungChu = JS.filter((f) => /["'`]star\.[a-z0-9_]+["'`]/.test(f.src)).map((f) => f.ten);
check("không file nào còn gọi khoá chữ star.*", dungChu.length === 0, dungChu.join(", "));
const goiServer = JS.filter((f) => /fetch\([^)]*star-nudge/.test(f.src)).map((f) => f.ten);
check("không file nào còn gọi route /star-nudge của server", goiServer.length === 0, goiServer.join(", "));

// 4. Chỗ còn nhắc tới JavisStar phải tự đỡ được việc module vắng mặt
const DO = /window\.JavisStar \?|if \(window\.JavisStar\)|&& window\.JavisStar\)|if \(_snGo\)/;
const hoGoi = [];
JS.forEach((f) => f.src.split("\n").forEach((dong, i) => {
  if (/JavisStar\./.test(dong) && !/^\s*(\/\/|\*)/.test(dong) && !DO.test(dong)) hoGoi.push(f.ten + ":" + (i + 1));
}));
check("mọi chỗ còn gọi JavisStar đều kiểm module có mặt trước", hoGoi.length === 0, hoGoi.join(", "));
// _snGo là nút trong thẻ "Ủng hộ" do JavisStar.theUngHo() vẽ; không có module thì thẻ rỗng và nút là null.
const CON = rd("dashboard/console.js");
check("trang Cập nhật: không có module thì không vẽ thẻ Ủng hộ",
  /\$\{window\.JavisStar \? window\.JavisStar\.theUngHo\(\) : ""\}/.test(CON)
  && /const _snGo = el\.querySelector\("\.sn-ho \.sn-go"\);\s*\n\s*if \(_snGo\) _snGo\.onclick/.test(CON));

if (fails.length) { console.log("\n" + fails.length + " FAIL"); process.exit(1); }
console.log("\nOK");
