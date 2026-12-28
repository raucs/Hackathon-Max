"""Гости, которые видят сервис впервые: вопросы теста читаются по-русски, повтор ответа не меняет результат."""
import json
import random
import re

from app import demo, knowledge
from app.db import connect
from tests.test_api import c, demo as enter, fresh_limits  # noqa: F401


def every_question():
    items = [{"id": i, "subject": s, "title": t, "body": b} for i, (s, t, b) in enumerate(demo.NOTES)]
    for seed in range(5):
        for m in items:
            yield from knowledge.questions(m, [x for x in items if x is not m], random.Random(seed))


def test_name_with_dash_is_one_term():
    text = "Формула Ньютона — Лейбница — это равенство определённого интеграла разности значений первообразной."
    assert knowledge.definitions(text)[0][:2] == ("Формула Ньютона — Лейбница", "Равенство определённого интеграла разности значений первообразной")
    assert knowledge.definitions("Матрица — это прямоугольная таблица чисел.")[0][0] == "Матрица"


def test_missing_word_is_plain_russian():
    """Среди вариантов не бывает обломков вроде «don» из «don't» и названий со строчной буквы вроде «россия»."""
    gaps = [q for q in every_question() if q["q"].startswith("Какое слово")]
    assert len(gaps) > 100
    for q in gaps:
        assert all(re.fullmatch(r"[а-яё-]+", x) for x in q["options"]), q
        assert "россия" != q["options"][q["right"]]


def test_every_demo_note_has_a_quiz(c):
    seen = {q["material_id"] for q in every_question()}
    assert seen == set(range(len(demo.NOTES)))


def test_repeated_answer_shows_what_was_counted(c):
    u = enter(c)
    quiz = c.post("/api/quiz", json={}, headers=u).json()
    db = connect()
    right = json.loads(db.execute("SELECT items FROM quizzes WHERE id=?", (quiz["id"],)).fetchone()["items"])[0]["right"]
    db.close()
    say = lambda choice: c.post(f"/api/quiz/{quiz['id']}/answer", json={"n": 0, "choice": choice}, headers=u).json()  # noqa: E731
    first, again = say((right + 1) % 4), say(right)
    assert (first["ok"], again["ok"], again["points"]) == (False, False, 0)
    assert again["right"] == right
