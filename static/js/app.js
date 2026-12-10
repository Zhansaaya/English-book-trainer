/* Book Words — клиентская часть: озвучка, карточки, тесты, словарь. */
"use strict";
const SPEAK_ICON = '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 5.5a9 9 0 0 1 0 13"/></svg>';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const CSRF = document.querySelector('meta[name="csrf-token"]')?.content || "";

const store = {
  get(key, def) { try { const v = localStorage.getItem("bw." + key); return v === null ? def : v; } catch (e) { return def; } },
  set(key, val) { try { localStorage.setItem("bw." + key, val); } catch (e) { /* хранилище недоступно */ } },
};

async function api(url, data) {
  const opts = data === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": CSRF },
    body: JSON.stringify(data),
  };
  const res = await fetch(url, opts);
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(json.error || ("Ошибка " + res.status));
  return json;
}

function showWarning(text) {
  const box = $("#tts-warning");
  if (box) { box.textContent = text; box.hidden = false; }
}

/* ---------- Озвучка (Web Speech API) ---------- */
const TTS = {
  supported: "speechSynthesis" in window,
  voices: [],
  load() {
    if (!this.supported) return;
    this.voices = speechSynthesis.getVoices();
  },
  english() {
    return this.voices.filter((v) => /^en([-_]|$)/i.test(v.lang));
  },
  allowed() {
    const online = store.get("online", "0") === "1";
    // Онлайн-голоса отправляют текст в интернет — по умолчанию их не используем
    return this.english().filter((v) => online || v.localService);
  },
  current() {
    const list = this.allowed();
    const saved = store.get("voice", "");
    return list.find((v) => v.voiceURI === saved)
      || list.find((v) => /en[-_]GB/i.test(v.lang))
      || list.find((v) => /en[-_]US/i.test(v.lang))
      || list[0] || null;
  },
  clean(text) {
    return String(text).replace(/\((US|UK)\)/g, "").replace(/\s*\/\s*/g, ", or ").replace(/_{2,}/g, "blank").trim();
  },
  speak(text, rate) {
    if (!this.supported) { showWarning("Ваш браузер не поддерживает озвучку. Попробуйте Microsoft Edge или Google Chrome."); return false; }
    this.load();
    const voice = this.current();
    if (!voice) {
      showWarning("Не найден английский голос на этом компьютере. Как его добавить — в настройках озвучки (значок динамика в шапке).");
      return false;
    }
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(this.clean(text));
    u.voice = voice;
    u.lang = voice.lang;
    u.rate = rate || parseFloat(store.get("rate", "0.9")) || 0.9;
    speechSynthesis.speak(u);
    return true;
  },
};
if (TTS.supported) {
  TTS.load();
  speechSynthesis.addEventListener?.("voiceschanged", () => { TTS.load(); initSettings(); });
}

document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-say]");
  if (b) { e.preventDefault(); TTS.speak(b.dataset.say); }
});

/* ---------- Общие формы ---------- */
document.addEventListener("submit", (e) => {
  const f = e.target;
  if (f.dataset.confirm && !confirm(f.dataset.confirm)) { e.preventDefault(); return; }
  if (f.id === "bulk-form" && f.elements.action.value === "delete") {
    const n = $$(".row-check:checked", f).length;
    if (n && !confirm(`Удалить выбранные слова (${n})? Прогресс по ним тоже удалится.`)) { e.preventDefault(); return; }
  }
  if (f.dataset.busy) {
    const btn = $("button", f);
    if (btn) { btn.disabled = true; btn.textContent = f.dataset.busy; }
  }
});

/* ---------- Словарь ---------- */
function initDictionary() {
  $("#select-all")?.addEventListener("change", (e) => $$(".row-check").forEach((c) => (c.checked = e.target.checked)));
  $$("[data-fav]").forEach((b) => b.addEventListener("click", async () => {
    try {
      const r = await api(`/api/word/${b.dataset.fav}/favorite`, {});
      b.textContent = r.favorite ? "★" : "☆";
      b.classList.toggle("on", !!r.favorite);
    } catch (err) { alert(err.message); }
  }));
  $$("[data-ru-for]").forEach((inp) => {
    const save = async () => {
      const ru = inp.value.trim();
      if (!ru || inp.dataset.saved === ru) return;
      try {
        await api(`/api/word/${inp.dataset.ruFor}/ru`, { ru });
        inp.dataset.saved = ru;
        inp.classList.add("saved");
      } catch (err) { alert(err.message); }
    };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save(); } });
    inp.addEventListener("input", () => inp.classList.remove("saved"));
    inp.addEventListener("blur", save);
  });
}

