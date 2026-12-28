"""Старые и большие файлы лекций, лекция в другом разделе курса, замена черновиков. Образцы сделаны в LibreOffice."""
import gzip
import io
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation
from pptx.util import Inches

from app import autonotes, extract, moodle
from tests.test_ai import api, c, student  # noqa: F401
from tests.test_autonotes import LONG, body, world  # noqa: F401
from tests.test_lectures import FILE, module

FILES = Path(__file__).with_name("files")


def sample(ext):
    path = FILES / f"lecture.{ext}"
    return path.read_bytes() if path.exists() else gzip.decompress(path.with_name(path.name + ".gz").read_bytes())


@pytest.mark.parametrize("ext, more", [("doc", "Вставка | Постоянная"), ("odt", "Ёмкость «стека»"), ("ppt", "## Queue\nОчередь"), ("odp", "Очередь работает")])
def test_old_formats(ext, more):
    text = extract.from_file("Лекция." + ext, sample(ext))[2]
    assert "принципу LIFO" in text and "FIFO" in text and more in text
    assert not any(x in text for x in ("Колонтитул", "Заметка", "\x07", "number"))


@pytest.mark.parametrize("ext", ["doc", "ppt", "odt", "odp"])
def test_broken_old_file_is_refused(ext):
    data = sample(ext)
    for bad in (b"x" * 500, data[:len(data) // 3], data[:2000] + b"\xff" * 3000):
        with pytest.raises(ValueError):
            extract.from_file("a." + ext, bad)


def test_groups_tables_and_renamed_files():
    p, out = Presentation(), io.BytesIO()
    slide = p.slides.add_slide(p.slide_layouts[6])
    slide.shapes.add_group_shape().shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(1)).text_frame.text = "Очередь работает по принципу первым пришёл, первым ушёл"
    p.save(out)
    assert "Очередь" in extract.from_file("a.ppt", out.getvalue())[2]  # новый формат под старым именем
    d, out = Document(), io.BytesIO()
    row = d.add_table(1, 2).rows[0].cells
    row[0].text, row[1].text = "Операция над стеком", "Сложность операции постоянная"
    d.save(out)
    assert "Операция над стеком | Сложность" in extract.from_file("a.docx", out.getvalue())[2]
    with pytest.raises(ValueError, match="20 МБ"):
        extract.from_file("a.pdf", b"x" * (extract.MAX_FILE + 1))


COURSE = [{"id": 1, "modules": [{"id": 10, "name": "Видео", "modname": "url"}]},
          {"id": 2, "modules": [module(20, "Лекция 3. Законы сохранения энергии", "3.ppt"), module(21, "Задания: законы сохранения энергии", "z.docx")]},
          {"id": 3, "modules": [{"id": 30, "name": "Материалы", "modname": "subsection", "instance": 7}]},
          {"id": 4, "component": "mod_subsection", "itemid": 7, "modules": [module(40, "Конспект", "k.ppt")]}]


def test_lecture_is_found_in_other_section(monkeypatch):
    def answer(function, courseid, **only):
        want = only.get("options[0][value]")
        return [s for s in COURSE if not want or str(s["id"]) == want]
    taken = []
    monkeypatch.setattr(moodle, "patient", answer)
    monkeypatch.setitem(moodle._state, "token", "t")
    monkeypatch.setattr(moodle, "_download", lambda url: taken.append(url.removeprefix(FILE)) or sample("ppt"))
    moodle._whole.clear()
    assert "LIFO" in moodle.lecture(1, "s1", "Законы сохранения энергии") and taken == ["3.ppt"]
    assert "LIFO" in moodle.lecture(1, "s3", "Что угодно") and taken[-1] == "k.ppt"
    for title in ("Строение атома и кванты", "Законы Ньютона", ""):  # чужую лекцию вместо своей не берём
        with pytest.raises(moodle.NoLecture):
            moodle.lecture(1, "s1", title)
    moodle._whole.clear()


def test_draft_gives_way_to_lecture(world, api, monkeypatch):  # noqa: F811
    db, uid = world
    autonotes.save(db, on=True)
    for _ in range(4):
        autonotes.step()
    draft = body(db, uid, "Куча")["body"]
    assert autonotes.mark(db, body(db, uid, "Куча")) == "title"
    db.execute("UPDATE auto_notes SET tries=0")
    autonotes.save(db, on=True, titles=False, redo=True)
    autonotes.step()
    assert body(db, uid, "Куча")["body"] == draft and "нет файлов" in autonotes.report(db)["drafts"][0]  # лекции нет: черновик цел, причина видна
    monkeypatch.setattr(moodle, "lecture", lambda *a: LONG)
    api.answer = LONG
    db.execute("UPDATE auto_notes SET tries=0")
    autonotes.step()
    assert autonotes.mark(db, body(db, uid, "Куча")) == "lecture"
    autonotes.step()
    assert not autonotes.state(db)["on"] and not autonotes.state(db)["redo"]
