"""Тренажёр английских слов по книге — локальный сайт на Flask.

Запуск:  python app.py   →   открыть http://127.0.0.1:5000
"""
import csv
import hashlib
import io
import os
import random
import re
import secrets
import sqlite3
from datetime import date, timedelta

from flask import (Flask, Response, abort, flash, jsonify, redirect, render_template,
                   request, send_from_directory, session, url_for)
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

import book_parser
import database as dbm
import srs
import vocabulary as voc
from database import get_db, now, today

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")          # не внутри static — файлы не доступны из браузера
DATA_JSON = os.path.join(BASE_DIR, "data", "book_vocab.json")
MAX_UPLOAD_MB = 100
PER_PAGE = 60

QUIZ_MODES = {
    "en_ru": "Английский → русский",
    "ru_en": "Русский → английский",
    "type_en": "Напишите слово по-английски",
    "gap": "Вставьте слово в предложение из книги",
    "listen": "Прослушайте и выберите слово",
    "chapter": "Только выбранная глава (разные задания)",
    "mistakes": "Только слова с ошибками",
}
STATUS_RU = {"new": "новое", "learning": "изучается", "learned": "выучено"}
LEVEL_RU = {1: "лёгкое", 2: "среднее", 3: "сложное"}


# ---------- Создание приложения ----------

def _secret_key(instance_path):
    path = os.path.join(instance_path, "secret_key.txt")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(secrets.token_hex(32))
    return open(path, encoding="utf-8").read().strip()


def create_app(instance_path=None):
    app = Flask(__name__, instance_path=instance_path or os.path.join(BASE_DIR, "instance"))
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    app.config.update(SECRET_KEY=_secret_key(app.instance_path),
                      MAX_CONTENT_LENGTH=MAX_UPLOAD_MB * 1024 * 1024,
                      JSON_AS_ASCII=False)
    app.json.ensure_ascii = False
    app.teardown_appcontext(dbm.close_db)

    with app.app_context():
        dbm.init_db()
        db = get_db()
        if os.path.exists(DATA_JSON):
            # Готовый словарь загружается при первом запуске и обновляется, если файл
            # data/book_vocab.json изменился (например, после исправления переводов).
            # Прогресс и ваши ручные правки при этом сохраняются.
            stamp_path = os.path.join(app.instance_path, "preloaded_version.txt")
            current = hashlib.sha256(open(DATA_JSON, "rb").read()).hexdigest()
            saved = open(stamp_path, encoding="utf-8").read().strip() if os.path.exists(stamp_path) else ""
            no_books = db.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 0
            has_preloaded = db.execute("SELECT 1 FROM books WHERE source='preloaded'").fetchone()
            if no_books or (has_preloaded and saved != current):
                if not no_books:
                    dbm.make_backup("before-vocab-update")
                voc.import_preloaded(DATA_JSON)
                with open(stamp_path, "w", encoding="utf-8") as f:
                    f.write(current)
        dbm.daily_backup()

    app.jinja_env.globals.update(csrf_token=lambda: session.get("csrf", ""), STATUS_RU=STATUS_RU,
                                 LEVEL_RU=LEVEL_RU, POS_RU=voc.POS_RU, QUIZ_MODES=QUIZ_MODES)
    register_routes(app)
    return app


# ---------- Вспомогательные функции ----------

def word_dict(r):
    d = dict(r)
    d["status_ru"] = STATUS_RU.get(d.get("status"), "")
    d["pos_ru"] = voc.POS_RU.get(d.get("pos") or "", d.get("pos") or "")
    d["core"] = core_form(d["en"].split("/")[0].strip())
    return d


WORD_SELECT = """
SELECT w.*, p.status, p.correct, p.wrong, p.ease, p.interval, p.reps, p.due_date, p.last_review,
       c.number AS ch_number, c.title AS ch_title, b.title AS book_title
FROM words w
JOIN progress p ON p.word_id = w.id
LEFT JOIN chapters c ON c.id = w.chapter_id
JOIN books b ON b.id = w.book_id
"""


