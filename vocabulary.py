"""Создание словаря: извлечение слов из текста книги, нормализация,
начальная форма, оценка сложности и запись в базу без дублей.

Важно: здесь ничего не выдумывается. Для загруженных книг перевод и
транскрипция остаются пустыми и помечаются «требует проверки» — их можно
заполнить вручную на странице словаря.
"""
import json
import re
from collections import Counter

from database import get_db, now

# Служебные слова, которые не включаются в словарь
STOPWORDS = set("""
a an the and or but if then else than so as at by for from in into of on onto off out over to up down with without
about above after again against all also am any are aren't be because been before being below between both can can't
cannot could couldn't did didn't do does doesn't doing don't during each few further had hadn't has hasn't have haven't
having he he'd he'll he's her here here's hers herself him himself his how how's i i'd i'll i'm i've is isn't it it's its
itself let's me more most mustn't my myself no nor not now once only other ought our ours ourselves own same shan't she
she'd she'll she's should shouldn't some such that that's their theirs them themselves there there's these they they'd
they'll they're they've this those through too under until very was wasn't we we'd we'll we're we've were weren't what
what's when when's where where's which while who who's whom why why's will won't would wouldn't you you'd you'll you're
you've your yours yourself yourselves yes oh ok mr mrs ms dr etc via per just still even also yet ever never very really
one two three four five six seven eight nine ten
along towards toward against across behind beyond upon within among around near since though although
unless whether whose onto shall may might must got get gets
""".split())

PARTICLES = {"up", "down", "out", "off", "on", "in", "away", "back", "over", "around", "through", "along"}
# Распространённые глаголы, образующие фразовые глаголы (give up, look after …)
PHRASAL_BASES = set("""
get got gets getting give gave given gives giving go went gone goes going come came comes coming take took taken takes
taking put puts putting look looked looks looking turn turned turns turning make made makes making set sets setting
bring brought brings bringing break broke broken breaks breaking pick picked picks picking call called calls calling
find found finds finding run ran runs running cut cuts cutting carry carried carries carrying keep kept keeps keeping
hold held holds holding fill filled fills filling work worked works working sit sat sits sitting stand stood stands
standing wake woke woken wakes waking grow grew grown grows growing check checked checks checking hang hung hangs
""".split())

POS_RU = {"n": "сущ.", "v": "глагол", "adj": "прил.", "adv": "нареч.", "phr": "фраза", "idiom": "идиома",
          "num": "числ.", "prep": "предлог", "": "—"}

REGION_RE = re.compile(r"\s*\((US|UK)\)")


def normalize(en):
    s = en.lower().replace("’", "'")
    s = REGION_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def region_of(en):
    found = set(re.findall(r"\((US|UK)\)", en))
    if len(found) == 1 and "/" not in en:
        return found.pop()
    return ""


def guess_lemma(word, pos=""):
    """Начальная форма по простым правилам. Для фраз — сама фраза.
    Это эвристика, поэтому в интерфейсе она помечена как автоматическая."""
    w = normalize(word)
    if " " in w or "/" in w:
        return w
    if w.endswith("ing") and len(w) > 5:
        stem = w[:-3]
        if len(stem) > 2 and stem[-1] == stem[-2] and stem[-1] not in "lsz":
            stem = stem[:-1]
        return stem
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if re.search(r"(ches|shes|sses|xes|zes)$", w):
        return w[:-2]
    if w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3:
        return w[:-1]
    if w.endswith("ied") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("ed") and len(w) > 4 and not w.endswith("eed"):
        return w[:-2]
    return w


def estimate_level(word, freq_in_book):
    """Оценка сложности для слов загруженной книги (1–3): длина слова и частота в книге."""
    w = word.replace("-", "")
    score = 1 if len(w) <= 5 else 2 if len(w) <= 9 else 3
    if freq_in_book >= 8:
        score -= 1
    elif freq_in_book == 1 and len(w) > 7:
        score += 1
    return max(1, min(3, score))


SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'“])")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*[A-Za-z]|[A-Za-z]")


