"use strict";
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
let api = null;
let S = {};          // إعدادات البطاقة
let INFO = null;     // معلومات الفيديو
let CHOICE = { audio: false, height: 1080, mp3: true };
let lastFile = null;

const AR = (n) => String(n).replace(/\d/g, (d) => "٠١٢٣٤٥٦٧٨٩"[d]);
let SIZES = null;   // أحجام الجودات
function fmtSize(b) {
  if (!b || b <= 0) return "";
  const mb = b / 1048576;
  if (mb >= 1024) return AR((mb / 1024).toFixed(1)) + " جيجا";
  if (mb >= 10) return AR(Math.round(mb)) + " ميجا";
  return AR(mb.toFixed(1)) + " ميجا";
}
function choiceSize() {
  if (!SIZES) return 0;
  if (CHOICE.audio) return CHOICE.mp3 ? SIZES.mp3 : SIZES.m4a;
  if (!(INFO.heights || []).length) return SIZES.best;
  return SIZES.video[String(CHOICE.height)] || 0;
}

function toast(msg, ms = 3500) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("on");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("on"), ms);
}
function show(id, on = true) { $(id).hidden = !on; }

// ---------------- التبويبات
$$(".tab").forEach((b) => b.addEventListener("click", () => {
  $$(".tab").forEach((x) => x.classList.toggle("on", x === b));
  $$(".pane").forEach((p) => p.classList.toggle("on", p.id === "tab-" + b.dataset.tab));
  if (b.dataset.tab === "lock") refreshPreview();
}));

// ================= التحميل =================
function resetDl() {
  ["#dl-loading", "#dl-error", "#dl-choose", "#dl-progress", "#dl-done"].forEach((i) => show(i, false));
}
function ready() {
  if (api) return true;
  toast("التطبيق لسه يجهز، ثواني وجربي مرة ثانية");
  return false;
}
async function doFetch(text) {
  if (!text || !text.trim() || !ready()) return;
  resetDl(); show("#dl-hint", false); show("#dl-loading");
  const r = await api.fetch(text);
  show("#dl-loading", false);
  if (!r.ok) { $("#dl-error").textContent = r.error; show("#dl-error"); show("#dl-hint"); return; }
  INFO = r.info;
  $("#url").value = INFO.url;
  renderChoose();
}
function renderChoose() {
  $("#title").textContent = INFO.title;
  $("#uploader").textContent = INFO.uploader || "";
  $("#thumb").src = INFO.thumb || "";
  $("#thumb").parentElement.hidden = !INFO.thumb;
  const hs = INFO.heights || [];
  CHOICE.height = hs.find((h) => h <= 1080) || hs[0] || 0;
  $$("#kind button").forEach((b) => b.classList.toggle("on", (b.dataset.v === "audio") === CHOICE.audio));
  SIZES = null;
  drawQuality();
  show("#dl-choose");
  const forUrl = INFO.url;
  api.sizes(forUrl).then((r) => {
    if (!r || !r.ok || !INFO || INFO.url !== forUrl) { $("#q-size").textContent = ""; return; }
    SIZES = r;
    if (r.heights && r.heights.length) {   // الجودات المتوفرة فعلاً
      INFO.heights = r.heights;
      if (!r.heights.includes(CHOICE.height)) CHOICE.height = r.heights.find((h) => h <= 1080) || r.heights[0];
    }
    drawQuality();
  });
}
const QL = { 2160: "4K · أعلى جودة", 1440: "2K", 1080: "1080p · عالية", 720: "720p", 480: "480p", 360: "360p · خفيفة" };
function drawQuality() {
  const box = $("#quality");
  box.innerHTML = "";
  const add = (label, on, fn) => {
    const b = document.createElement("button");
    b.textContent = label; b.classList.toggle("on", on);
    b.addEventListener("click", () => { fn(); drawQuality(); });
    box.appendChild(b);
  };
  if (CHOICE.audio) {
    const s3 = SIZES ? fmtSize(SIZES.mp3) : "", s4 = SIZES ? fmtSize(SIZES.m4a) : "";
    add("MP3 · يشتغل في كل مكان" + (s3 ? " · " + s3 : ""), CHOICE.mp3, () => (CHOICE.mp3 = true));
    add("M4A · أسرع" + (s4 ? " · " + s4 : ""), !CHOICE.mp3, () => (CHOICE.mp3 = false));
  } else if (!(INFO.heights || []).length) {
    add("أفضل جودة", true, () => {});
  } else {
    INFO.heights.forEach((h) => {
      const sz = SIZES ? fmtSize(SIZES.video[String(h)]) : "";
      add((QL[h] || h + "p") + (sz ? " · " + sz : ""), CHOICE.height === h, () => (CHOICE.height = h));
    });
  }
  show("#q-note", !CHOICE.audio && CHOICE.height > 1080);
  const cs = fmtSize(choiceSize());
  $("#q-size").textContent = SIZES ? (cs ? "حجم التحميل تقريباً: " + cs : "") : "يحسب حجم التحميل…";
}
$$("#kind button").forEach((b) => b.addEventListener("click", () => {
  CHOICE.audio = b.dataset.v === "audio";
  $$("#kind button").forEach((x) => x.classList.toggle("on", x === b));
  drawQuality();
}));
$("#fetch").addEventListener("click", () => doFetch($("#url").value));
$("#url").addEventListener("keydown", (e) => { if (e.key === "Enter") doFetch($("#url").value); });
$("#paste").addEventListener("click", async () => {
  const t = await api.paste();
  if (t) { $("#url").value = t; doFetch(t); } else toast("الحافظة فاضية. انسخي الرابط أول");
});
$("#go").addEventListener("click", async () => {
  const h = (INFO.heights || []).length ? CHOICE.height : 0;
  const ok = await api.download(INFO, CHOICE.audio, h, CHOICE.mp3);
  if (!ok) { toast("فيه تحميل شغّال، انتظري يخلص"); return; }
  resetDl();
  $("#p-title").textContent = INFO.title;
  $("#p-pct").textContent = "٠٪";
  const est = fmtSize(choiceSize());
  $("#p-eta").textContent = "يبدأ…" + (est ? " (الحجم تقريباً " + est + ")" : "");
  $(".bar").classList.add("indet");
  show("#dl-progress");
});
window.onProgress = (d) => {
  const bar = $(".bar");
  if (d.p > 0) { bar.classList.remove("indet"); $("#p-bar").style.width = d.p + "%"; }
  $("#p-pct").textContent = AR(Math.floor(d.p)) + "٪";
  const amount = d.total ? fmtSize(d.done) + " من " + fmtSize(d.total) : "";
  $("#p-eta").textContent = d.note || [amount, d.speed, d.eta && d.eta !== "Unknown" ? "باقي " + d.eta : ""].filter(Boolean).join(" · ");
};
window.onDone = (r) => {
  show("#dl-progress", false);
  if (r.cancelled) { show("#dl-choose"); return; }
  if (!r.ok) { $("#dl-error").textContent = r.error; show("#dl-error"); show("#dl-choose"); return; }
  lastFile = r.file;
  $("#d-title").textContent = INFO.title + (r.audio ? " — في الموسيقى ← Eman" : " — في الفيديو ← Eman") +
    (r.size ? " (" + fmtSize(r.size) + ")" : "");
  show("#dl-done");
};
$("#cancel").addEventListener("click", () => api.cancel());
$("#open").addEventListener("click", () => lastFile && api.open_file(lastFile));
$("#folder").addEventListener("click", () => lastFile && api.show_in_folder(lastFile));
$("#again").addEventListener("click", () => { resetDl(); show("#dl-hint"); $("#url").value = ""; $("#url").focus(); });
$("#update").addEventListener("click", async () => {
  if (!ready()) return;
  $("#engine").textContent = "جاري التحديث…";
  $("#engine").textContent = await api.update_engine();
});