def get_stats():
    r = get_db().execute("""
        SELECT COUNT(*) AS total,
               SUM(p.status='new') AS new, SUM(p.status='learning') AS learning,
               SUM(p.status='learned') AS learned,
               SUM(p.status!='new' AND p.due_date<=?) AS due,
               SUM(w.needs_review) AS review, SUM(w.favorite) AS fav,
               SUM(w.ru='') AS no_ru
        FROM words w JOIN progress p ON p.word_id = w.id""", (today(),)).fetchone()
    s = {k: (r[k] or 0) for k in r.keys()}
    s["percent"] = round(100 * s["learned"] / s["total"], 1) if s["total"] else 0
    s["started_percent"] = round(100 * (s["learned"] + s["learning"]) / s["total"], 1) if s["total"] else 0
    return s


def chapters_grouped():
    rows = get_db().execute("""
        SELECT c.id, c.number, c.title, b.id AS book_id, b.title AS book_title,
               (SELECT COUNT(*) FROM words w WHERE w.chapter_id=c.id) AS cnt
        FROM chapters c JOIN books b ON b.id=c.book_id ORDER BY b.id, c.number""").fetchall()
    groups = {}
    for r in rows:
        groups.setdefault((r["book_id"], r["book_title"]), []).append(r)
    return [(k[1], v) for k, v in groups.items()]


def like(s):
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def core_form(en):
    """«to record» → «record», «purse (US)» → «purse»."""
    s = re.sub(r"\s*\((US|UK)\)", "", en).strip()
    s = re.sub(r"^(to|a|an|the)\s+", "", s, flags=re.I)
    return s


def accepted_answers(en):
    """Варианты ответа, которые засчитываются в письменном тесте."""
    variants = set()
    base = re.sub(r"\s*\((US|UK)\)", "", en).strip()
    for part in [base] + [p.strip() for p in base.split("/")]:
        if not part:
            continue
        variants.add(part.lower())
        variants.add(core_form(part).lower())
    return sorted(v for v in variants if v)


def mask_in_sentence(sentence, en):
    """Заменяет слово в предложении пропуском. Возвращает None, если слово не найдено."""
    if not sentence:
        return None
    for cand in [p.strip() for p in re.sub(r"\s*\((US|UK)\)", "", en).split("/")]:
        core = core_form(cand)
        if not core:
            continue
        words = core.split()
        if len(words) == 1:
            stem = re.escape(core[:-1] if core.endswith("e") and len(core) > 3 else core)
            pat = re.compile(r"\b" + stem + r"[a-z]{0,4}\b", re.I)
        else:
            pat = re.compile(r"\b" + r"\s+".join(re.escape(w) for w in words) + r"\b", re.I)
        m = pat.search(sentence)
        if m:
            return sentence[:m.start()] + "_____" + sentence[m.end():], m.group(0)
    return None


def apply_answer(word_id, correct, mode):
    """Записывает результат ответа (тест или карточка) и обновляет расписание повторений."""
    db = get_db()
    p = db.execute("SELECT * FROM progress WHERE word_id=?", (word_id,)).fetchone()
    if not p:
        return None
    db.execute(f"UPDATE progress SET {'correct' if correct else 'wrong'} = "
               f"{'correct' if correct else 'wrong'} + 1, last_review=? WHERE word_id=?", (now(), word_id))
    db.execute("INSERT INTO reviews(word_id, ts, mode, correct) VALUES (?,?,?,?)",
               (word_id, now(), mode, 1 if correct else 0))
    return dict(p)


def save_schedule(word_id, new):
    get_db().execute("UPDATE progress SET ease=?, reps=?, interval=?, due_date=?, status=? WHERE word_id=?",
                     (new["ease"], new["reps"], new["interval"], new["due_date"], new["status"], word_id))


def human_due(d):
    if not d:
        return ""
    days = (date.fromisoformat(d) - date.today()).days
    if days <= 0:
        return "сегодня"
    if days == 1:
        return "завтра"
    return f"через {days} дн. ({date.fromisoformat(d):%d.%m.%Y})"


# ---------- Маршруты ----------

