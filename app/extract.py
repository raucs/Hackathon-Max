"""Текст из файлов студента: конспекты Obsidian, презентации, документы."""
import io
import re
import zipfile
from pathlib import PurePath

import pdfplumber
from docx import Document
from pptx import Presentation

MAX_FILE = 20 * 1024 * 1024
MAX_UNPACKED = 200 * 1024 * 1024
MAX_XML = 30 * 1024 * 1024  # разметка целиком разворачивается в памяти, поэтому её предел ниже, чем у картинок
MAX_TEXT = 200_000
MAX_PAGES = 200
KINDS = {".md": "note", ".txt": "note", ".pptx": "slides", ".pdf": "doc", ".docx": "doc"}


def _check_zip(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = z.infolist()
        if sum(i.file_size for i in parts) > MAX_UNPACKED or sum(i.file_size for i in parts if i.filename.lower().endswith((".xml", ".rels"))) > MAX_XML:
            raise ValueError("Файл слишком большой после распаковки")


def _pptx(data: bytes) -> str:
    _check_zip(data)
    out = []
    for slide in Presentation(io.BytesIO(data)).slides:
        title = slide.shapes.title
        head = " ".join(title.text_frame.text.split()) if title is not None and title.has_text_frame else ""
        body = []
        for shape in slide.shapes:
            if title is not None and shape.shape_id == title.shape_id:
                continue
            if shape.has_text_frame:
                body += [" ".join(p.text.split()) for p in shape.text_frame.paragraphs]
            elif getattr(shape, "has_table", False) and shape.has_table:
                body += [" | ".join(" ".join(c.text.split()) for c in row.cells) for row in shape.table.rows]
        out.append("\n".join(([f"## {head}"] if head else []) + [b for b in body if b]))
    return "\n\n".join(x for x in out if x)


def _docx(data: bytes) -> str:
    _check_zip(data)
    out = []
    for p in Document(io.BytesIO(data)).paragraphs:
        text = p.text.strip()
        if text:
            out.append(("## " if p.style.name.lower().startswith(("heading", "заголовок")) else "") + text)
    return "\n\n".join(out)


def _pdf(data: bytes) -> str:
    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages[:MAX_PAGES]:
            pages.append(page.extract_text() or "")
            page.close()
    text = "\n\n".join(pages)
    text = re.sub(r"(?<=\w)-\n(?=[а-яёa-z])", "", text)  # перенос слова
    return re.sub(r"(?<![.!?:;\n])\n(?=[а-яёa-z(])", " ", text)  # продолжение предложения


def _plain(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1251"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("Не удалось прочитать кодировку")
    return re.sub(r"\A---\n.*?\n---\n", "", text.replace("\r\n", "\n"), flags=re.S)  # свойства Obsidian


def from_file(name: str, data: bytes) -> tuple[str, str, str]:
    """Возвращает название, вид и текст. ValueError с понятным текстом, если файл не подошёл."""
    path = PurePath(name.replace("\\", "/"))
    ext = path.suffix.lower()
    if ext not in KINDS:
        raise ValueError("Подходят файлы md, txt, pptx, pdf и docx")
    if len(data) > MAX_FILE:
        raise ValueError("Файл больше 20 МБ")
    reader = {".pptx": _pptx, ".pdf": _pdf, ".docx": _docx}.get(ext, _plain)
    try:
        text = reader(data)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("Файл повреждён или защищён") from e
    text = text.replace("\x00", "").strip()
    if len(text) < 40:
        raise ValueError("В файле почти нет текста. Сканы и фотографии пока не читаем")
    return path.stem[:120], KINDS[ext], text[:MAX_TEXT]
