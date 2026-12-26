import io
import random
from datetime import date

import pytest
from pptx import Presentation

from app import demo, extract, knowledge, llm, queue, schedule

ITEMS = [{"id": i, "subject": s, "title": t, "body": b} for i, (s, t, b) in enumerate(demo.NOTES)]


def titles(links):
    return {frozenset((ITEMS[x["a"]]["title"], ITEMS[x["b"]]["title"])) for x in links}


def test_links_cross_subjects_and_explained():
    links, concepts = knowledge.build_links(ITEMS, {})
    assert frozenset(("Производная функции", "Кинематика точки")) in titles(links)
    assert frozenset(("Матрицы и операции над ними", "Массивы и вложенные циклы")) in titles(links)
    assert frozenset(("Рекурсия", "Кинематика точки")) not in titles(links)
    assert all(len(x["why"]) > 1 for x in links)
    assert any(c["name"] == "система счисления" for c in concepts)


def test_marks_and_wiki_links():
    links, _ = knowledge.build_links(ITEMS, {})
    e = links[0]
    hidden, _ = knowledge.build_links(ITEMS, {(e["a"], e["b"]): -1})
    assert (e["a"], e["b"]) not in {(x["a"], x["b"]) for x in hidden}
    two = [{"id": 1, "title": "Лес", "body": "смотри [[Горы|горы]]"}, {"id": 2, "title": "Горы", "body": "камни"}]
    assert knowledge.build_links(two, {})[0][0]["kind"] == "manual"


def test_quiz_answers_come_from_material():
    for m in ITEMS:
        quiz = knowledge.make_quiz([m], ITEMS, 6, 1)
        assert len(quiz) >= 5
        for q in quiz:
            assert len(set(q["options"])) == 4 and q["quote"] in knowledge.clean(m["body"])
    assert len({q["material_id"] for q in knowledge.make_quiz(ITEMS[:6], ITEMS, 6)}) == 6


def test_level():
    assert [knowledge.level(x) for x in ([], [0], [1], [1, 1, 1], [1, 1, 0, 0], [0, 0, 1, 1, 1, 1, 1, 1, 1, 1])] == \
        ["", "gap", "ok", "strong", "gap", "strong"]


def test_schedule_cells():
    rows = [["День", "Интервал", "Г"], ["пн", "08:20-09:50", ""],
            [None, "10:00-11:30", "АБВб-1301-06-00, 01 подгруппа Физика Лабораторная работа Иванов\nИ.И. 1-109"],
            [None, None, "АБВб-1301-06-00, 02 подгруппа Физика Лабораторная работа Петров П.П. 2-\n209_"],
            ["вт", "08:20-09:50", "Физика Лекция Иванов И.И. 2-404"],
            [None, "10:00-11:30", "АБВб-1301-06-00, 01 подгруппа Спорт Практическое занятие (11 039) Практическое занятие "
             "Сидоров С.С. 9-101 АБВб-1301-06-00, 03 подгруппа Спорт Практическое занятие (11 039) Практическое занятие Котов К.К. 9-102"],
            [None, "11:45-13:15", "Час с куратором Иванов И.И. 1-312"]]
    got = schedule.parse_rows(rows, date(2026, 12, 21))
    assert [(x["date"][-2:], x["sub"], x["room"]) for x in got] == \
        [("21", 1, "1-109"), ("21", 2, "2-209"), ("22", 0, "2-404"), ("22", 1, "9-101"), ("22", 3, "9-102"), ("22", 0, "1-312")]
    assert got[0]["teacher"] == "Иванов И.И." and got[5]["subject"] == "Час с куратором"
    assert schedule.subgroup_sets(got) == {"Спорт": [1, 3], "Физика": [1, 2]}
    assert [schedule.is_mine(x, 1, {"Спорт": 3}) for x in got] == [True, False, True, False, True, True]


def test_index():
    page = ('<div class="grpPeriod" data-grp_period_id="11" >\n ИВТб-1301-06-00  </div><a href="/reports/schedule/Group/'
            '27032_1_21122026_03012027.pdf">x</a>')
    assert schedule.parse_index(page) == {"ИВТб-1301-06-00": [
        {"id": "27032_1_21122026_03012027", "from": "2026-12-21", "to": "2027-01-03"}]}


def test_draw_is_fair_and_reproducible():
    people = [{"ticket": str(i), "prio": int(i == 7)} for i in range(8)]
    secret, commit = queue.new_secret()
    assert queue.commitment(secret) == commit
    order = queue.draw(people, secret, "42")
    assert order == queue.draw(random.sample(people, 8), secret, "42") and order[0]["ticket"] == "7"
    first = [queue.draw(people[:4], secret, str(n))[0]["ticket"] for n in range(4000)]
    assert all(850 < first.count(str(i)) < 1150 for i in range(4))


def test_extract():
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text = "Матрицы", "Матрица — это прямоугольная таблица чисел."
    f = io.BytesIO()
    p.save(f)
    title, kind, text = extract.from_file("лекция 1.pptx", f.getvalue())
    assert (title, kind) == ("лекция 1", "slides") and text.startswith("## Матрицы\nМатрица — это")
    assert extract.from_file("a.md", b"---\ntags: x\n---\n" + "Матрица — это таблица чисел из строк и столбцов".encode())[2].startswith("Матр")
    for name, data in (("a.exe", b"x" * 99), ("a.pptx", b"x" * 99), ("a.pdf", b"x" * 99), ("a.txt", b"x")):
        with pytest.raises(ValueError):
            extract.from_file(name, data)


def test_llm_drops_invented_quotes(monkeypatch):
    good = {"q": "Что такое матрица?", "right": "а", "wrong": ["б", "в", "г"], "quote": "Матрица это таблица чисел"}
    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "_ask", lambda *a: {"questions": [good, {**good, "quote": "Этого в тексте не было"}, {"q": 1}]})
    assert len(llm.questions("Т", "Матрица — это таблица чисел.")) == 1
    monkeypatch.setattr(llm, "_ask", lambda *a: 1 / 0)
    assert llm.questions("Т", "текст") == []