/* ---------- Карточки ---------- */
function wordContext(w) {
  let html = "";
  if (w.meaning) html += `<p><span class="muted">Значение в книге:</span> ${esc(w.meaning)}</p>`;
  if (w.sentence) {
    html += `<p class="sentence">“${esc(w.sentence)}” <button type="button" class="icon" data-say="${esc(w.sentence)}">${SPEAK_ICON}</button></p>`;
    if (w.sentence_ru) html += `<p class="muted">${esc(w.sentence_ru)}</p>`;
  }
  if (w.needs_review) html += `<p class="small"><span class="tag warn">перевод требует проверки</span></p>`;
  return html;
}
const ipaHtml = (w) => w.ipa ? `<div class="ipa">/${esc(w.ipa)}/</div>` : `<div class="muted small">транскрипция: нет данных</div>`;
const metaText = (w) => [w.ch_number != null ? `Глава ${w.ch_number}. ${w.ch_title}` : "", w.section, w.pos_ru !== "—" ? w.pos_ru : ""].filter(Boolean).join(" · ");

function initFlashcards() {
  const form = $("#cards-setup");
  if (!form) return;
  const area = $("#cards-area"), done = $("#cards-done");
  let queue = [], pos = 0, flipped = false, side = "en", autosay = false, total = 0, counts = {}, requeued = {};

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    side = fd.get("side");
    autosay = !!fd.get("autosay");
    const params = new URLSearchParams({ mode: fd.get("mode"), limit: fd.get("limit") });
    if (fd.get("chapter")) params.set("chapter", fd.get("chapter"));
    if (fd.get("mode") === "chapter" && !fd.get("chapter")) { alert("Выберите главу."); return; }
    const data = await api("/api/cards?" + params).catch((err) => { alert(err.message); return null; });
    if (!data) return;
    queue = data.cards; pos = 0; total = queue.length; counts = { again: 0, hard: 0, good: 0, easy: 0 }; requeued = {};
    done.hidden = true;
    if (!queue.length) {
      const msg = { due: "На сегодня повторять нечего — отлично! Можно взять новые слова.", new: "Новых слов не осталось.",
        favorites: "В избранном пока нет слов (★ в словаре).", hard: "Слов с ошибками нет." }[fd.get("mode")] || "Слов не найдено.";
      area.hidden = true;
      done.innerHTML = `<p>${esc(msg)}</p><a class="btn primary" href="/flashcards?mode=new">Новые слова</a>`;
      done.hidden = false;
      return;
    }
    area.hidden = false;
    show();
    $("#card").focus();
  });

  function show() {
    const w = queue[pos];
    flipped = false;
    const front = side === "ru" && w.ru ? `<div>${esc(w.ru)}</div>` : `<div>${esc(w.en)}</div>${ipaHtml(w)}`;
    $("#card-meta").textContent = metaText(w);
    $("#card-front").innerHTML = front;
    $("#card-back").hidden = true;
    $("#grades").hidden = true;
    $("#btn-flip").hidden = false;
    $("#card-next").textContent = "";
    $("#cards-counter").textContent = `Карточка ${Math.min(pos + 1, queue.length)} из ${queue.length}`;
    $("#cards-bar").style.width = (100 * pos / queue.length) + "%";
    if (autosay && side !== "ru") TTS.speak(w.en);
  }

  function flip() {
    if (flipped || !queue[pos]) return;
    const w = queue[pos];
    flipped = true;
    const main = side === "ru" && w.ru
      ? `<div class="big-ru">${esc(w.en)}</div>${ipaHtml(w)}`
      : `<div class="big-ru">${w.ru ? esc(w.ru) : '<span class="muted">перевода нет — добавьте в словаре</span>'}</div>`;
    $("#card-back").innerHTML = main + wordContext(w);
    $("#card-back").hidden = false;
    $("#grades").hidden = false;
    $("#btn-flip").hidden = true;
    if (autosay && side === "ru") TTS.speak(w.en);
  }

  async function grade(g) {
    if (!flipped) return;
    const w = queue[pos];
    flipped = false;
    try {
      const r = await api("/api/review", { word_id: w.id, grade: g });
      counts[g]++;
      var note = `«${w.en}»: ` + (g === "again" ? "покажу ещё раз в конце." : `следующее повторение ${r.due}.`);
      if (g === "again" && (requeued[w.id] || 0) < 2) { requeued[w.id] = (requeued[w.id] || 0) + 1; queue.push(w); }
    } catch (err) { alert(err.message); flipped = true; return; }
    pos++;
    if (pos >= queue.length) finish(); else { show(); $("#card-next").textContent = note; }
  }

  function finish() {
    area.hidden = true;
    done.innerHTML = `<h2>Готово!</h2>
      <p>Карточек: ${total}. Не знаю — ${counts.again}, трудно — ${counts.hard}, хорошо — ${counts.good}, легко — ${counts.easy}.</p>
      <p class="muted small">Всё сохранено. Слова вернутся в «Повторение» по расписанию.</p>
      <div class="row-wrap"><button class="btn primary" id="cards-again">Ещё карточки</button>
      <a class="btn" href="/quiz">Пройти тест</a><a class="btn" href="/progress">Прогресс</a></div>`;
    done.hidden = false;
    $("#cards-again").addEventListener("click", () => form.requestSubmit());
  }

  $("#btn-flip").addEventListener("click", flip);
  $("#btn-say").addEventListener("click", () => queue[pos] && TTS.speak(queue[pos].en));
  $("#card").addEventListener("click", (e) => { if (!e.target.closest("button")) flip(); });
  $$("#grades [data-grade]").forEach((b) => b.addEventListener("click", () => grade(b.dataset.grade)));
  document.addEventListener("keydown", (e) => {
    if (area.hidden || ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
    if (e.key === " " || e.key === "Enter") { e.preventDefault(); flip(); }
    const map = { 1: "again", 2: "hard", 3: "good", 4: "easy" };
    if (map[e.key]) grade(map[e.key]);
  });
}

