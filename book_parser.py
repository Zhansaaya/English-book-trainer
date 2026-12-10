"""Извлечение текста из книг: PDF, EPUB, DOCX.

Результат функции extract_book():
    {
      "title": "...",
      "pages": [(номер_страницы, текст), ...],
      "chapters": [{"number": 1, "title": "...", "page_start": 1, "text": "..."}],
      "warnings": ["...", ...]          # что не удалось извлечь
    }

OCR (распознавание сканов) — дополнительная возможность. Работает, только если
установлены пакет pytesseract и программа Tesseract-OCR. Изображения страниц
берутся прямо из PDF через pypdf, поэтому Poppler не нужен.
Загруженные файлы никогда не выполняются как код — только читаются.
"""
import io
import re
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

ALLOWED_EXTENSIONS = {"pdf", "epub", "docx"}

# Признаки начала главы в тексте
CHAPTER_RE = re.compile(
    r"^\s*(?:chapter|unit|part|lesson|глава|часть|урок)\s+([0-9]+|[ivxlc]+|one|two|three|four|five|six|seven|eight|nine|ten)\b[\s.:\-–]*(.*)$",
    re.IGNORECASE,
)
# Заголовок вида «12 Tools and gardening» (номер + слово с большой буквы), короткая строка
NUMBERED_TITLE_RE = re.compile(r"^\s*(\d{1,3})\s+([A-Z][A-Za-z ,:&'\-]{2,60})\s*$")


# ---------- Проверка файла ----------

