/* Logo, favicon và linh vật mặc định là CÙNG MỘT nhân vật: bông hoa 4 cánh màu chàm của Hana.

       node tests/js/test_logo_linh_vat.js

   Bản gốc (0.64.47) là ngôi sao cam mắt cười ^^, logo và linh vật dùng chung MỘT đường vẽ.
   Hana (01/12/2026) đổi sang bông hoa 4 cánh: logo là 4 elip chàm + tâm trắng, KHÔNG có mắt; linh vật
   `flower` là đường viền liền một nét của đúng bông hoa đó (tô đặc để đặt mắt lên). Hai thứ không còn
   chung một chuỗi đường vẽ, nên test này khoá sự trùng khớp bằng HÌNH HỌC: phóng logo lên cỡ linh vật
   thì mọi điểm của đường `flower` phải nằm trên mép bông hoa. Ba chỗ dễ lệch nhau vẫn là
   dashboard/logo.svg + các PNG xuất từ nó, bảng SHAPES/PALETTES trong pet.js, và MAC_DINH.

   KHÔNG dùng ký tự em dash. */
const fs = require("fs");
const path = require("path");
const ROOT = path.resolve(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

const pet = read("dashboard/pet.js");
const svg = read("dashboard/logo.svg").replace(/<!--[\s\S]*?-->/g, "");
const dHoa = (/flower:\s+\{ key: "pet\.shape\.flower",\s+d: "([^"]+)"/.exec(pet) || [])[1] || "";
const hana = /hana:\s+\{ key: "pet\.color\.hana",\s+sun: \["(#\w{6})", "(#\w{6})"/.exec(pet) || [];
const macDinh = (/var MAC_DINH = \{[^}]*\}/.exec(pet) || [""])[0];

check("linh vật mặc định là BÔNG HOA", /shape: "flower"/.test(macDinh));
check("linh vật mặc định màu HANA", /palette: "hana"/.test(macDinh));
check("màu thân mặc định trùng thân bảng Hana", !!hana[1] && macDinh.includes('color: "' + hana[1].toLowerCase() + '"'), hana[1]);
check("nút Đặt lại trả về đúng bông hoa Hana mắt trắng",
  /P\.setCfg\(\{ shape: "flower", palette: "hana",[^}]*eye: "trang"/.test(read("dashboard/console.js")));

// ---- Logo: 4 cánh elip chàm + tâm trắng, không mắt ----
const so = (the, ten) => +((new RegExp("\\b" + ten + '="(-?[\\d.]+)"').exec(the) || [])[1]);
const vb = (/viewBox="([^"]+)"/.exec(svg) || ["", ""])[1].trim().split(/\s+/).map(Number);
const tamX = vb[0] + vb[2] / 2, tamY = vb[1] + vb[3] / 2;
const canh = (svg.match(/<ellipse\b[^>]*>/g) || []).map(e => ({ cx: so(e, "cx"), cy: so(e, "cy"), rx: so(e, "rx"), ry: so(e, "ry") }));
const nhomCanh = (/<g fill="(#\w{6})">\s*(?:<ellipse\b[^>]*>\s*){4}<\/g>/.exec(svg) || [])[1];
const tamTron = (/<circle\b[^>]*>/.exec(svg) || [""])[0];
check("logo.svg có ĐÚNG 4 cánh elip", canh.length === 4, canh.length);
check("thân logo cùng màu thân bảng Hana", !!hana[1] && nhomCanh === hana[1], nhomCanh + " vs " + hana[1]);
// Bốn cánh đối xứng quanh tâm khung nhìn: trên, dưới (dọc) và trái, phải (ngang), cùng một cỡ.
const lech = canh.length ? Math.abs(canh[0].cy - tamY) || Math.abs(canh[0].cx - tamX) : 0;
const dai = canh.length ? Math.max(canh[0].rx, canh[0].ry) : 0, rong = canh.length ? Math.min(canh[0].rx, canh[0].ry) : 0;
const huong = canh.map(c => {
  const dx = c.cx - tamX, dy = c.cy - tamY;
  const doc = dx === 0 && Math.abs(dy) === lech && c.ry === dai && c.rx === rong;
  const ngang = dy === 0 && Math.abs(dx) === lech && c.rx === dai && c.ry === rong;
  return doc ? (dy < 0 ? "tren" : "duoi") : ngang ? (dx < 0 ? "trai" : "phai") : "lech";
}).sort().join(",");
check("bốn cánh đối xứng trên/dưới/trái/phải quanh tâm", lech > 0 && huong === "duoi,phai,trai,tren", huong);
const rTam = so(tamTron, "r");
check("logo có tâm TRẮNG nằm đúng giữa", (svg.match(/<circle\b/g) || []).length === 1 && so(tamTron, "cx") === tamX && so(tamTron, "cy") === tamY
  && rTam > 0 && /fill="#FFFFFF"/i.test(tamTron), tamTron);
// Logo Hana KHÔNG có mắt (bản gốc có hai cung ^^ vẽ bằng <path stroke>): chỉ gồm 4 elip và 1 hình tròn.
check("logo không có mắt, không có nét vẽ nào khác", !/<path\b|<line\b|<polyline\b|stroke=/.test(svg));
check("logo nền trong suốt (không có hình nền)", !/<rect/.test(svg));

// ---- Linh vật `flower` là ĐÚNG bông hoa của logo, vẽ liền một nét ----
const diem = (dHoa.match(/-?[\d.]+ -?[\d.]+/g) || []).map(s => s.split(" ").map(Number));
check("đường flower là MỘT nét khép kín (một M, một Z, còn lại là L)",
  diem.length >= 100 && /^M[\d. -]+( L[\d. -]+)+ Z$/.test(dHoa) && (dHoa.match(/[MZ]/g) || []).length === 2, diem.length + " điểm");
// Phóng logo lên cỡ linh vật (tâm 160,160): tỉ lệ lấy từ đỉnh cánh trên. Mỗi điểm của đường flower phải nằm
// trên mép của HỢP 4 cánh + đĩa tâm, tức chuẩn elip nhỏ nhất qua 5 hình xấp xỉ 1 (sai số 1.5 trên khung 320).
const dinh = diem.length ? 160 - Math.min.apply(null, diem.map(p => p[1])) : 0;
const k = dinh / (lech + dai);
const hinh = [[0, -lech * k, rong * k, dai * k], [0, lech * k, rong * k, dai * k], [-lech * k, 0, dai * k, rong * k], [lech * k, 0, dai * k, rong * k], [0, 0, rTam * k, rTam * k]];
let xaNhat = 0;
diem.forEach(p => {
  const x = p[0] - 160, y = p[1] - 160;
  let gan = Infinity;   // khoảng cách (xấp xỉ, theo đơn vị khung) từ điểm tới mép của hợp: âm là lọt vào trong
  hinh.forEach(h => { const f = Math.hypot((x - h[0]) / h[2], (y - h[1]) / h[3]); gan = Math.min(gan, (f - 1) * Math.min(h[2], h[3])); });
  xaNhat = Math.max(xaNhat, Math.abs(gan));
});
check("mọi điểm của flower nằm trên mép bông hoa logo phóng lên", diem.length > 0 && xaNhat <= 1.5, "lệch xa nhất " + xaNhat.toFixed(2));
// Đối xứng 4 phía như logo: xoay 90 độ quanh tâm thì tập điểm trùng lại chính nó.
const khoa = p => Math.round(p[0] * 10) + ":" + Math.round(p[1] * 10);
const tap = new Set(diem.map(khoa));
check("flower đối xứng bốn phía như logo", diem.length > 0 && diem.every(p => tap.has(khoa([160 - (p[1] - 160), 160 + (p[0] - 160)]))));

// Các PNG phải là ảnh vuông đúng cỡ (đọc thẳng header PNG, khỏi cần thư viện ảnh).
for (const [ten, px] of [["logo.png", 512], ["icon-512.png", 512], ["icon-192.png", 192], ["favicon.png", 64]]) {
  const b = fs.readFileSync(path.join(ROOT, "dashboard", ten));
  const w = b.readUInt32BE(16), h = b.readUInt32BE(20), kieuMau = b[25];
  check(ten + " là PNG " + px + "x" + px + " có kênh trong suốt", b.toString("latin1", 1, 4) === "PNG" && w === px && h === px && kieuMau === 6,
    w + "x" + h + " kieu " + kieuMau);
}

console.log(fails.length ? "\nFAIL: " + fails.join(", ") : "\nTat ca OK");
process.exit(fails.length ? 1 : 0);