def extract_vocabulary(chapters, min_len=3):
    """Возвращает по главам список слов и выражений с предложением-контекстом из книги.
    Служебные слова и имена собственные (слова, которые ни разу не встретились со строчной
    буквы) пропускаются. Каждое слово сохраняется один раз — в первой главе, где оно есть."""
    lower_seen = Counter()
    sentences_by_ch = []
    for ch in chapters:
        text = re.sub(r"\s*\n\s*", " ", ch["text"])
        sents = [s.strip() for s in SENT_SPLIT.split(text) if len(s.strip()) > 2]
        sentences_by_ch.append(sents)
        for s in sents:
            toks = WORD_RE.findall(s)
            for t in toks:
                if not t[0].isupper():
                    lower_seen[t.lower().strip("'")] += 1

    # 1) частота каждого слова во всей книге
    total = Counter()
    for sents in sentences_by_ch:
        for s in sents:
            for t in WORD_RE.findall(s):
                total[t.lower().strip("'")] += 1

    def keep(w):
        return (len(w) >= min_len and w not in STOPWORDS and re.fullmatch(r"[a-z][a-z'\-]*", w)
                and lower_seen[w] > 0)          # слово только с заглавной буквы — имя собственное

    # 2) формы одного слова объединяются (crashed → crash), только если начальная
    #    форма действительно встречается в книге — так эвристика не создаёт новых слов
    def key_of(w):
        lemma = guess_lemma(w)
        return lemma if lemma != w and total[lemma] and keep(lemma) else w

    # 3) каждое слово попадает в словарь один раз — в главу, где оно встретилось впервые
    seen = {}
    out = []
    for ch, sents in zip(chapters, sentences_by_ch):
        items = {}
        for s in sents:
            low = [t.lower().strip("'") for t in WORD_RE.findall(s)]
            found = []
            for i, w in enumerate(low):
                if not keep(w):
                    continue
                if w in PHRASAL_BASES and i + 1 < len(low) and low[i + 1] in PARTICLES:
                    found.append((f"{w} {low[i + 1]}", "phr", f"{w} {low[i + 1]}"))
                found.append((key_of(w), "", w))
            for key, pos, form in found:
                if key in seen:
                    it = seen[key]
                    it["count"] += 1
                    if len(it["sentence"]) > 220 and len(s) <= 220:   # нашлось предложение покороче
                        it["sentence"] = s
                    continue
                it = {"en": key, "pos": pos, "sentence": s, "count": 1, "form": form}
                seen[key] = items[key] = it
        out.append((ch, list(items.values())))

    for ch, items in out:
        for it in items:
            it["sentence"] = excerpt(it["sentence"], it["form"])
            it["lemma"] = it["en"] if " " in it["en"] else guess_lemma(it["en"])
            it["level"] = estimate_level(it["en"], total[it["en"].split()[0]])
    return out