/* ---------- Тесты ---------- */
const normAnswer = (s) => String(s).toLowerCase().replace(/[’‘`]/g, "'").replace(/\s+/g, " ").replace(/[.!?,;]+$/, "").trim();
function lev(a, b) {
  const m = a.length, n = b.length, d = Array.from({ length: m + 1 }, (_, i) => [i]);
  for (let j = 1; j <= n; j++) d[0][j] = j;
  for (let i = 1; i <= m; i++) for (let j = 1; j <= n; j++)
    d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
  return d[m][n];
}
const TASKS = {
  en_ru: "Выберите правильный перевод",
  ru_en: "Выберите английское слово",
  type_en: "Напишите слово по-английски",
  listen: "Прослушайте и выберите слово, которое прозвучало",
  gap: "Вставьте пропущенное слово в предложение из книги",
};

function initQuiz() {
  const form = $("#quiz-setup");
  if (!form) return;
  const area = $("#quiz-area"), result = $("#quiz-result");
  let qs = [], i = 0, score = 0, mistakes = [], answered = false, mode = "", chapter = null;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    mode = fd.get("mode");
    chapter = fd.get("chapter") ? parseInt(fd.get("chapter"), 10) : null;
    if (mode === "chapter" && !chapter) { alert("Для этого режима выберите главу."); return; }
    const params = new URLSearchParams({ mode, count: fd.get("count") });
    if (chapter) params.set("chapter", chapter);
    const data = await api("/api/quiz?" + params).catch((err) => { alert(err.message); return null; });
    if (!data) return;
    qs = data.questions; i = 0; score = 0; mistakes = [];
    result.hidden = true;
    if (!qs.length) {
      area.hidden = true;
      result.innerHTML = `<p>${esc(data.message || "Нет вопросов.")}</p>`;
      result.hidden = false;
      return;
    }
    area.hidden = false;
    render();
  });

  function render() {
    const q = qs[i];
    answered = false;
    $("#quiz-counter").textContent = `Вопрос ${i + 1} из ${qs.length}`;
    $("#quiz-score").textContent = `Верно: ${score}`;
    $("#quiz-bar").style.width = (100 * i / qs.length) + "%";
    $("#quiz-task").textContent = TASKS[q.type] + (q.word.ch_number != null ? ` · Глава ${q.word.ch_number}` : "");
    const prompt = $("#quiz-prompt");
    prompt.className = "quiz-prompt" + (q.type === "gap" ? " sentence-prompt" : "");
    if (q.type === "listen") {
      prompt.innerHTML = `<button type="button" class="btn" id="listen-btn">${SPEAK_ICON} Прослушать ещё раз</button>`;
      $("#listen-btn").addEventListener("click", () => TTS.speak(q.word.en));
      TTS.speak(q.word.en);
    } else if (q.type === "en_ru") {
      prompt.innerHTML = `${esc(q.prompt)} <button type="button" class="icon" data-say="${esc(q.word.en)}">${SPEAK_ICON}</button>`;
    } else {
      prompt.textContent = q.type === "gap" ? `“${q.prompt}”` : q.prompt;
    }
    const body = $("#quiz-body");
    if (q.type === "type_en") {
      body.innerHTML = `<form class="type-answer" id="type-form" autocomplete="off">
          <input id="type-input" placeholder="Ответ по-английски" autocapitalize="off" spellcheck="false">
          <button class="btn primary">Проверить</button><button type="button" class="btn" id="dont-know">Не знаю</button></form>
        <p class="muted small">Можно без «to» и артикля: «record» вместо «to record».</p>`;
      $("#type-form").addEventListener("submit", (e) => { e.preventDefault(); checkTyped($("#type-input").value); });
      $("#dont-know").addEventListener("click", () => checkTyped(""));
      $("#type-input").focus();
    } else {
      body.innerHTML = `<div class="options">${q.options.map((o, k) =>
        `<button type="button" class="btn" data-opt="${esc(o)}">${k + 1}. ${esc(o)}</button>`).join("")}</div>`;
      $$("[data-opt]", body).forEach((b) => b.addEventListener("click", () => choose(b)));
    }
    $("#quiz-feedback").hidden = true;
    $("#quiz-next").hidden = true;
  }

  function choose(btn) {
    if (answered) return;
    const q = qs[i];
    const ok = btn.dataset.opt === q.answer;
    $$("[data-opt]").forEach((b) => {
      b.disabled = true;
      if (b.dataset.opt === q.answer) b.classList.add("right");
    });
    if (!ok) btn.classList.add("wrong");
    finishQuestion(ok, "");
  }

  function checkTyped(value) {
    if (answered) return;
    const q = qs[i];
    const v = normAnswer(value);
    const ok = !!v && q.accept.includes(v);
    let note = "";
    if (!ok && v && q.accept.some((a) => a.length > 4 && lev(v, a) === 1)) note = "Почти! Похоже на опечатку — проверьте написание.";
    $("#type-input").disabled = true;
    $$("#type-form button").forEach((b) => (b.disabled = true));
    finishQuestion(ok, note);
  }

  function finishQuestion(ok, note) {
    answered = true;
    const q = qs[i], w = q.word;
    if (ok) score++; else mistakes.push(w);
    api("/api/quiz/answer", { word_id: w.id, correct: ok, mode: q.type }).catch(() => {});
    const fb = $("#quiz-feedback");
    fb.className = "feedback " + (ok ? "ok" : "bad");
    fb.innerHTML = `<b>${ok ? "Верно!" : "Неверно."}</b> ${esc(note)}
      <p><button type="button" class="icon" data-say="${esc(w.en)}">${SPEAK_ICON}</button> <b>${esc(w.en)}</b> — ${esc(w.ru || "перевод не указан")}</p>
      ${q.type === "gap" && q.in_text ? `<p class="small">В книге: «${esc(q.in_text)}»</p>` : ""}${wordContext(w)}`;
    fb.hidden = false;
    $("#quiz-score").textContent = `Верно: ${score}`;
    const next = $("#quiz-next");
    next.hidden = false;
    next.textContent = i + 1 < qs.length ? "Дальше →" : "Показать результат";
    next.focus();
  }

  $("#quiz-next").addEventListener("click", () => {
    i++;
    if (i < qs.length) render(); else showResult();
  });
  document.addEventListener("keydown", (e) => {
    if (area.hidden) return;
    const q = qs[i];
    if (!answered && q && q.options && /^[1-9]$/.test(e.key) && document.activeElement.tagName !== "INPUT") {
      const b = $$("[data-opt]")[parseInt(e.key, 10) - 1];
      if (b) choose(b);
    }
  });

  async function showResult() {
    area.hidden = true;
    await api("/api/quiz/finish", { mode, chapter, total: qs.length, correct: score }).catch(() => {});
    const pct = Math.round(100 * score / qs.length);
    const list = mistakes.length
      ? `<h3>Ошибки (${mistakes.length})</h3><table class="table">${mistakes.map((w) =>
        `<tr><td><button type="button" class="icon" data-say="${esc(w.en)}">${SPEAK_ICON}</button> ${esc(w.en)}</td><td>${esc(w.ru)}</td></tr>`).join("")}</table>
        <p class="muted small">Эти слова добавлены в повторение на сегодня.</p>`
      : `<p>Без ошибок! 🎉</p>`;
    result.innerHTML = `<h2>Результат</h2><div class="result-score">${score} из ${qs.length} · ${pct}%</div>${list}
      <div class="row-wrap"><button class="btn primary" id="quiz-again">Пройти ещё раз</button>
      ${mistakes.length ? '<a class="btn" href="/quiz?mode=mistakes">Тест по ошибкам</a>' : ""}
      <a class="btn" href="/review">Повторение</a><a class="btn" href="/progress">Прогресс</a></div>`;
    result.hidden = false;
    $("#quiz-again").addEventListener("click", () => form.requestSubmit());
  }
}

/* ---------- Настройки озвучки ---------- */
function initSettings() {
  const sel = $("#voice-select");
  if (!sel) return;
  const status = $("#voice-status");
  if (!TTS.supported) { status.textContent = "Браузер не поддерживает озвучку."; return; }
  TTS.load();
  const online = $("#voice-online");
  online.checked = store.get("online", "0") === "1";
  const list = TTS.allowed();
  const cur = TTS.current();
  sel.innerHTML = list.map((v) => `<option value="${esc(v.voiceURI)}" ${cur && v.voiceURI === cur.voiceURI ? "selected" : ""}>
    ${esc(v.name)} (${esc(v.lang)})${v.localService ? "" : " — онлайн"}</option>`).join("");
  const all = TTS.english().length;
  if (!list.length) {
    status.textContent = all
      ? "Есть только онлайн-голоса. Отметьте «показывать онлайн-голоса», если согласны, что текст будет отправляться в интернет."
      : "Английских голосов не найдено. Добавьте голос в Windows (инструкция ниже).";
  } else {
    status.textContent = `Найдено английских голосов: ${list.length}.`;
  }
  const rate = $("#voice-rate");
  rate.value = store.get("rate", "0.9");
  $("#rate-value").textContent = rate.value;
  if (!sel.dataset.bound) {
    sel.dataset.bound = "1";
    sel.addEventListener("change", () => store.set("voice", sel.value));
    rate.addEventListener("input", () => { store.set("rate", rate.value); $("#rate-value").textContent = rate.value; });
    online.addEventListener("change", () => { store.set("online", online.checked ? "1" : "0"); initSettings(); });
    $("#voice-play").addEventListener("click", () => TTS.speak($("#voice-test").value));
  }
}

/* ---------- Запуск ---------- */
document.addEventListener("DOMContentLoaded", () => {
  const page = document.body.dataset.page;
  if (page === "dictionary") initDictionary();
  if (page === "flashcards") initFlashcards();
  if (page === "quiz") initQuiz();
  if (page === "settings") initSettings();
  if (page === "quiz" && new URLSearchParams(location.search).get("mode")) {
    // переход по ссылке «Тест по ошибкам» / «Тест по главе» — сразу начать
    if (new URLSearchParams(location.search).get("autostart") !== "0") $("#quiz-setup")?.requestSubmit();
  }
  if (page === "flashcards" && document.body.querySelector("[data-autostart]")) $("#cards-setup")?.requestSubmit();
});
