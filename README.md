<div align="center">

# 📖 Book Words

**A local web app for learning English vocabulary and grammar from your own books**

**Локальный веб-тренажёр английских слов и грамматики по вашим книгам**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-local-003B57?logo=sqlite&logoColor=white)
![Offline](https://img.shields.io/badge/works-offline-8a5a2e)
![No paid APIs](https://img.shields.io/badge/paid%20APIs-none-4a7a52)

[English](#-english) · [Русский](#-русский)

</div>

---

## 🇬🇧 English

### About

Book Words turns a book into a personal study course. It extracts words and phrases together with the sentence they appear in, organises them by chapter, and helps you learn them with flashcards, quizzes and spaced repetition. A built-in grammar trainer covers 145 units in the style of *English Grammar in Use*.

Everything runs on your computer: no account, no cloud, no paid services. The text of your books is never sent anywhere.

### Features

| | |
|---|---|
| 📚 **Dictionary** | Search in English or Russian; filter by chapter, level, status and part of speech; sort A–Z, by status or by mistakes; favourites; inline translation editing; bulk actions; CSV export for Excel |
| 🃏 **Flashcards** | *Don't know / Hard / Good / Easy* buttons (keys 1–4, Space to flip); English-first or Russian-first |
| 🔁 **Spaced repetition** | SM-2 algorithm with a 7-day forecast; a word counts as learned at a 21-day interval; progress survives restarts |
| ✅ **Quizzes (7 modes)** | EN → RU · RU → EN · type the word · fill the gap in a sentence from the book · listen and choose · one chapter only · mistakes only — with a results screen at the end |
| 📝 **Grammar** | 145 units: collapsible explanations, exercises, answer checking, a progress map |
| 📈 **Progress** | Learned words and percentage, day streak, 30-day history, recent quizzes, most-forgotten words, per-chapter stats |
| 📥 **Book import** | PDF, EPUB and DOCX up to 100 MB; optional OCR for scanned pages; re-import without losing progress |
| 💾 **Backups** | Automatic daily copy of the database, plus manual backup, download and restore |
| 🔊 **Pronunciation** | Browser speech synthesis with English voice and speed selection |
| 🌗 **Themes** | Light and dark, shared across the whole site; responsive layout for phones |

A ready-made vocabulary list (78 units, 3,469 words and phrases with translations, sections and page numbers) is included in `data/book_vocab.json` and loads automatically on first run.

### Quick start

You need **Python 3.11+**.

**Windows (one click).** Double-click `run_windows.bat`. On first run it creates a virtual environment, installs dependencies and opens the browser.

**Any OS (terminal):**

```bash
git clone <repository-url>
cd english_book_trainer

python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:5000**.

**PyCharm.** Open the folder → set a *Virtualenv* interpreter in `.venv` → install `requirements.txt` → right-click `app.py` → **Run 'app'**.

### Importing your own book

1. Go to **Import** and choose a PDF, EPUB or DOCX file.
2. Chapters are detected from headings such as *Chapter 1 / Unit 2 / Part 3*. If there are none, the book is split into 10-page parts.
3. Only words that really occur in the text are extracted, each with its context sentence. Function words and proper names are skipped; common phrasal verbs (*give up*, *pick up*…) are added separately. Different forms of a word are merged.
4. Translations are **not invented**. Use the *"no translation"* filter and type translations right in the list (Enter saves).
5. Re-importing the same book updates words but keeps your progress, manual edits and deleted words.

**OCR (optional, for scanned PDFs):** install [Tesseract-OCR](https://github.com/UB-Mannheim/tesseract/wiki), add it to `PATH`, then run `pip install -r requirements-ocr.txt`.

### Where data is stored

| What | Where |
|---|---|
| Words and progress | `instance/vocabulary.db` |
| Backups | `instance/backups/` (the last 30 are kept) |
| Uploaded books | `uploads/` (not served by the website) |
| Ready-made vocabulary | `data/book_vocab.json` |

`instance/` and `uploads/` are excluded from git. To move your progress to another computer, copy the `instance` folder.

### Project structure

```
app.py               routes and JSON API
database.py          SQLite schema, connection, backups
book_parser.py       text extraction from PDF / EPUB / DOCX, OCR, file checks, chapter detection
vocabulary.py        word extraction, normalisation, de-duplication, database import
srs.py               spaced repetition (SM-2)
grammar/index.html   grammar trainer
data/                ready-made vocabulary
templates/           Jinja2 pages
static/css, static/js
requirements.txt, requirements-ocr.txt, run_windows.bat
```

### Security and privacy

- Listens on `127.0.0.1` only, so it is reachable from this computer alone.
- All SQL queries are parameterised; every form and API call is protected by a CSRF token.
- Uploads are checked by extension, content signature, structure and size, and are saved under a hash-based name. Files are only read, never executed.
- By default only offline speech voices are used; online voices (which send text to a service) must be enabled explicitly.

### Limitations

- **Phonetic transcription** is not included and is shown as *"no data"*. It can be added manually.
- **Translations** in the ready-made list are marked *"needs review"*. They can be checked and edited in the dictionary.
- **Difficulty level** is an estimate, not an official CEFR level.
- **Pronunciation** uses a synthetic browser voice, not a native-speaker recording.

### Disclaimer

This is an independent study tool. It is not affiliated with or endorsed by the publishers of *English Grammar in Use* or *English for Everyone*; all trademarks belong to their owners. The grammar exercises are original sentences written in the style of the book, not copies of it.

---

## 🇷🇺 Русский

### О проекте

Book Words превращает книгу в личный учебный курс. Он извлекает слова и выражения вместе с предложением, в котором они встретились, раскладывает их по главам и помогает выучить с помощью карточек, тестов и интервального повторения. Встроенный тренажёр грамматики охватывает 145 юнитов в стиле *English Grammar in Use*.

Всё работает на вашем компьютере: без регистрации, облака и платных сервисов. Текст книг никуда не отправляется.

### Возможности

| | |
|---|---|
| 📚 **Словарь** | Поиск по-английски и по-русски; фильтры по главе, уровню, статусу и части речи; сортировка по алфавиту, статусу и ошибкам; избранное; правка перевода прямо в списке; массовые действия; экспорт в CSV для Excel |
| 🃏 **Карточки** | Кнопки «Не знаю / Трудно / Хорошо знаю / Легко» (клавиши 1–4, пробел — перевернуть); сначала английская или русская сторона |
| 🔁 **Интервальное повторение** | Алгоритм SM-2 с прогнозом на 7 дней; слово выучено при интервале 21 день; прогресс сохраняется после перезапуска |
| ✅ **Тесты (7 режимов)** | EN → RU · RU → EN · написать слово · вставить слово в предложение из книги · прослушать и выбрать · только одна глава · только ошибки — с итогами в конце |
| 📝 **Грамматика** | 145 юнитов: сворачиваемые объяснения, упражнения, проверка ответов, карта прогресса |
| 📈 **Прогресс** | Выученные слова и процент, серия дней, история за 30 дней, последние тесты, часто забываемые слова, статистика по главам |
| 📥 **Импорт книг** | PDF, EPUB и DOCX до 100 МБ; OCR для сканов по желанию; повторный импорт без потери прогресса |
| 💾 **Резервные копии** | Автоматическая копия базы раз в день, а также ручное создание, скачивание и восстановление |
| 🔊 **Озвучка** | Синтез речи в браузере с выбором английского голоса и скорости |
| 🌗 **Темы** | Светлая и тёмная, общие для всего сайта; удобно на телефоне |

Готовый словарь (78 юнитов, 3469 слов и выражений с переводами, разделами и страницами) лежит в `data/book_vocab.json` и загружается автоматически при первом запуске.

### Быстрый старт

Нужен **Python 3.11+**.

**Windows (в один клик).** Дважды щёлкните `run_windows.bat`. При первом запуске он создаст виртуальное окружение, установит зависимости и откроет браузер.

**Любая ОС (терминал):**

```bash
git clone <ссылка-на-репозиторий>
cd english_book_trainer

python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Затем откройте **http://127.0.0.1:5000**.

**PyCharm.** Откройте папку → выберите интерпретатор *Virtualenv* в `.venv` → установите `requirements.txt` → правой кнопкой по `app.py` → **Run 'app'**.

### Импорт своей книги

1. Откройте **Импорт** и выберите файл PDF, EPUB или DOCX.
2. Главы определяются по заголовкам вида *Chapter 1 / Unit 2 / Part 3 / Глава 4*. Если их нет, книга делится на части по 10 страниц.
3. Извлекаются только слова, которые действительно есть в тексте, каждое со своим предложением-контекстом. Служебные слова и имена собственные пропускаются, распространённые фразовые глаголы (*give up*, *pick up*…) добавляются отдельно. Разные формы одного слова объединяются.
4. Переводы **не придумываются**. Включите фильтр «без перевода» и вписывайте перевод прямо в списке (Enter сохраняет).
5. Повторный импорт той же книги обновляет слова, но сохраняет прогресс, ручные правки и удалённые слова.

**OCR (по желанию, для сканов):** установите [Tesseract-OCR](https://github.com/UB-Mannheim/tesseract/wiki), добавьте его в `PATH` и выполните `pip install -r requirements-ocr.txt`.

### Где хранятся данные

| Что | Где |
|---|---|
| Слова и прогресс | `instance/vocabulary.db` |
| Резервные копии | `instance/backups/` (хранятся последние 30) |
| Загруженные книги | `uploads/` (недоступна через сайт) |
| Готовый словарь | `data/book_vocab.json` |

Папки `instance/` и `uploads/` не попадают в git. Чтобы перенести прогресс на другой компьютер, скопируйте папку `instance`.

### Структура проекта

```
app.py               маршруты сайта и JSON API
database.py          схема SQLite, подключение, резервные копии
book_parser.py       извлечение текста из PDF / EPUB / DOCX, OCR, проверка файлов, поиск глав
vocabulary.py        извлечение слов, нормализация, удаление дублей, запись в базу
srs.py               интервальное повторение (SM-2)
grammar/index.html   тренажёр грамматики
data/                готовый словарь
templates/           страницы Jinja2
static/css, static/js
requirements.txt, requirements-ocr.txt, run_windows.bat
```

### Безопасность и приватность

- Сайт слушает только `127.0.0.1`, поэтому доступен только с этого компьютера.
- Все SQL-запросы параметризованы; формы и запросы к API защищены CSRF-токеном.
- Загружаемые файлы проверяются по расширению, сигнатуре, структуре и размеру и сохраняются под именем-хешем. Файлы только читаются и никогда не выполняются.
- По умолчанию используются только офлайн-голоса; онлайн-голоса (они отправляют текст в сервис) включаются вручную.

### Ограничения

- **Транскрипции** нет: показывается «нет данных», её можно вписать вручную.
- **Переводы** готового словаря помечены «требует проверки»; их можно сверить и исправить в словаре.
- **Уровень сложности** — это оценка, а не официальный уровень CEFR.
- **Озвучка** — синтетический голос браузера, а не запись носителя языка.

### Отказ от ответственности

Это независимый учебный инструмент. Он не связан с издателями *English Grammar in Use* и *English for Everyone* и не одобрен ими; все товарные знаки принадлежат их владельцам. Упражнения по грамматике — собственные предложения в стиле книги, а не копии из неё.
