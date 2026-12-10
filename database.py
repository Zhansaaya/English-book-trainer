"""Работа с базой данных SQLite: схема, подключение, резервные копии.

Все запросы — только с параметрами (?), чтобы исключить SQL-инъекции.
Прогресс изучения хранится в отдельной таблице `progress`, поэтому при
повторном импорте книги (обновлении слов) он не теряется.
"""
import os
import shutil
import sqlite3
from datetime import datetime

from flask import current_app, g

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS books (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    filename     TEXT,
    file_hash    TEXT UNIQUE,          -- sha256 файла: одна и та же книга не импортируется дважды
    source       TEXT NOT NULL,        -- 'preloaded' (готовый словарь) или 'upload'
    imported_at  TEXT NOT NULL,
    notes        TEXT DEFAULT ''       -- предупреждения парсера (что не удалось извлечь)
);

CREATE TABLE IF NOT EXISTS chapters (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id     INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    number      INTEGER NOT NULL,
    title       TEXT NOT NULL,
    page_start  INTEGER,
    UNIQUE (book_id, number)
);

CREATE TABLE IF NOT EXISTS words (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id      INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    chapter_id   INTEGER REFERENCES chapters(id) ON DELETE SET NULL,
    section      TEXT DEFAULT '',      -- раздел внутри главы, например «16.1 Accessories»
    en           TEXT NOT NULL,        -- как в книге, например «purse (US)»
    en_norm      TEXT NOT NULL,        -- нормализованная форма для поиска дублей
    lemma        TEXT DEFAULT '',      -- начальная форма (если удалось определить)
    pos          TEXT DEFAULT '',      -- часть речи
    region       TEXT DEFAULT '',      -- US / UK / ''
    ipa          TEXT DEFAULT '',      -- транскрипция (пусто = нет данных)
    ru           TEXT DEFAULT '',      -- перевод
    meaning      TEXT DEFAULT '',      -- значение в контексте книги (англ. определение из книги)
    sentence     TEXT DEFAULT '',      -- предложение из книги
    sentence_ru  TEXT DEFAULT '',      -- перевод предложения
    page         INTEGER,
    level        INTEGER DEFAULT 2,    -- 1 лёгкое, 2 среднее, 3 сложное
    needs_review INTEGER DEFAULT 1,    -- 1 = перевод нужно проверить
    user_edited  INTEGER DEFAULT 0,    -- 1 = пользователь правил запись вручную (импорт её не перезапишет)
    favorite     INTEGER DEFAULT 0,
    created_at   TEXT NOT NULL,
    UNIQUE (book_id, chapter_id, section, en_norm)
);
CREATE INDEX IF NOT EXISTS idx_words_chapter ON words(chapter_id);
CREATE INDEX IF NOT EXISTS idx_words_en ON words(en_norm);

CREATE TABLE IF NOT EXISTS progress (
    word_id      INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE,
    status       TEXT NOT NULL DEFAULT 'new',   -- new / learning / learned
    correct      INTEGER NOT NULL DEFAULT 0,
    wrong        INTEGER NOT NULL DEFAULT 0,
    ease         REAL NOT NULL DEFAULT 2.5,     -- коэффициент лёгкости (алгоритм SM-2)
    interval     INTEGER NOT NULL DEFAULT 0,    -- текущий интервал в днях
    reps         INTEGER NOT NULL DEFAULT 0,    -- успешных повторений подряд
    due_date     TEXT,                          -- дата следующего повторения (YYYY-MM-DD)
    last_review  TEXT
);
CREATE INDEX IF NOT EXISTS idx_progress_due ON progress(due_date);

CREATE TABLE IF NOT EXISTS reviews (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id  INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    ts       TEXT NOT NULL,
    mode     TEXT NOT NULL,            -- flashcard / quiz-<режим>
    correct  INTEGER NOT NULL          -- 1 верно, 0 ошибка
);
CREATE INDEX IF NOT EXISTS idx_reviews_ts ON reviews(ts);

-- слова, которые пользователь удалил: повторный импорт не вернёт их обратно
CREATE TABLE IF NOT EXISTS deleted_words (
    book_id     INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    chapter_id  INTEGER,
    section     TEXT DEFAULT '',
    en_norm     TEXT NOT NULL,
    UNIQUE (book_id, chapter_id, section, en_norm)
);

CREATE TABLE IF NOT EXISTS quiz_sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    mode        TEXT NOT NULL,
    chapter_id  INTEGER,
    total       INTEGER NOT NULL,
    correct     INTEGER NOT NULL
);
"""


def db_path():
    return os.path.join(current_app.instance_path, "vocabulary.db")


def get_db():
    """Одно подключение на запрос."""
    if "db" not in g:
        g.db = sqlite3.connect(db_path())
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        # Функции для поиска без учёта регистра (в том числе по-русски) и сортировки
        g.db.create_function("pylower", 1, lambda s: s.lower() if isinstance(s, str) else s)
        g.db.create_function("sortkey", 1, sort_key)
    return g.db


def sort_key(en):
    """Ключ сортировки по алфавиту: «to record» → «record», «a revolution» → «revolution»."""
    if not isinstance(en, str):
        return en
    s = en.lower().strip()
    for prefix in ("to ", "a ", "an ", "the "):
        if s.startswith(prefix):
            s = s[len(prefix):]
            break
    return s


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    db.commit()


def now():
    return datetime.now().isoformat(timespec="seconds")


def today():
    return datetime.now().date().isoformat()


# ---------- Резервные копии ----------

def backups_dir():
    path = os.path.join(current_app.instance_path, "backups")
    os.makedirs(path, exist_ok=True)
    return path


def make_backup(reason="manual", keep=30):
    """Копирует базу в instance/backups. Хранит последние `keep` копий."""
    src = db_path()
    if not os.path.exists(src):
        return None
    name = f"vocabulary-{datetime.now():%Y%m%d-%H%M%S}-{reason}.db"
    dst = os.path.join(backups_dir(), name)
    # Безопасное копирование открытой базы через API резервного копирования SQLite
    with sqlite3.connect(src) as source, sqlite3.connect(dst) as target:
        source.backup(target)
    files = sorted(f for f in os.listdir(backups_dir()) if f.endswith(".db"))
    for old in files[:-keep]:
        os.remove(os.path.join(backups_dir(), old))
    return name


def daily_backup():
    """Автоматическая копия раз в день при запуске сайта."""
    stamp = f"vocabulary-{datetime.now():%Y%m%d}"
    if not any(f.startswith(stamp) for f in os.listdir(backups_dir())):
        make_backup("auto")


def list_backups():
    return sorted((f for f in os.listdir(backups_dir()) if f.endswith(".db")), reverse=True)


def restore_backup(name):
    """Восстанавливает базу из копии (перед этим сохраняет текущую)."""
    if os.path.basename(name) != name or not name.endswith(".db"):
        raise ValueError("Некорректное имя файла")
    src = os.path.join(backups_dir(), name)
    if not os.path.exists(src):
        raise FileNotFoundError(name)
    make_backup("before-restore")
    close_db()
    shutil.copyfile(src, db_path())
