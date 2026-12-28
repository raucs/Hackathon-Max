"""Конспект из лекции Moodle и «Привести в порядок» на испорченных ответах модели. Настоящие сервисы не вызываются."""
import io
import json
import secrets
import time

import httpx
import pytest
from docx import Document

from app import config, lectures, llm, main, moodle
from app.db import connect
from test_ai import NOTE, add, api, c, student  # noqa: F401

LECTURE = "Стек это структура данных. Стек работает по принципу LIFO. Стек хранит адреса возврата функций. Очередь работает по принципу FIFO."
FILE = "https://moodle.test/webservice/pluginfile.php/1/"
TIDIED = "## Стек\nСтек — это структура данных, работает по принципу LIFO. Стек хранит адреса возврата функций. Глубина стека 1024 кадра.\n\nОчередь работает по принципу FIFO."


def docx(text=LECTURE):
    d, out = Document(), io.BytesIO()
    d.add_paragraph(text)
    d.save(out)
    return out.getvalue()


def module(i, name, *files, kind="resource"):
    return {"id": i, "name": name, "modname": kind, "contents": [{"type": "file", "filename": f, "fileurl": FILE + f} for f in files]}


@pytest.mark.parametrize("answer", [
    TIDIED + "\n\nУТОЧНИТЬ\n- «Очередь работает иначе» || Чем именно?",
    "```markdown\n" + TIDIED + "\n```",
    "Вот приведённый в порядок конспект:\n" + TIDIED,
    '{"text":"' + TIDIED + ' Формула \\( LIFO \\)","unclear":[]}',  # настоящие переносы и одиночная черта внутри JSON
])
def test_tidy_reads_any_shape(api, answer):  # noqa: F811
    api.answer = answer
    r = llm.tidy("Стек", NOTE)
    assert r["text"].startswith("## Стек") and "FIFO" in r["text"] and "УТОЧНИТЬ" not in r["text"] and "Вот" not in r["text"]
    assert len(r["unclear"]) == ("||" in answer) and len(api.sent) == 1 and "response_format" not in api.sent[0]


def test_garbled_answer_is_asked_again_and_explained(api):  # noqa: F811
    api.answer = "  "
    with pytest.raises(llm.Trouble, match="пустой"):
        llm.tidy("Стек", NOTE)
    assert len(api.sent) == 2
    api.answer = '{"questions": ['
    with pytest.raises(llm.Trouble, match="испорченный"):
        llm.raw_questions("Стек", NOTE)
    assert len(api.sent) == 4


def test_slow_model_is_named(api, monkeypatch):  # noqa: F811
    def slow(*a):
        raise httpx.ReadTimeout("")
    monkeypatch.setattr(llm, "_send", slow)
    with pytest.raises(llm.Trouble, match="не успела"):
        llm.tidy("Стек", NOTE)


def test_parts_keep_everything():
    text = "\n".join(f"Абзац {i} " + "слово " * 300 for i in range(20)) + "\n" + "я" * 30_000
    got = llm.parts(text)
    assert all(len(p) <= llm.PART for p in got) and "".join("".join(got).split()) == "".join(text.split())


def test_lecture_files_are_chosen():
    s = [{"id": 5, "section": 1, "modules": [module(1, "Л1.1 Стек", "stek.pdf"), module(2, "Л1.1 Стек, слайды", "stek.pptx"), module(3, "П1.1 Практика", "p.docx"),
                                               module(4, "Задание на дом", "dz.docx"), module(6, "Страница", "index.html", "a.png", kind="page"), module(7, "Сайт", "x.pdf", kind="url")]},
         {"id": 9, "section": 2, "modules": [module(8, "Другая", "other.pdf")]}]
    assert [n for n, _ in moodle.lecture_files(s, "s5")] == ["stek.pdf", "Страница.html"]
    assert [n for n, _ in moodle.lecture_files(s, "m8")] == ["other.pdf"]
    assert moodle.lecture_files(s, "s77") == []


def test_token_goes_only_to_moodle(monkeypatch):
    monkeypatch.setattr(config, "MOODLE_URL", "https://moodle.test")
    monkeypatch.setattr(moodle.httpx, "stream", lambda *a, **k: pytest.fail("ключ ушёл на чужой адрес"))
    for url in ("https://evil.test/a.pdf", "http://moodle.test/a.pdf", "https://moodle.test@evil.test/a.pdf"):
        with pytest.raises(moodle.MoodleError):
            moodle._download(url)


@pytest.fixture
def topic(student, monkeypatch):  # noqa: F811
    """Тема из Moodle на графе у студента и сам Moodle с одним файлом."""
    course = secrets.randbelow(10 ** 9)
    monkeypatch.setattr(moodle, "enabled", lambda: True)
    monkeypatch.setattr(config, "MOODLE_URL", "https://moodle.test")
    monkeypatch.setattr(moodle, "_state", {"token": "t", "user": 7})
    monkeypatch.setattr(moodle, "call", lambda f, wait=60, **p: [{"id": 5, "section": 1, "modules": [module(1, "Л1.1 Стек", "stek.docx")]}])
    real = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=docx()) if r.url.params["token"] == "t" else httpx.Response(403)))
    monkeypatch.setattr(moodle.httpx, "stream", real.stream)
    uid, db = student.get("/api/me").json()["id"], connect()
    mid = main.add_material(db, uid, "Программирование", "Стек", "lecture", "")
    t = db.execute("INSERT INTO moodle_topics(grp,course_id,item,subject,title,term,ord,wide) VALUES('Г',?,'s5','Программирование','Стек','',1,1)", (course,)).lastrowid
    db.execute("INSERT INTO moodle_copies VALUES(?,?,?)", (uid, t, mid))
    db.close()
    return mid


