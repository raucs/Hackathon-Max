"""Текст из старых файлов Word и PowerPoint (.doc и .ppt, до 2007 года) и из LibreOffice (.odt и .odp)."""
import html
import io
import re
import struct
import zipfile

import olefile


def _streams(data: bytes, *names: str) -> list[bytes]:
    with olefile.OleFileIO(io.BytesIO(data)) as f:
        return [f.openstream(n).read() if f.exists(n) else b"" for n in names]


def doc(data: bytes) -> str:
    """Текст лежит кусками, таблица кусков в отдельном потоке. Формат описан в [MS-DOC], разделы 2.4.1 и 2.8.35."""
    word, one, zero = _streams(data, "WordDocument", "1Table", "0Table")
    flags = struct.unpack_from("<H", word, 0x0A)[0]
    if flags & 0x0100:
        raise ValueError("Файл защищён паролем")
    table = one if flags & 0x0200 else zero
    size = struct.unpack_from("<i", word, 0x4C)[0]
    at, length = struct.unpack_from("<II", word, 0x01A2)
    end = at + length
    while at < end and table[at] == 1:  # свойства оформления перед таблицей кусков
        at += 3 + struct.unpack_from("<H", table, at + 1)[0]
    if at >= end or table[at] != 2:
        raise ValueError("Файл повреждён")
    n, at = (struct.unpack_from("<I", table, at + 1)[0] - 4) // 12, at + 5
    marks = struct.unpack_from(f"<{n + 1}I", table, at)
    out = []
    for i in range(n):
        fc = struct.unpack_from("<I", table, at + 4 * (n + 1) + 8 * i + 2)[0]
        begin, count = fc & 0x3FFFFFFF, marks[i + 1] - marks[i]
        out.append(word[begin // 2:begin // 2 + count].decode("cp1252", "replace") if fc & 0x40000000
                   else word[begin:begin + 2 * count].decode("utf-16-le", "replace"))
    text = "".join(out)[:size]  # дальше идут сноски и колонтитулы
    text = re.sub(r"\x13[^\x13\x14\x15]*\x14?", "", text).replace("\x15", "")  # код поля прячем, его результат оставляем
    text = text.replace("\x07\x07", "\r").replace("\x07", " | ")
    lines = (re.sub(r"[\x00-\x08\x0b-\x1f]+", " ", x).strip(" |") for x in re.split(r"[\r\x0b\x0c\n]", text))
    return "\n\n".join(x for x in lines if x)


SLIDE, SLIDE_LIST, NEXT_SLIDE, HEADER, WIDE, NARROW = 1006, 4080, 1011, 3999, 4000, 4008


def ppt(data: bytes) -> str:
    """Записи вложены друг в друга, текст лежит в двух видах атомов. Формат описан в [MS-PPT], раздел 2.3."""
    body = _streams(data, "PowerPoint Document")[0]
    out, seen, title = [], set(), False

    def walk(at: int, end: int, inside: bool, depth: int = 0) -> None:
        nonlocal title
        while at + 8 <= end:
            head, kind, size = struct.unpack_from("<HHI", body, at)
            at, stop = at + 8, min(at + 8 + size, end)
            if kind in (WIDE, NARROW) and inside:
                raw = body[at:stop]
                text = raw.decode("utf-16-le", "replace") if kind == WIDE else raw.decode("latin-1")
                lines = [x for part in re.split(r"[\r\x0b\n]", text) if (x := " ".join(re.sub(r"[\x00-\x1f]", " ", part).split())) and x != "*"]
                key = "\n".join(lines)
                if lines and key not in seen:  # после правок в файле остаются прежние копии слайдов
                    seen.add(key)
                    out.append("## " + " ".join(lines) if title else key)
                title = False
            elif kind == HEADER:
                title = struct.unpack_from("<I", body, at)[0] in (0, 6)
            elif head & 0xF == 0xF and depth < 40:
                # берём сами слайды и список их текстов; у образцов и заметок номер вида другой
                walk(at, stop, inside or kind == SLIDE or kind == SLIDE_LIST and head >> 4 == 0, depth + 1)
            at = stop
    walk(0, len(body), False)
    return "\n".join(out)


def odf(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        page = z.read("content.xml").decode("utf-8", "replace")
    page = re.sub(r"(?s)<presentation:notes\b.*?</presentation:notes>", "", page)
    parts = re.findall(r"(?s)<text:(p|h)\b[^>]*?(?<!/)>(.*?)</text:\1>", page)
    lines = (("## " if tag == "h" else "", " ".join(html.unescape(re.sub(r"<[^>]+>", " " if "tab" in x else "", x)).split())) for tag, x in parts)
    return "\n\n".join(head + x for head, x in lines if x)
