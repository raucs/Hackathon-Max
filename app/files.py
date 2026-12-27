"""Файлы к объявлениям и выгрузка конспектов. Файлы лежат рядом с базой, на том же томе, под случайными именами без расширения.

Скачивание идёт по подписанной ссылке: MAX на телефоне качает файл сам и заголовок входа не передаёт.
Ссылка привязана к человеку, живёт не дольше двух часов, а доступ к объявлению или конспекту проверяется ещё раз.
"""
import hashlib
import hmac
import io
import re
import secrets
import shutil
import time
import zipfile
from pathlib import Path, PurePath

from . import config

DIR = Path(config.DB_PATH).with_name("files")
MB = 1024 * 1024
MAX_COUNT, MAX_TOTAL = 5, 50 * MB
MAX_SIZE = {"real": 20 * MB, "demo": 2 * MB}
ROOM_QUOTA = 10 * MB  # одна демо-комната не должна занять место остальных
QUOTA = {"real": 1024 * MB, "demo": 200 * MB}  # настоящему преподавателю на всё, демо-комнатам вместе
MIN_FREE = 1024 * MB
# HTML, SVG и программы не принимаем
KINDS = set("""pdf doc docx odt rtf xls xlsx ods csv ppt pptx odp txt md png jpg jpeg webp heic zip rar 7z
c h cpp hpp cs java py ipynb pas sql m r tex drawio""".split())


def init() -> None:
    DIR.mkdir(parents=True, exist_ok=True)


def read(uploads, demo: bool, used: int, in_room: int = 0) -> list[tuple[str, bytes]]:
    """Проверяет приложенные файлы и возвращает имя и содержимое. Ошибка: ValueError с текстом для человека."""
    kind = "demo" if demo else "real"
    uploads = [f for f in uploads if f.filename]
    if len(uploads) > MAX_COUNT:
        raise ValueError(f"К объявлению можно приложить до {MAX_COUNT} файлов")
    out, total = [], 0
    for f in uploads:
        name = "".join(c for c in PurePath(f.filename.replace("\\", "/")).name if c.isprintable()).strip()
        stem, dot, ext = name.rpartition(".")
        if not dot or not stem or ext.lower() not in KINDS:
            raise ValueError(f"Файлы такого типа не принимаются: {name[:80]}. Упакуйте его в zip")
        data = f.file.read(MAX_SIZE[kind] + 1)
        if len(data) > MAX_SIZE[kind]:
            raise ValueError(f"Файл {name[:80]} больше {MAX_SIZE[kind] // MB} МБ" + (", в демо больше нельзя" if demo else ""))
        if not data:
            raise ValueError(f"Файл {name[:80]} пустой")
        total += len(data)
        out.append((f"{stem[:100]}.{ext}", data))
    if total > MAX_TOTAL:
        raise ValueError(f"Вместе файлы больше {MAX_TOTAL // MB} МБ")
    if out and demo and in_room + total > ROOM_QUOTA:
        raise ValueError(f"В демо файлы вместе занимают до {ROOM_QUOTA // MB} МБ. Удалите старые объявления с файлами")
    if out and (used + total > QUOTA[kind] or shutil.disk_usage(DIR).free < MIN_FREE + total):
        raise ValueError("Место для файлов закончилось. Удалите старые объявления с файлами")
    return out


def save(data: bytes) -> str:
    code = secrets.token_hex(16)
    (DIR / code).write_bytes(data)
    return code


def sweep(db) -> None:
    """Стирает с диска файлы удалённых объявлений. Свежие не трогаем: их запись может ещё не закончиться."""
    known = {r["code"] for r in db.execute("SELECT code FROM notice_files")}
    for p in DIR.iterdir():
        if p.name not in known and p.stat().st_mtime < time.time() - 600:
            p.unlink(missing_ok=True)