// ================= التاريخ على الشاشة =================
let pvTimer = null, pvSeq = 0;
function refreshPreview() {
  clearTimeout(pvTimer);
  pvTimer = setTimeout(async () => {
    const seq = ++pvSeq;
    show("#pv-wait");
    if (!api) return;
    const src = await api.preview(S);
    if (seq !== pvSeq) return;
    $("#preview").src = src;
    $("#preview").hidden = false;
    show("#pv-wait", false);
  }, 120);
}
function set(key, val) {
  S[key] = val;
  syncControls();
  refreshPreview();
  api.save_style(S);
}
function syncControls() {
  $$(".seg[data-key]").forEach((seg) => {
    const k = seg.dataset.key;
    seg.querySelectorAll("button").forEach((b) => b.classList.toggle("on", String(S[k]) === b.dataset.v));
  });
  $$("input[type=checkbox][data-key]").forEach((c) => (c.checked = !!S[c.dataset.key]));
  $$(".sw").forEach((b) => b.classList.toggle("on", Number(b.dataset.i) === S.theme));
  $$("#fonts button").forEach((b) => b.classList.toggle("on", Number(b.dataset.i) === S.font));
  $("#pos_y").value = S.pos_y;
  if (document.activeElement !== $("#extra")) $("#extra").value = S.extra_text || "";
  show("#photo-row", !!S.use_photo);
  show("#photo-note", !!S.use_photo);
}
$$(".seg[data-key]").forEach((seg) => seg.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
  const raw = b.dataset.v;
  set(seg.dataset.key, raw === "true" ? true : raw === "false" ? false : Number(raw));
})));
$$("input[type=checkbox][data-key]").forEach((c) => c.addEventListener("change", () => set(c.dataset.key, c.checked)));
$("#pos_y").addEventListener("input", (e) => { S.pos_y = Number(e.target.value); refreshPreview(); });
$("#pos_y").addEventListener("change", () => api.save_style(S));
$("#extra").addEventListener("input", (e) => { S.extra_text = e.target.value; refreshPreview(); api.save_style(S); });