def register_routes(app):

    @app.before_request
    def csrf_protect():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        if request.method == "POST":
            try:
                token = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
            except RequestEntityTooLarge:
                return  # обработает errorhandler(413)
            if not token or not secrets.compare_digest(token, session["csrf"]):
                abort(400, "Неверный токен формы. Обновите страницу и попробуйте ещё раз.")

    @app.errorhandler(413)
    def too_large(_e):
        flash(f"Файл слишком большой. Максимум — {MAX_UPLOAD_MB} МБ.", "error")
        return redirect(url_for("import_book"))

    @app.errorhandler(400)
    def bad_request(e):
        if request.path.startswith("/api/"):
            return jsonify(error=str(e.description)), 400
        return render_template("error.html", message=e.description), 400

    @app.errorhandler(404)
    def not_found(_e):
        if request.path.startswith("/api/"):
            return jsonify(error="Не найдено"), 404
        return render_template("error.html", message="Страница не найдена."), 404

    # ----- Главная -----
    @app.get("/")
    def index():
        db = get_db()
        books = db.execute("""SELECT b.*, COUNT(w.id) AS cnt FROM books b
                              LEFT JOIN words w ON w.book_id=b.id GROUP BY b.id ORDER BY b.id""").fetchall()
        last = db.execute("SELECT * FROM quiz_sessions ORDER BY id DESC LIMIT 1").fetchone()
        reviewed_today = db.execute("SELECT COUNT(*) FROM reviews WHERE ts >= ?", (today(),)).fetchone()[0]
        return render_template("index.html", s=get_stats(), books=books, last=last,
                               reviewed_today=reviewed_today)

    # ----- Словарь -----
    @app.get("/dictionary")
    def dictionary():
        db = get_db()
        a = request.args
        q = a.get("q", "").strip()
        where, args = [], []
        if q:
            where.append("(w.en_norm LIKE ? ESCAPE '\\' OR pylower(w.ru) LIKE ? ESCAPE '\\' "
                         "OR w.lemma LIKE ? ESCAPE '\\')")
            args += [like(q.lower())] * 3
        if a.get("chapter", type=int):
            where.append("w.chapter_id=?")
            args.append(a.get("chapter", type=int))
        if a.get("level", type=int):
            where.append("w.level=?")
            args.append(a.get("level", type=int))
        if a.get("status") in STATUS_RU:
            where.append("p.status=?")
            args.append(a["status"])
        if a.get("fav"):
            where.append("w.favorite=1")
        if a.get("check"):
            where.append("w.needs_review=1")
        if a.get("nort"):
            where.append("w.ru=''")
        if a.get("pos") in voc.POS_RU:
            where.append("w.pos=?")
            args.append(a["pos"])
        order = {
            "alpha": "sortkey(w.en), w.id",
            "alpha_desc": "sortkey(w.en) DESC, w.id",
            "status": "CASE p.status WHEN 'learning' THEN 0 WHEN 'new' THEN 1 ELSE 2 END, sortkey(w.en)",
            "hard": "p.wrong DESC, p.correct, sortkey(w.en)",
            "level": "w.level, sortkey(w.en)",
        }.get(a.get("sort"), "b.id, c.number, w.id")
        sql_where = (" WHERE " + " AND ".join(where)) if where else ""
        total = db.execute("SELECT COUNT(*) FROM words w JOIN progress p ON p.word_id=w.id "
                           "LEFT JOIN chapters c ON c.id=w.chapter_id JOIN books b ON b.id=w.book_id"
                           + sql_where, args).fetchone()[0]
        page = max(1, a.get("page", 1, type=int))
        pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
        page = min(page, pages)
        rows = db.execute(WORD_SELECT + sql_where + f" ORDER BY {order} LIMIT ? OFFSET ?",
                          args + [PER_PAGE, (page - 1) * PER_PAGE]).fetchall()
        params = {k: v for k, v in a.items() if k != "page" and v}
        return render_template("dictionary.html", words=[word_dict(r) for r in rows], total=total,
                               page=page, pages=pages, params=params, chapters=chapters_grouped(), a=a,
                               sel_chapter=a.get("chapter", type=int), sel_level=a.get("level", type=int))

    @app.route("/word/<int:wid>/edit", methods=["GET", "POST"])
    def edit_word(wid):
        db = get_db()
        row = db.execute(WORD_SELECT + " WHERE w.id=?", (wid,)).fetchone()
        if not row:
            abort(404)
        if request.method == "POST":
            f = request.form
            en = f.get("en", "").strip()
            if not en:
                flash("Английское слово не может быть пустым.", "error")
                return redirect(url_for("edit_word", wid=wid))
            level = f.get("level", type=int) or 2
            try:
                db.execute("""UPDATE words SET en=?, en_norm=?, lemma=?, pos=?, region=?, ipa=?, ru=?, meaning=?,
                              sentence=?, sentence_ru=?, level=?, needs_review=?, favorite=?, user_edited=1
                              WHERE id=?""",
                           (en, voc.normalize(en), f.get("lemma", "").strip(), f.get("pos", ""),
                            voc.region_of(en), f.get("ipa", "").strip(), f.get("ru", "").strip(),
                            f.get("meaning", "").strip(), f.get("sentence", "").strip(),
                            f.get("sentence_ru", "").strip(), max(1, min(3, level)),
                            0 if f.get("checked") else 1, 1 if f.get("favorite") else 0, wid))
                if f.get("reset_progress"):
                    db.execute("UPDATE progress SET status='new', correct=0, wrong=0, ease=2.5, interval=0, "
                               "reps=0, due_date=NULL, last_review=NULL WHERE word_id=?", (wid,))
                db.commit()
            except sqlite3.IntegrityError:
                flash("Такое слово уже есть в этом разделе.", "error")
                return redirect(url_for("edit_word", wid=wid))
            flash("Сохранено.", "ok")
            return redirect(f.get("next") or url_for("dictionary"))
        return render_template("edit_word.html", w=word_dict(row),
                               next=request.args.get("next") or request.referrer or url_for("dictionary"))

    def delete_words(ids):
        db = get_db()
        for wid in ids:
            r = db.execute("SELECT book_id, chapter_id, section, en_norm FROM words WHERE id=?", (wid,)).fetchone()
            if r:
                db.execute("INSERT OR IGNORE INTO deleted_words VALUES (?,?,?,?)", tuple(r))
                db.execute("DELETE FROM words WHERE id=?", (wid,))
        db.commit()

    @app.post("/word/<int:wid>/delete")
    def delete_word(wid):
        delete_words([wid])
        flash("Слово удалено.", "ok")
        return redirect(request.form.get("next") or url_for("dictionary"))

    @app.post("/words/bulk")
    def bulk_words():
        ids = [int(i) for i in request.form.getlist("ids") if i.isdigit()]
        action = request.form.get("action")
        db = get_db()
        if not ids:
            flash("Не выбрано ни одного слова.", "error")
        elif action == "delete":
            dbm.make_backup("before-bulk-delete")
            delete_words(ids)
            flash(f"Удалено слов: {len(ids)}. Резервная копия сохранена.", "ok")
        elif action in ("verify", "favorite", "unfavorite"):
            col, val = {"verify": ("needs_review", 0), "favorite": ("favorite", 1),
                        "unfavorite": ("favorite", 0)}[action]
            db.executemany(f"UPDATE words SET {col}=? WHERE id=?", [(val, i) for i in ids])
            db.commit()
            flash(f"Обновлено слов: {len(ids)}.", "ok")
        return redirect(request.form.get("next") or url_for("dictionary"))

    @app.post("/api/word/<int:wid>/favorite")
    def api_favorite(wid):
        db = get_db()
        db.execute("UPDATE words SET favorite = 1 - favorite WHERE id=?", (wid,))
        db.commit()
        r = db.execute("SELECT favorite FROM words WHERE id=?", (wid,)).fetchone()
        if not r:
            abort(404)
        return jsonify(favorite=r["favorite"])

    @app.post("/api/word/<int:wid>/ru")
    def api_set_ru(wid):
        ru = (request.get_json(silent=True) or {}).get("ru", "").strip()[:500]
        db = get_db()
        cur = db.execute("UPDATE words SET ru=?, user_edited=1, needs_review=0 WHERE id=?", (ru, wid))
        db.commit()
        if not cur.rowcount:
            abort(404)
        return jsonify(ok=True, ru=ru)

    @app.get("/export.csv")
    def export_csv():
        rows = get_db().execute(WORD_SELECT + " ORDER BY b.id, c.number, w.id").fetchall()
        buf = io.StringIO()
        wr = csv.writer(buf, delimiter=";")
        wr.writerow(["english", "lemma", "pos", "ipa", "russian", "meaning", "sentence", "sentence_ru",
                     "book", "chapter", "section", "page", "level", "status", "correct", "wrong", "next_review"])
        for r in rows:
            wr.writerow([r["en"], r["lemma"], r["pos"], r["ipa"], r["ru"], r["meaning"], r["sentence"],
                         r["sentence_ru"], r["book_title"], f'{r["ch_number"]} {r["ch_title"]}', r["section"],
                         r["page"], r["level"], r["status"], r["correct"], r["wrong"], r["due_date"] or ""])
        data = "﻿" + buf.getvalue()        # BOM — чтобы Excel правильно открыл русский текст
        return Response(data, mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=my_vocabulary.csv"})

    # ----- Карточки и повторение -----
    @app.get("/flashcards")
    def flashcards():
        return render_template("flashcards.html", chapters=chapters_grouped(), s=get_stats(),
                               mode=request.args.get("mode", "new"),
                               chapter=request.args.get("chapter", type=int), review_page=False)

    @app.get("/review")
    def review():
        db = get_db()
        forecast = []
        for i in range(1, 8):
            d = (date.today() + timedelta(days=i)).isoformat()
            n = db.execute("SELECT COUNT(*) FROM progress WHERE status!='new' AND due_date=?", (d,)).fetchone()[0]
            forecast.append((date.fromisoformat(d), n))
        return render_template("flashcards.html", chapters=chapters_grouped(), s=get_stats(), mode="due",
                               chapter=None, review_page=True, forecast=forecast,
                               max_forecast=max([n for _, n in forecast] + [1]))

    @app.get("/api/cards")
    def api_cards():
        a = request.args
        mode = a.get("mode", "due")
        chapter = a.get("chapter", type=int)
        limit = max(1, min(a.get("limit", 20, type=int), 300))
        where, args = [], []
        if chapter:
            where.append("w.chapter_id=?")
            args.append(chapter)
        if mode == "due":
            where.append("p.status!='new' AND p.due_date<=?")
            args.append(today())
            order = "p.due_date, random()"
        elif mode == "new":
            where.append("p.status='new'")
            order = "b.id, c.number, w.id"
        elif mode == "favorites":
            where.append("w.favorite=1")
            order = "random()"
        elif mode == "hard":
            where.append("p.wrong>0")
            order = "(p.wrong - p.correct) DESC, p.wrong DESC"
        else:  # chapter — сначала невыученные
            order = "(p.status='learned'), random()"
        sql = WORD_SELECT + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {order} LIMIT ?"
        rows = get_db().execute(sql, args + [limit]).fetchall()
        return jsonify(cards=[word_dict(r) for r in rows])

    @app.post("/api/review")
    def api_review():
        data = request.get_json(silent=True) or {}
        grade = srs.GRADES.get(data.get("grade"))
        wid = data.get("word_id")
        if grade is None or not isinstance(wid, int):
            abort(400, "Неверные данные")
        p = apply_answer(wid, grade >= 3, "flashcard")
        if p is None:
            abort(404)
        new = srs.schedule(p, grade)
        save_schedule(wid, new)
        get_db().commit()
        return jsonify(ok=True, status=new["status"], status_ru=STATUS_RU[new["status"]],
                       due=human_due(new["due_date"]), interval=new["interval"])

    # ----- Тесты -----
    @app.get("/quiz")
    def quiz():
        return render_template("quiz.html", chapters=chapters_grouped(), s=get_stats(),
                               mode=request.args.get("mode", "en_ru"),
                               chapter=request.args.get("chapter", type=int))

    @app.get("/api/quiz")
    def api_quiz():
        a = request.args
        mode = a.get("mode", "en_ru")
        if mode not in QUIZ_MODES:
            abort(400, "Неизвестный режим")
        chapter = a.get("chapter", type=int)
        count = max(3, min(a.get("count", 10, type=int), 100))
        db = get_db()
        if mode == "chapter" and not chapter:
            abort(400, "Выберите главу")
        where, args = [], []
        if chapter:
            where.append("w.chapter_id=?")
            args.append(chapter)
        if mode in ("en_ru", "ru_en", "type_en", "chapter"):
            where.append("w.ru!=''")
        if mode == "gap":
            where.append("w.sentence!=''")
        if mode == "mistakes":
            where.append("p.wrong>0")
            order = "(p.wrong - p.correct) DESC, p.last_review DESC"
        else:
            order = "random()"
        sql = WORD_SELECT + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {order} LIMIT ?"
        pool = [word_dict(r) for r in db.execute(sql, args + [count * 4 if mode == "gap" else count]).fetchall()]
        if mode == "mistakes":
            random.shuffle(pool)

        # варианты-«отвлекатели»: сначала из той же главы и той же части речи
        def distractors(w, key, n=3):
            rows = db.execute(f"""SELECT w.en, w.ru, w.pos FROM words w WHERE w.id!=? AND w.{key}!=''
                                  AND w.chapter_id IS ? ORDER BY (w.pos=?) DESC, random() LIMIT 40""",
                              (w["id"], w["chapter_id"], w["pos"])).fetchall()
            rows += db.execute(f"SELECT w.en, w.ru, w.pos FROM words w WHERE w.id!=? AND w.{key}!='' "
                               f"ORDER BY random() LIMIT 40", (w["id"],)).fetchall()
            seen, out = {w[key].lower()}, []
            for r in rows:
                val = r[key] if key == "ru" else r["en"]
                if val.lower() not in seen:
                    seen.add(val.lower())
                    out.append(val)
                if len(out) == n:
                    break
            return out

        questions = []
        for w in pool:
            qtype = mode
            if mode in ("chapter", "mistakes"):
                choices = ["en_ru", "listen"]
                if w["ru"]:
                    choices += ["ru_en", "type_en"]
                if mask_in_sentence(w["sentence"], w["en"]):
                    choices.append("gap")
                if not w["ru"]:
                    choices.remove("en_ru")
                qtype = random.choice(choices)
            q = {"word": w, "type": qtype}
            if qtype == "en_ru":
                q.update(prompt=w["en"], answer=w["ru"], options=distractors(w, "ru") + [w["ru"]])
            elif qtype == "ru_en":
                q.update(prompt=w["ru"], answer=w["en"], options=distractors(w, "en") + [w["en"]])
            elif qtype == "type_en":
                q.update(prompt=w["ru"], answer=w["en"], accept=accepted_answers(w["en"]))
            elif qtype == "listen":
                q.update(prompt="", answer=w["en"], options=distractors(w, "en") + [w["en"]])
            elif qtype == "gap":
                masked = mask_in_sentence(w["sentence"], w["en"])
                if not masked:
                    continue
                answer = core_form(w["en"].split("/")[0].strip())
                opts = [core_form(o.split("/")[0].strip()) for o in distractors(w, "en")]
                q.update(prompt=masked[0], answer=answer, in_text=masked[1],
                         options=[o for o in opts if o.lower() != answer.lower()][:3] + [answer])
            if "options" in q:
                random.shuffle(q["options"])
            questions.append(q)
            if len(questions) >= count:
                break
        msg = ""
        if not questions:
            msg = {"mistakes": "Слов с ошибками пока нет — отлично!",
                   "gap": "Нет слов с предложениями из книги для этого режима."}.get(
                mode, "Нет подходящих слов (возможно, у слов нет перевода).")
        return jsonify(questions=questions, message=msg)

    @app.post("/api/quiz/answer")
    def api_quiz_answer():
        data = request.get_json(silent=True) or {}
        wid, correct = data.get("word_id"), bool(data.get("correct"))
        mode = str(data.get("mode", ""))[:20]
        if not isinstance(wid, int):
            abort(400, "Неверные данные")
        p = apply_answer(wid, correct, "quiz-" + mode)
        if p is None:
            abort(404)
        new = srs.after_quiz(p, correct)
        if new:
            save_schedule(wid, new)
        get_db().commit()
        return jsonify(ok=True)

    @app.post("/api/quiz/finish")
    def api_quiz_finish():
        d = request.get_json(silent=True) or {}
        mode = d.get("mode") if d.get("mode") in QUIZ_MODES else "en_ru"
        total, correct = int(d.get("total") or 0), int(d.get("correct") or 0)
        if total <= 0 or not 0 <= correct <= total:
            abort(400, "Неверные данные")
        chapter = d.get("chapter") if isinstance(d.get("chapter"), int) else None
        db = get_db()
        db.execute("INSERT INTO quiz_sessions(ts, mode, chapter_id, total, correct) VALUES (?,?,?,?,?)",
                   (now(), mode, chapter, total, correct))
        db.commit()
        return jsonify(ok=True)

    # ----- Прогресс -----
    @app.get("/progress")
    def progress():
        db = get_db()
        per_chapter = db.execute("""
            SELECT c.id, c.number, c.title, b.title AS book_title, COUNT(w.id) AS total,
                   SUM(p.status='learned') AS learned, SUM(p.status='learning') AS learning,
                   SUM(p.correct) AS correct, SUM(p.wrong) AS wrong
            FROM chapters c JOIN books b ON b.id=c.book_id
            JOIN words w ON w.chapter_id=c.id JOIN progress p ON p.word_id=w.id
            GROUP BY c.id ORDER BY b.id, c.number""").fetchall()
        quizzes = db.execute("""SELECT q.*, c.number AS ch_number, c.title AS ch_title FROM quiz_sessions q
                                LEFT JOIN chapters c ON c.id=q.chapter_id ORDER BY q.id DESC LIMIT 15""").fetchall()
        forgotten = db.execute(WORD_SELECT + " WHERE p.wrong>0 ORDER BY p.wrong DESC, (p.wrong-p.correct) DESC "
                               "LIMIT 25").fetchall()
        since = (date.today() - timedelta(days=29)).isoformat()
        hist = {r["d"]: r for r in db.execute("""SELECT substr(ts,1,10) AS d, COUNT(*) AS n, SUM(correct) AS ok
                                                FROM reviews WHERE ts>=? GROUP BY d""", (since,)).fetchall()}
        history = []
        for i in range(29, -1, -1):
            d = (date.today() - timedelta(days=i)).isoformat()
            r = hist.get(d)
            history.append({"date": date.fromisoformat(d), "n": r["n"] if r else 0, "ok": r["ok"] if r else 0})
        max_n = max([h["n"] for h in history] + [1])
        streak = 0
        for h in reversed(history):
            if h["n"]:
                streak += 1
            elif h["date"] != date.today():
                break
        return render_template("progress.html", s=get_stats(), per_chapter=per_chapter, quizzes=quizzes,
                               forgotten=[word_dict(r) for r in forgotten], history=history, max_n=max_n,
                               streak=streak)

    # ----- Грамматика (тренажёр по юнитам English Grammar in Use) -----
    @app.get("/grammar")
    def grammar():
        # Прогресс тренажёра грамматики хранится в браузере (localStorage) для адреса 127.0.0.1:5000
        with open(os.path.join(BASE_DIR, "grammar", "index.html"), encoding="utf-8") as f:
            page = f.read()
        # та же шапка, что и на остальных страницах сайта
        return page.replace("<!--BW_HEADER-->", render_template("_header.html"), 1)

    # ----- Настройки озвучки -----
    @app.get("/settings")
    def settings():
        return render_template("settings.html")

    # ----- Импорт книги и резервные копии -----
    @app.get("/import")
    def import_book():
        db = get_db()
        books = db.execute("""SELECT b.*, COUNT(w.id) AS cnt, SUM(w.ru='') AS no_ru,
                              (SELECT COUNT(*) FROM chapters c WHERE c.book_id=b.id) AS chapters
                              FROM books b LEFT JOIN words w ON w.book_id=b.id GROUP BY b.id ORDER BY b.id""").fetchall()
        return render_template("import_book.html", books=books, backups=dbm.list_backups(),
                               ocr=book_parser.ocr_available(), max_mb=MAX_UPLOAD_MB,
                               has_preloaded=any(b["source"] == "preloaded" for b in books),
                               preloaded_file=os.path.exists(DATA_JSON))

    @app.post("/import")
    def import_upload():
        f = request.files.get("book")
        if not f or not f.filename:
            flash("Выберите файл книги.", "error")
            return redirect(url_for("import_book"))
        original = f.filename
        try:
            ext = book_parser.check_file(original, f.stream.read(8))
        except ValueError as e:
            flash(str(e), "error")
            return redirect(url_for("import_book"))
        f.stream.seek(0)
        content = f.read()
        sha = hashlib.sha256(content).hexdigest()
        # имя файла на диске не зависит от присланного имени — только хеш и проверенное расширение
        path = os.path.join(UPLOAD_DIR, f"{sha[:24]}.{ext}")
        with open(path, "wb") as out:
            out.write(content)
        try:
            book_parser.validate_content(path, ext)
        except ValueError as e:
            os.remove(path)
            flash(str(e), "error")
            return redirect(url_for("import_book"))

        db = get_db()
        existing = db.execute("SELECT * FROM books WHERE file_hash=?", (sha,)).fetchone()
        if existing and not request.form.get("reimport"):
            flash(f"Эта книга уже импортирована («{existing['title']}»). Чтобы обновить слова, отметьте "
                  f"«Импортировать заново» — прогресс сохранится.", "error")
            return redirect(url_for("import_book"))

        dbm.make_backup("before-import")
        try:
            result = book_parser.extract_book(path, ext, use_ocr=bool(request.form.get("ocr")))
        except Exception as e:      # повреждённый или необычный файл
            flash(f"Не удалось извлечь текст: {e}", "error")
            return redirect(url_for("import_book"))

        safe_name = secure_filename(original) or f"book.{ext}"
        meta_title = result["title"].strip()
        if meta_title.lower() in ("untitled", "unknown", "document", "microsoft word"):
            meta_title = ""
        title = (request.form.get("title", "").strip() or meta_title
                 or os.path.splitext(original)[0])[:200]
        warnings = result["warnings"]
        chars = sum(len(t) for _, t in result["pages"])
        if chars < 200:
            warnings.append("Из файла почти не удалось извлечь текст. Если это скан — включите OCR.")
        if existing:
            book_id = existing["id"]
            db.execute("UPDATE books SET title=?, filename=?, imported_at=?, notes=? WHERE id=?",
                       (title, safe_name, now(), "\n".join(warnings), book_id))
        else:
            book_id = db.execute("INSERT INTO books(title, filename, file_hash, source, imported_at, notes) "
                                 "VALUES (?,?,?,?,?,?)",
                                 (title, safe_name, sha, "upload", now(), "\n".join(warnings))).lastrowid
        extracted = voc.extract_vocabulary(result["chapters"])
        added, updated = voc.import_extracted({"id": book_id}, extracted)
        flash(f"Книга «{title}»: глав — {len(result['chapters'])}, новых слов — {added}, "
              f"обновлено — {updated}. Переводы пустые: заполните их в словаре (фильтр «без перевода»).", "ok")
        for w in warnings:
            flash(w, "warn")
        return redirect(url_for("import_book"))

    @app.post("/import/preloaded")
    def import_preloaded():
        if not os.path.exists(DATA_JSON):
            abort(404)
        dbm.make_backup("before-import")
        _, added = voc.import_preloaded(DATA_JSON)
        flash(f"Готовый словарь книги обновлён. Новых слов: {added}. Ваши правки и прогресс сохранены.", "ok")
        return redirect(url_for("import_book"))

    @app.post("/book/<int:bid>/delete")
    def delete_book(bid):
        db = get_db()
        b = db.execute("SELECT * FROM books WHERE id=?", (bid,)).fetchone()
        if not b:
            abort(404)
        dbm.make_backup("before-delete-book")
        db.execute("DELETE FROM books WHERE id=?", (bid,))
        db.commit()
        if b["source"] == "upload" and b["file_hash"]:
            for name in os.listdir(UPLOAD_DIR):
                if name.startswith(b["file_hash"][:24]):
                    os.remove(os.path.join(UPLOAD_DIR, name))
        flash(f"Книга «{b['title']}» удалена. Перед удалением сохранена резервная копия.", "ok")
        return redirect(url_for("import_book"))

    @app.post("/backup")
    def backup_now():
        name = dbm.make_backup("manual")
        flash(f"Резервная копия создана: {name}", "ok")
        return redirect(url_for("import_book") + "#backups")

    @app.post("/backup/restore")
    def backup_restore():
        name = request.form.get("name", "")
        try:
            dbm.restore_backup(name)
            dbm.init_db()
        except (ValueError, FileNotFoundError):
            flash("Резервная копия не найдена.", "error")
            return redirect(url_for("import_book") + "#backups")
        flash(f"База восстановлена из копии {name}. Текущее состояние перед восстановлением тоже сохранено.", "ok")
        return redirect(url_for("import_book") + "#backups")

    @app.get("/backup/download/<name>")
    def backup_download(name):
        if name not in dbm.list_backups():
            abort(404)
        return send_from_directory(dbm.backups_dir(), name, as_attachment=True)


app = create_app()

if __name__ == "__main__":
    print("\n  Тренажёр слов запущен. Откройте в браузере:  http://127.0.0.1:5000\n"
          "  Остановить сервер: Ctrl+C\n")
    app.run(host="127.0.0.1", port=5000, debug=False)