def _sign(db, *parts: int | str) -> str:
    find = "SELECT value FROM cache WHERE key='files:secret'"
    if not db.execute(find).fetchone():
        db.execute("INSERT OR IGNORE INTO cache VALUES('files:secret',?,0)", (secrets.token_hex(32),))
    key = db.execute(find).fetchone()["value"]
    return hmac.new(key.encode(), ":".join(map(str, parts)).encode(), hashlib.sha256).hexdigest()[:40]


def url(db, fid: int, uid: int) -> str:
    until = (int(time.time()) // 3600 + 2) * 3600  # в пределах часа адрес один и тот же, экран не перерисовывается
    return f"/api/files/{fid}/{uid}/{until}/{_sign(db, fid, uid, until)}"


def check(db, fid: int, uid: int, until: int, sign: str) -> bool:
    return until > time.time() and hmac.compare_digest(sign.encode(), _sign(db, fid, uid, until).encode())


def graph_url(db, uid: int, mid: int, depth: int) -> str:
    until = (int(time.time()) // 3600 + 2) * 3600
    return f"/api/export/graph/{uid}/{mid}/{depth}/{until}/{_sign(db, 'graph', uid, mid, depth, until)}"


def graph_check(db, uid: int, mid: int, depth: int, until: int, sign: str) -> bool:
    return until > time.time() and hmac.compare_digest(sign.encode(), _sign(db, "graph", uid, mid, depth, until).encode())


def graph_zip(items: list[dict], links: list[dict]) -> bytes:
    """Темы папками по предметам и связи в виде [[ссылок]]: такой архив открывается в Obsidian как готовый граф."""
    names, taken = {}, set()
    for m in items:
        base = name = note_name(m["title"])[:-3][:100].strip()
        n = 1
        while name.lower() in taken:  # Obsidian ищет заметку по имени, поэтому оно одно на весь архив
            n += 1
            name = f"{base} ({n})"
        taken.add(name.lower())
        names[m["id"]] = name
    near: dict[int, list[int]] = {}
    for x in links:
        if x["a"] in names and x["b"] in names:
            near.setdefault(x["a"], []).append(x["b"])
            near.setdefault(x["b"], []).append(x["a"])
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for m in items:
            text = note_text(m["title"], m["subject"], m["body"] or "Конспекта пока нет.")
            if near.get(m["id"]):
                text += "\n## Связанные темы\n\n" + "\n".join(f"- [[{names[i]}]]" for i in dict.fromkeys(near[m["id"]])) + "\n"
            z.writestr(f"{note_name(m['subject'])[:-3][:80].strip()}/{names[m['id']]}.md", text)
    return out.getvalue()


def note_url(db, mid: int, uid: int) -> str:
    until = (int(time.time()) // 3600 + 2) * 3600
    return f"/api/export/{mid}/{uid}/{until}/{_sign(db, 'note', mid, uid, until)}"


def note_check(db, mid: int, uid: int, until: int, sign: str) -> bool:
    """Слово note в подписи не даёт открыть конспект по ссылке на файл с тем же номером и наоборот."""
    return until > time.time() and hmac.compare_digest(sign.encode(), _sign(db, "note", mid, uid, until).encode())


def note_name(title: str) -> str:
    """Имя файла из названия темы, без знаков, которые не принимают Windows и Obsidian."""
    name = re.sub(r'[\\/:*?"<>|#^\[\]]', " ", "".join(c if c.isprintable() else " " for c in title))
    return (" ".join(name.split()).strip(". ") or "Конспект") + ".md"


def note_text(title: str, subject: str, body: str) -> str:
    """Конспект как файл Markdown. Название сверху не повторяем, если текст с него и начинается."""
    title, body = " ".join(title.split()), body.replace("\r\n", "\n").strip()
    first, _, rest = body.partition("\n")
    if re.fullmatch(r"#\s+" + re.escape(title), first.strip(), re.I):
        body = rest.strip()
    return f"# {title}\n\nПредмет: {' '.join(subject.split())}\n\n{body}\n"