$("#pick").addEventListener("click", async () => {
  if (await api.pick_photo()) { set("use_photo", true); photoNote(true); toast("تم ✓"); }
});
$("#import").addEventListener("click", async () => {
  const r = await api.import_current();
  if (r === 0) { set("use_photo", true); photoNote(true); toast("تم أخذ خلفيتك الحالية ✓"); }
  else if (r === 2) toast("الخلفية الحالية من التطبيق وفيها البطاقة. اختاري صورة من الجهاز", 5000);
  else toast("ما قدرت آخذ الخلفية الحالية، اختاري صورة من الجهاز", 5000);
});
function photoNote(has) {
  $("#photo-note").textContent = has ? "البطاقة تنحط فوق صورتك، وباقي الشاشة يبان زي ما هو."
    : "اختاري خلفيتك عشان تنحط البطاقة فوقها.";
}
function statusText(active, lastAt) {
  if (!active) return "البطاقة مو مركّبة حالياً.";
  const d = new Date(lastAt * 1000);
  return "آخر تحديث: " + d.toLocaleString("ar-SA-u-ca-gregory-nu-arab", { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" });
}
$("#apply").addEventListener("click", async () => {
  const b = $("#apply"); b.disabled = true; b.textContent = "يطبّق…";
  const r = await api.apply(S);
  b.disabled = false; b.textContent = "تطبيق على الشاشة";
  const parts = [];
  if (r.desktop === true) parts.push("سطح المكتب ✓");
  if (r.desktop === false) parts.push("سطح المكتب ✗");
  if (r.lock === true) parts.push("شاشة القفل ✓");
  if (r.lock === false) parts.push(r.need_admin ? "شاشة القفل تحتاج موافقة المسؤول" : "شاشة القفل ✗");
  toast(parts.join(" · ") || "ما تغيّر شي", 5000);
  if (r.ok) $("#status").textContent = statusText(true, Date.now() / 1000);
});
$("#restore").addEventListener("click", async () => {
  const b = $("#restore"); b.disabled = true;
  const r = await api.restore();
  b.disabled = false;
  toast(r.ok ? "تم ✓ رجعت خلفيتك الأصلية ووقف التحديث اليومي" : "ما قدرت أرجّع الخلفية كاملة، جرّبي مرة ثانية", 5000);
  $("#status").textContent = statusText(false);
});

// ================= البداية =================
async function boot() {
  const d = await api.init();
  S = d.style;
  $("#today").textContent = d.today;
  const th = $("#themes");
  d.themes.forEach((t, i) => {
    const b = document.createElement("button");
    b.className = "sw"; b.dataset.i = i;
    const bg = t.glass ? "linear-gradient(135deg, rgba(255,255,255,.55), rgba(0,0,0,.25))" : `linear-gradient(${t.top}, ${t.mid}, ${t.bottom})`;
    b.innerHTML = `<i style="background:${bg}"><b style="background:${t.accent}"></b></i><span>${t.name}</span>`;
    b.addEventListener("click", () => set("theme", i));
    th.appendChild(b);
  });
  const fb = $("#fonts");
  d.fonts.forEach((n, i) => {
    const b = document.createElement("button");
    b.dataset.i = i; b.textContent = n; b.style.fontFamily = `F${i}, var(--font)`; b.style.fontSize = "17px";
    b.addEventListener("click", () => set("font", i));
    fb.appendChild(b);
  });
  const [sw, sh] = d.screen;
  $(".screen").style.aspectRatio = `${sw} / ${sh}`;
  photoNote(d.has_photo);
  $("#status").textContent = statusText(d.active, d.last_at);
  syncControls();
  api.engine_version().then((v) => ($("#engine").textContent = "الإصدار " + v));
}

// نبدأ أول ما يجهز الربط مع الكود (حتى لو جهز قبل ما يتحمّل هذا الملف)
let booting = false;
function tryBoot() {
  if (booting) return;
  const a = window.MOCK_API || (window.pywebview && window.pywebview.api);
  if (!a || typeof a.init !== "function") return;
  booting = true; api = a;
  boot().then(() => (window.__booted = true)).catch((e) => {
    booting = false;
    toast("صار خطأ في تشغيل التطبيق: " + e, 8000);
  });
}
window.addEventListener("pywebviewready", tryBoot);
tryBoot();
const bootPoll = setInterval(() => (window.__booted ? clearInterval(bootPoll) : tryBoot()), 300);