def check_file(filename, head: bytes):
    """Проверяет расширение и «магические» байты. Возвращает тип или вызывает ValueError."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Поддерживаются только файлы PDF, EPUB и DOCX.")
    if ext == "pdf" and not head.startswith(b"%PDF"):
        raise ValueError("Файл не похож на PDF.")
    if ext in ("epub", "docx") and not head.startswith(b"PK"):
        raise ValueError(f"Файл не похож на {ext.upper()} (ожидается ZIP-архив).")
    return ext


MAX_UNPACKED = 600 * 1024 * 1024     # защита от «zip-бомб» в EPUB/DOCX


def validate_content(path, ext):
    """Проверяет, что содержимое действительно является книгой нужного формата."""
    if ext == "pdf":
        from pypdf import PdfReader
        try:
            reader = PdfReader(path)
            if reader.is_encrypted and not reader.decrypt(""):
                raise ValueError("PDF защищён паролем — откройте его и сохраните без пароля.")
            if len(reader.pages) == 0:
                raise ValueError("В PDF нет страниц.")
        except ValueError:
            raise
        except Exception:
            raise ValueError("Не удалось прочитать PDF: файл повреждён или это не PDF.")
        return
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValueError("Архив слишком большой после распаковки.")
            if any(n.startswith("/") or ".." in n.split("/") for n in names):
                raise ValueError("Файл содержит недопустимые пути.")
    except zipfile.BadZipFile:
        raise ValueError(f"Файл {ext.upper()} повреждён.")
    if ext == "docx" and "word/document.xml" not in names:
        raise ValueError("Это не документ Word (DOCX).")
    if ext == "epub" and "META-INF/container.xml" not in names:
        raise ValueError("Это не книга EPUB.")


def ocr_available():
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


# ---------- Очистка текста ----------

def clean_text(text):
    text = text.replace("­", "")                       # мягкие переносы
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)            # перенос слова по слогам
    text = text.replace("\r", "")
    lines = []
    raw = [l for l in text.split("\n") if l.strip()]
    for k, line in enumerate(raw):
        s = line.strip()
        if re.fullmatch(r"\d{1,4}", s) and (k == 0 or k >= len(raw) - 2):   # номер страницы вверху/внизу
            continue
        if re.fullmatch(r"[\W_]+", s or "x"):               # строка из точек/линий
            continue
        lines.append(re.sub(r"[ \t]{2,}", " ", s))
    return "\n".join(lines).strip()


# ---------- PDF ----------

def _ocr_page_images(page):
    """Распознаёт картинки страницы PDF через Tesseract."""
    import pytesseract
    from PIL import Image
    parts = []
    for img in page.images:
        try:
            pil = Image.open(io.BytesIO(img.data))
            if pil.width < 300 or pil.height < 300:          # иконки и мелкие рисунки пропускаем
                continue
            parts.append(pytesseract.image_to_string(pil.convert("L"), lang="eng"))
        except Exception:
            continue
    return "\n".join(parts)


def extract_pdf(path, use_ocr=False, progress_cb=None):
    from pypdf import PdfReader
    reader = PdfReader(path)
    title = (reader.metadata.title if reader.metadata and reader.metadata.title else "") or ""
    pages, empty, ocr_done = [], [], 0
    can_ocr = use_ocr and ocr_available()
    total = len(reader.pages)
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if len(text.strip()) < 40:
            if can_ocr:
                text = (text + "\n" + _ocr_page_images(page)).strip()
                ocr_done += 1
            if len(text.strip()) < 40:
                empty.append(i)
        pages.append((i, clean_text(text)))
        if progress_cb:
            progress_cb(i, total)
    warnings = []
    if empty:
        warnings.append(
            f"С {len(empty)} из {total} страниц почти не удалось извлечь текст "
            f"(вероятно, это изображения или сканы): страницы {_ranges(empty)}."
        )
        if use_ocr and not can_ocr:
            warnings.append("OCR не выполнен: Tesseract-OCR не установлен (см. README).")
        elif not use_ocr:
            warnings.append("Можно повторить импорт с включённым OCR.")
    if ocr_done:
        warnings.append(f"OCR применён к {ocr_done} страницам — проверьте распознанные слова.")
    return title, pages, warnings


def _ranges(nums):
    out, start, prev = [], None, None
    for n in nums:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(f"{start}–{prev}" if start != prev else str(start))
            start = prev = n
    if start is not None:
        out.append(f"{start}–{prev}" if start != prev else str(start))
    return ", ".join(out[:15]) + (" …" if len(out) > 15 else "")


# ---------- EPUB (без внешних библиотек) ----------

class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section"}

    def __init__(self):
        super().__init__()
        self.parts, self.heading, self._in_h, self._skip = [], "", False, 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        if tag in ("h1", "h2", "h3"):
            self._in_h = True
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
        if tag in ("h1", "h2", "h3"):
            self._in_h = False
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        self.parts.append(data)
        if self._in_h and not self.heading.strip():
            self.heading = data.strip()


def extract_epub(path):
    warnings = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        container = ET.fromstring(z.read("META-INF/container.xml"))
        opf_path = container.find(".//{*}rootfile").attrib["full-path"]
        base = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""
        opf = ET.fromstring(z.read(opf_path))
        title_el = opf.find(".//{http://purl.org/dc/elements/1.1/}title")
        title = title_el.text if title_el is not None else ""
        manifest = {it.attrib["id"]: it.attrib["href"] for it in opf.findall(".//{*}manifest/{*}item")}
        spine = [it.attrib["idref"] for it in opf.findall(".//{*}spine/{*}itemref")]
        chapters = []
        for idref in spine:
            href = manifest.get(idref)
            if not href:
                continue
            full = base + href.split("#")[0]
            if full not in names:
                warnings.append(f"В EPUB не найден файл {href}.")
                continue
            parser = _HTMLText()
            parser.feed(z.read(full).decode("utf-8", errors="ignore"))
            text = clean_text("".join(parser.parts))
            if len(text) < 80:      # обложки, оглавления и пустые страницы
                continue
            chapters.append({"title": parser.heading or f"Часть {len(chapters) + 1}", "text": text})
    for n, ch in enumerate(chapters, start=1):
        ch["number"], ch["page_start"] = n, None
    pages = [(None, ch["text"]) for ch in chapters]
    return title, pages, chapters, warnings


# ---------- DOCX ----------

def extract_docx(path):
    import docx
    document = docx.Document(path)
    title = document.core_properties.title or ""
    chapters, current = [], {"title": "Начало", "lines": []}
    tables = len(document.tables)
    for p in document.paragraphs:
        style = (p.style.name or "").lower() if p.style is not None else ""
        text = p.text.strip()
        if not text:
            continue
        if style.startswith("heading") or style.startswith("заголовок") or CHAPTER_RE.match(text):
            if current["lines"]:
                chapters.append(current)
            current = {"title": text[:120], "lines": []}
        else:
            current["lines"].append(text)
    if current["lines"]:
        chapters.append(current)
    # Текст из таблиц добавляем в конец последней главы
    table_text = []
    for t in document.tables:
        for row in t.rows:
            table_text.append(" | ".join(c.text.strip() for c in row.cells if c.text.strip()))
    if table_text and chapters:
        chapters[-1]["lines"].extend(table_text)
    out = []
    for n, ch in enumerate(chapters, start=1):
        out.append({"number": n, "title": ch["title"], "page_start": None, "text": clean_text("\n".join(ch["lines"]))})
    warnings = []
    if tables:
        warnings.append(f"Найдено таблиц: {tables}. Их текст добавлен в конец, проверьте результат.")
    return title, [(None, ch["text"]) for ch in out], out, warnings


# ---------- Деление PDF на главы ----------

ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10}


def _to_int(token):
    t = token.lower()
    if t.isdigit():
        return int(t)
    if t in WORD_NUM:
        return WORD_NUM[t]
    total, prev = 0, 0
    for ch in reversed(t):
        v = ROMAN.get(ch, 0)
        total, prev = (total - v, prev) if v < prev else (total + v, v)
    return total


def split_chapters(pages, pages_per_part=10):
    """Ищет заголовки глав (Chapter 1, Unit 2, Глава 3 …). Номера должны идти по возрастанию,
    иначе это не заголовок, а, например, ссылка или раздел ответов. Если глав не нашлось —
    книга делится на части по N страниц."""
    def find(regex, sequential):
        starts, last = [], 0
        for pno, text in pages:
            lines = [l.strip() for l in text.split("\n") if l.strip()][:7]   # заголовок — в начале страницы
            for j, line in enumerate(lines[:6]):
                # «Unit» и номер иногда стоят на разных строках
                joined = line + " " + lines[j + 1] if j + 1 < len(lines) else line
                m = regex.match(line) if regex.match(line) and regex.match(line).group(1) else None
                cand = line
                if not m and regex.match(joined):
                    m, cand = regex.match(joined), joined
                if not m:
                    continue
                n = _to_int(m.group(1))
                if n > last and (not sequential or n == last + 1):
                    title = cand
                    if not m.group(2).strip() and j > 0:      # название главы стоит строкой выше
                        title = f"{cand} · {lines[j - 1]}"
                    starts.append((pno, title[:120]))
                    last = n
                break
        return starts

    starts = find(CHAPTER_RE, False)
    if len(starts) < 2:
        starts = find(NUMBERED_TITLE_RE, True)
    chapters = []
    if len(starts) >= 2:
        for i, (pno, title) in enumerate(starts):
            end = starts[i + 1][0] if i + 1 < len(starts) else 10**9
            text = "\n".join(t for p, t in pages if pno <= p < end)
            chapters.append({"number": i + 1, "title": title, "page_start": pno, "text": text})
        before = "\n".join(t for p, t in pages if p < starts[0][0])
        if len(before) > 200:
            chapters.insert(0, {"number": 0, "title": "Вступление", "page_start": 1, "text": before})
        return chapters, []
    for i in range(0, len(pages), pages_per_part):
        chunk = pages[i:i + pages_per_part]
        text = "\n".join(t for _, t in chunk)
        chapters.append({"number": i // pages_per_part + 1,
                         "title": f"Страницы {chunk[0][0]}–{chunk[-1][0]}",
                         "page_start": chunk[0][0], "text": text})
    return chapters, ["Главы не найдены автоматически — книга разделена на части по "
                      f"{pages_per_part} страниц."]


def extract_book(path, ext, use_ocr=False, progress_cb=None):
    if ext == "pdf":
        title, pages, warnings = extract_pdf(path, use_ocr, progress_cb)
        chapters, w2 = split_chapters(pages)
        warnings += w2
    elif ext == "epub":
        title, pages, chapters, warnings = extract_epub(path)
    elif ext == "docx":
        title, pages, chapters, warnings = extract_docx(path)
    else:
        raise ValueError("Неподдерживаемый формат")
    return {"title": title, "pages": pages, "chapters": chapters, "warnings": warnings}