def finish(c, mid):  # noqa: F811
    for _ in range(200):
        s = c.get(f"/api/lectures/{mid}").json()
        if s["state"] != "work":
            return s
        time.sleep(0.02)
    pytest.fail("не закончилось")


def test_lecture_becomes_note(student, api, topic):  # noqa: F811
    student.post("/api/ai/consent", json={"ok": True})
    assert student.get(f"/api/materials/{topic}").json()["moodle"] is True
    api.answer = "## Стек\nСтек — это структура данных, работает по принципу LIFO.\n\nСтек придумал Тьюринг в 1946 году."
    assert student.post(f"/api/lectures/{topic}").status_code == 200
    assert finish(student, topic)["state"] == "done"
    m = student.get(f"/api/materials/{topic}").json()
    assert "LIFO" in m["body"] and "1946" not in m["body"] and m["versions"] == 1
    student.post(f"/api/ai/materials/{topic}/restore")
    assert student.get(f"/api/materials/{topic}").json()["body"] == LECTURE


def test_without_consent_only_text_comes(student, api, topic):  # noqa: F811
    student.post(f"/api/lectures/{topic}")
    assert finish(student, topic) == {"state": "done", "text": "Текст лекции загружен."}
    assert api.sent == [] and student.get(f"/api/materials/{topic}").json()["body"] == LECTURE
    assert student.post(f"/api/lectures/{topic}").status_code == 403


def test_text_stays_when_model_fails(student, api, topic):  # noqa: F811
    student.post("/api/ai/consent", json={"ok": True})
    api.answer = " "
    student.post(f"/api/lectures/{topic}")
    s = finish(student, topic)
    assert s["state"] == "error" and s["text"].startswith("Текст лекции загружен. Конспект не получился: Нейросеть")
    assert student.get(f"/api/materials/{topic}").json()["body"] == LECTURE


def test_reasons_are_told(student, topic, monkeypatch):  # noqa: F811
    monkeypatch.setattr(moodle, "call", lambda *a, **k: [{"id": 5, "section": 1, "modules": []}])
    student.post(f"/api/lectures/{topic}")
    assert "нет файлов лекции" in finish(student, topic)["text"]

    def down(*a, **k):
        raise moodle.MoodleError("ConnectError")
    monkeypatch.setattr(moodle, "call", down)
    student.post(f"/api/lectures/{topic}")
    assert "не отвечает" in finish(student, topic)["text"]


def test_only_own_and_only_from_moodle(student, topic):  # noqa: F811
    room = student.get("/api/me").json()["room"]
    other = {"Authorization": "Bearer " + student.post("/api/login/demo", json={"room": room}).json()["token"]}
    assert student.post(f"/api/lectures/{topic}", headers=other).status_code == 404
    plain = add(student)
    assert student.get(f"/api/materials/{plain}").json()["moodle"] is False
    assert lectures.source(connect(), 0, topic) is None and json.dumps(student.get(f"/api/lectures/{plain}").json())


@pytest.mark.parametrize("status, word", [(503, "технические работы"), (404, "неверный адрес"), (302, "другой адрес"), (403, "не пускает"), (200, "неверный адрес")])
def test_moodle_failure_is_named(monkeypatch, status, word):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(status, text="<html>", headers={"location": "https://x.test/"} if status == 302 else {})))
    monkeypatch.setattr(moodle.httpx, "post", client.post)
    monkeypatch.setattr(config, "MOODLE_URL", "https://moodle.test")
    with pytest.raises(moodle.MoodleError) as e:
        moodle._post("/login/token.php", {})
    assert word in moodle.reason(e.value)


def test_loaded_topics_hide_the_failure(student, topic, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "MOODLE_GROUP", "Г")
    monkeypatch.setattr(moodle, "_history", {"next": 0.0, "state": "error", "text": "беда"})
    db, uid = connect(), student.get("/api/me").json()["id"]
    u = {"id": uid, "space": "real", "role": "student", "grp": "Г"}
    assert main.moodle_state(db, u)["state"] == "old" and main.moodle_state(db, {**u, "id": 0})["text"] == "беда"


def test_gateway_timeout_is_retried(monkeypatch):
    seen = []

    def answer(r):
        seen.append(r)
        return httpx.Response(504) if len(seen) == 1 else httpx.Response(200, json=[{"id": 1}])
    monkeypatch.setattr(moodle.httpx, "post", httpx.Client(transport=httpx.MockTransport(answer)).post)
    monkeypatch.setattr(config, "MOODLE_URL", "https://moodle.test")
    monkeypatch.setattr(moodle, "_state", {"token": "t", "user": 7})
    assert moodle.patient("core_enrol_get_users_courses") == [{"id": 1}] and len(seen) == 2


def test_log_names_code_and_request_without_secrets(monkeypatch, caplog):
    monkeypatch.setattr(moodle.httpx, "post", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))).post)
    for k, v in {"MOODLE_URL": "https://moodle.test", "MOODLE_TOKEN": "", "VYATSU_LOGIN": "stud777", "VYATSU_PASSWORD": "parol"}.items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setattr(moodle, "_state", {"token": "klyuch", "user": 7})
    with pytest.raises(moodle.MoodleError):
        moodle.call("core_course_get_contents", courseid=1)
    moodle._state["token"] = ""
    with pytest.raises(moodle.MoodleError):
        moodle._login()
    own = "\n".join(r.getMessage() for r in caplog.records if r.name == "moodle")
    assert "core_course_get_contents: код ответа 500" in own and "/login/token.php: код ответа 500" in own
    assert not any(x in own for x in ("stud777", "parol", "klyuch"))