def excerpt(sentence, form, limit=220):
    """Длинное «предложение» (таблица, список ответов) обрезается до фрагмента вокруг слова."""
    if len(sentence) <= limit:
        return sentence
    m = re.search(r"\b" + re.escape(form) + r"\b", sentence, re.I)
    pos = m.start() if m else 0
    a = max(0, pos - limit // 2)
    b = min(len(sentence), a + limit)
    a = sentence.rfind(" ", 0, a) + 1 if a else 0
    b2 = sentence.find(" ", b)
    b = len(sentence) if b2 == -1 else b2
    return ("… " if a else "") + sentence[a:b].strip() + (" …" if b < len(sentence) else "")


# ---------- Запись в базу ----------

def upsert_chapter(db, book_id, number, title, page_start):
    db.execute(
        "INSERT INTO chapters(book_id, number, title, page_start) VALUES (?,?,?,?) "
        "ON CONFLICT(book_id, number) DO UPDATE SET title=excluded.title, page_start=excluded.page_start",
        (book_id, number, title, page_start),
    )
    return db.execute("SELECT id FROM chapters WHERE book_id=? AND number=?", (book_id, number)).fetchone()["id"]


def upsert_word(db, book_id, chapter_id, section, data):
    """Добавляет слово или обновляет существующее. Записи, которые пользователь правил
    вручную, не перезаписываются. Прогресс (таблица progress) не затрагивается."""
    en = data["en"].strip()
    norm = normalize(en)
    row = db.execute(
        "SELECT id, user_edited FROM words WHERE book_id=? AND chapter_id IS ? AND section=? AND en_norm=?",
        (book_id, chapter_id, section, norm),
    ).fetchone()
    fields = dict(
        lemma=data.get("lemma") or guess_lemma(en, data.get("pos", "")),
        pos=data.get("pos", ""), region=region_of(en), ipa=data.get("ipa", ""),
        ru=data.get("ru", ""), meaning=data.get("definition", "") or data.get("meaning", ""),
        sentence=data.get("example", "") or data.get("sentence", ""),
        sentence_ru=data.get("example_ru", "") or data.get("sentence_ru", ""),
        page=data.get("page"), level=int(data.get("level") or 2),
        needs_review=int(data.get("needs_review", 1)),
    )
    if not row and db.execute(
        "SELECT 1 FROM deleted_words WHERE book_id=? AND chapter_id IS ? AND section=? AND en_norm=?",
        (book_id, chapter_id, section, norm),
    ).fetchone():
        return None, False                       # пользователь удалил это слово — не возвращаем
    if row:
        if row["user_edited"]:
            return row["id"], False
        cur_ru = db.execute("SELECT ru FROM words WHERE id=?", (row["id"],)).fetchone()["ru"]
        if cur_ru == fields["ru"]:
            fields.pop("needs_review")          # перевод не изменился — отметку «проверено» не трогаем
        sets = ", ".join(f"{k}=?" for k in fields)
        db.execute(f"UPDATE words SET {sets} WHERE id=?", (*fields.values(), row["id"]))
        return row["id"], False
    cols = ["book_id", "chapter_id", "section", "en", "en_norm", "created_at", *fields]
    vals = [book_id, chapter_id, section, en, norm, now(), *fields.values()]
    cur = db.execute(f"INSERT INTO words({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
    db.execute("INSERT OR IGNORE INTO progress(word_id) VALUES (?)", (cur.lastrowid,))
    return cur.lastrowid, True


def import_preloaded(json_path, file_hash="preloaded:english-vocabulary-builder"):
    """Импортирует готовый словарь книги (подготовлен заранее из картинок PDF)."""
    db = get_db()
    data = json.load(open(json_path, encoding="utf-8"))
    book = data["book"]
    row = db.execute("SELECT id FROM books WHERE file_hash=?", (file_hash,)).fetchone()
    if row:
        book_id = row["id"]
    else:
        notes = ("Словарь подготовлен заранее: слова считаны со страниц-иллюстраций PDF, переводы "
                 "сделаны с учётом темы раздела и помечены «требует проверки». Транскрипции нет — "
                 "её можно добавить вручную.")
        book_id = db.execute(
            "INSERT INTO books(title, filename, file_hash, source, imported_at, notes) VALUES (?,?,?,?,?,?)",
            (book["title"], "English Vocabulary Builder (PDF)", file_hash, "preloaded", now(), notes),
        ).lastrowid
    added = 0
    for u in data["units"]:
        ch_id = upsert_chapter(db, book_id, u["num"], u["title"], u.get("page"))
        for s in u["sections"]:
            for w in s["words"]:
                w = dict(w, page=s.get("page"))
                _, new = upsert_word(db, book_id, ch_id, s["name"], w)
                added += new
    db.commit()
    return book_id, added


def import_extracted(book_meta, extracted_chapters):
    """Записывает в базу слова, извлечённые из загруженной книги."""
    db = get_db()
    book_id = book_meta["id"]
    added = updated = 0
    for ch, items in extracted_chapters:
        ch_id = upsert_chapter(db, book_id, ch["number"], ch["title"], ch.get("page_start"))
        for it in items:
            data = {"en": it["en"], "pos": it["pos"], "lemma": it["lemma"], "level": it["level"],
                    "sentence": it["sentence"], "page": ch.get("page_start"), "ru": "", "needs_review": 1}
            wid, new = upsert_word(db, book_id, ch_id, "", data)
            added += new
            updated += bool(wid) and not new
    db.commit()
    return added, updated
