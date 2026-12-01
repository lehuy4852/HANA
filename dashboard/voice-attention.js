/* Free browser attention gate. This does not identify speakers or remove audio noise.

   0.65.22 (chủ dự án chốt 01/10): bỏ công tắc "Tập trung" và bỏ luật phải gọi tên. Rào chỉ còn
   bật ở đường Live (app.js đặt enabled theo đường gọi): im IDLE_MS thì ngắt nhà cung cấp cho đỡ
   tốn hạn mức, rồi CÂU NÓI THẬT đầu tiên (wakes) là nối lại. Đường Cơ bản không có gì để ngắt nên
   nghe suốt cuộc gọi. Không dùng Groq: chữ "Hana" trình duyệt hay chép thành "Hà Na", bắt buộc gọi
   tên là đúng khâu từng làm cuộc gọi không nối lại được. */
(function (root) {
  "use strict";
  // Tên gọi "Hana" và các cách máy nghe hay chép (cùng danh sách với server/nghe_sua.py NAME_VARIANTS). Viết LIỀN
  // ("Hana", "Hanna", "Hannah", "Ha-na") thì nhận ở đầu câu như trước. Bị tách HAI TIẾNG ("Ha na", "Hà Na") thì chỉ
  // nhận khi đúng là đang gọi: sau "hey/chào...", hoặc đầu câu mà theo sau là "ơi", "à", "này" hay dấu phẩy, vì hai
  // tiếng đó vốn là tiếng Việt thường ngày. Tên cũ (javis, jarvis) không còn là tên gọi.
  const LEAD = '(?:hey|hi|hello|ê|này|alo|chào)\\s+', END = '(?=$|[\\s,.!?:;])';
  const ONE = '(?:hana|hanna|hannah|ha-na)', TWO = '(?:ha|hà)\\s+na';
  const wake = new RegExp('^(?:(?:' + LEAD + ')?' + ONE + END + '|' + LEAD + TWO + END +
    '|' + TWO + '(?=\\s*,|\\s+(?:ơi|à|này)' + END + '))', 'iu');
  // Câu mở đầu GẦN GIỐNG tên gọi mà Web Speech hay chép lệch: hai tiếng "ha na" với dấu bất kỳ ("Hà na mở lịch",
  // "Hả na ơi") đứng đầu câu mà chưa đủ chắc để mở rào. KHÔNG mở
  // rào: chỉ cho phép đưa âm thanh cho tai nghe lại, rồi rào xét lại trên chữ của tai (0.65.15).
  const IDLE_MS = 30000;      // chủ dự án 01/10: 20 giây hơi ít
  const WAKE_MIN_WORDS = 2;   // "ừ", tiếng ho không đủ; "mở lịch" là đủ
  const nearWake = new RegExp('^(?:' + LEAD + ')?h[aàáảãạ][\\s-]+n[aàáảãạ]' + END, 'iu');
  class Attention {
    constructor({ now = Date.now, idleMs = IDLE_MS, candidateMs = 120000 } = {}) {
      this.now = now; this.idleMs = idleMs; this.candidateMs = candidateMs;
      this.enabled = true; this.stop();
    }
    start() { this.running = true; this.until = this.now() + this.idleMs; this.candidateUntil = 0; }
    stop() { this.running = false; this.until = 0; this.candidateUntil = 0; }
    waiting() { return this.running && this.enabled && this.now() >= Math.max(this.until, this.candidateUntil); }
    keepActive() { if (this.running && !this.waiting()) this.until = this.now() + this.idleMs; }
    preview(text) {
      if (!String(text || '').trim()) { this.candidateUntil = 0; return false; }
      if (!this.running) return false;
      if (!this.waiting()) {
        // Latch the start, not every interim: a stuck recognizer cannot hold this forever.
        if (!this.candidateUntil) this.candidateUntil = this.now() + this.candidateMs;
        return true;
      }
      // A provisional wake must be present again in the FINAL before it opens the gate.
      return wake.test(String(text).trim());
    }
    wakeCandidate(text) {
      return this.running && nearWake.test(String(text || '').trim());
    }
    // Câu nói THẬT để nối lại phiên Live đã ngắt vì im lâu: có tên gọi, hoặc đủ WAKE_MIN_WORDS chữ.
    wakes(text) {
      const t = String(text || '').trim();
      return wake.test(t) || (t.match(/\p{L}+/gu) || []).length >= WAKE_MIN_WORDS;
    }
    accept(text) {
      const ok = this.running && !!String(text || '').trim() &&
        (!this.waiting() || wake.test(String(text).trim()));
      this.candidateUntil = 0;
      if (ok) this.until = this.now() + this.idleMs;
      return ok;
    }
  }
  // Dự phòng khi máy không có bộ nhận giọng của trình duyệt (hay bị chặn): đo âm lượng mic, tiếng
  // to hơn nền đủ lâu là có người nói. Nền chỉ học từ mẫu YÊN, có trần: gieo nền bằng mẫu đầu (lúc
  // đang nói) làm bộ đo tê liệt, đúng bẫy đã gặp ở bộ rình ngắt lời.
  class SpeechLevel {
    constructor({ now = Date.now, minRms = 0.02, ratio = 3, holdMs = 350, floorCap = 0.03 } = {}) {
      this.now = now; this.minRms = minRms; this.ratio = ratio; this.holdMs = holdMs; this.floorCap = floorCap;
      this.floor = 0.004; this.since = 0;
    }
    feed(rms) {
      const t = this.now();
      if (rms <= Math.max(this.minRms, this.floor * this.ratio)) {
        this.floor = Math.min(this.floorCap, this.floor * 0.95 + rms * 0.05);
        this.since = 0;
        return false;
      }
      if (!this.since) this.since = t;
      return t - this.since >= this.holdMs;
    }
  }
  const api = { Attention, SpeechLevel, IDLE_MS };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.JavisVoiceAttention = api;
})(typeof window !== 'undefined' ? window : globalThis);
