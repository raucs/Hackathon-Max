"""Дыры, найденные при ревью: зависание от необычного текста, занятые места в демо, чужая группа, приоритет в очереди."""
import io
import time
import zipfile

import pytest

from app import auth, extract, knowledge, llm, main
from app.db import connect
from tests.test_api import account, c, demo, fresh_limits, head, office  # noqa: F401

GROUP = "ИВТб-1301-06-00"


@pytest.mark.parametrize("text", ["[" * 200_000, "[[а|" * 50_000, "[а](" * 50_000, "а" + "\n" * 200_000 + "б", " \n" * 100_000 + "б"])
def test_strange_text_does_not_hang(text):
    """Раньше 20 тысяч скобок разбирались 11 секунд, и всё это время сервер не отвечал никому."""
    at = time.process_time()
    knowledge.sentences(text), knowledge.wiki_links(text), knowledge.terms("Тема", text)
    llm.Mask(["Примеров Иван"]).hide("a" * 100_000)
    assert time.process_time() - at < 5


def test_markup_is_still_understood():
    text = "- Матрица — это [таблица](https://vyatsu.ru) чисел\n\n  2) см. [[Лекции/Ряды#Начало|ряды]] и [[Пределы]]"
    assert knowledge.clean(text) == "Матрица — это таблица чисел\n\nсм. ряды и Пределы"
    assert knowledge.wiki_links(text) == {"ряды", "пределы"}
    assert "ivan.p@vyatsu.ru" not in llm.Mask([]).hide("Почта: ivan.p@vyatsu.ru")


def test_document_with_huge_markup_is_refused():
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b" " * (extract.MAX_XML + 1))
    with pytest.raises(ValueError, match="слишком большой"):
        extract.from_file("a.docx", f.getvalue())


def test_test_login_when_all_seats_are_taken(c):
    """Вход помнится неделю, поэтому к показу все студенты бывают заняты. Новые гости не садятся все на одного."""
    auth.TEST_CSV.write_text("login,password,test\nstudent,p,s101\n", encoding="utf-8")
    try:
        seen = []
        for i in range(28):
            r = c.post("/api/login/account", json={"login": "student", "password": "p", "device": f"phone-{i}"}).json()
            seen.append(c.get("/api/me", headers=head(r["token"])).json())
    finally:
        auth.TEST_CSV.unlink()
    ids = [x["person"] for x in seen]
    assert len(set(ids[:23])) == 23 and ids[23:] == ids[:5] and not any(x["elder"] for x in seen)


def test_account_without_group_sees_no_notices(c, monkeypatch):
    """Учётка, в которой группа не указана, не открывает объявления группы, выбранной из списка."""
    h = head(account(c, 71).json()["token"])
    db = connect()
    author = db.execute("SELECT id FROM users WHERE account='stud000001'").fetchone()["id"]
    db.execute("INSERT INTO notices(space,author_id,author,grp,text,created_at) VALUES('real',?,'И',?,'Своим',?)", (author, GROUP, int(time.time())))
    assert "Своим" in [n["text"] for n in c.get("/api/notices", headers=h).json()]
    u = {"space": "real", "grp": GROUP}
    assert author in [int(p["id"][5:]) for p in main.recipients(db, u)]
    known = auth.accounts()
    monkeypatch.setattr(main.config, "ADMIN_LOGINS", set())  # учётка из настроек заодно администратор, ему видно всё
    monkeypatch.setattr(auth, "accounts", lambda: [{**a, "group": ""} for a in known])
    assert c.get("/api/notices", headers=h).json() == [] and main.recipients(db, u) == []
    db.execute("DELETE FROM notices WHERE text='Своим'")
    db.close()


def queue_of(c, host, subject="Сети"):
    r = c.post("/api/receptions", json={"teacher": "xx", "subject": subject, "room": "1-1", "minutes": 60}, headers=host)
    return "/api/receptions/" + r.json()["code"]


def test_forgotten_and_empty_receptions_keep_priority(c):
    host = demo(c, role="teacher")
    room = c.get("/api/me", headers=host).json()["room"]
    a, b, late = demo(c, room), demo(c, room), demo(c, room)
    url = queue_of(c, host)
    for x in (a, b):
        c.post(url + "/join", json={}, headers=x)
    c.post(url + "/close", json={}, headers=host)
    r = c.post(url + "/draw", headers=host).json()
    waiting = r["entries"][1]["name"]
    c.post(url + "/finished", json={}, headers=host)
    c.post(url + "/skip", json={}, headers=host)
    db = connect()  # второго не успели принять, а завершить приём забыли
    db.execute("UPDATE entries SET late=0 WHERE name=? AND state<>'done'", (waiting,))
    db.execute("UPDATE receptions SET until_at=? WHERE code=?", (int(time.time()) - main.OVERTIME - 60, url.split("/")[-1]))
    db.close()
    assert c.post(url + "/join", json={}, headers=late).status_code == 409  # в забытый приём уже не записаться
    c.post(queue_of(c, host) + "/end", json={}, headers=host)  # открыли по ошибке и сразу закрыли
    url = queue_of(c, host)
    for x in (a, b, late):
        c.post(url + "/join", json={}, headers=x)
    r = c.post(url + "/close", json={}, headers=host).json()
    assert [e["name"] for e in r["entries"] if e["prio"]] == [waiting]


def test_guest_cannot_get_admin_rights(c):
    """Администратора нет в списке «Сменить», прямой запрос отклонён, а вход, сделанный так раньше, больше не действует."""
    room = c.get("/api/me", headers=demo(c)).json()["room"]
    for h in ({}, demo(c), demo(c, room)):  # без входа, из чужой комнаты и из этой
        assert c.post("/api/login/demo", json={"room": room, "person": "a1"}, headers=h).status_code == 403
    assert c.post("/api/login/demo", json={"code": "demo-1", "person": "a1"}).status_code == 403
    assert c.get("/api/demo/people", headers=demo(c, room)).json()["admins"] == []
    assert [x["id"] for x in c.get("/api/demo/people", headers=office(room)).json()["admins"]] == ["a1"]
    assert c.post("/api/login/demo", json={"room": room, "person": "a1"}, headers=office(room)).status_code == 200
    assert c.post("/api/login/demo", json={"code": "demo-1", "person": "a1"}, headers=office(room)).status_code == 403  # права только в своей комнате
    for via in ("", "s101", "t1"):
        with main.connect() as db:
            old = head(auth.new_session(db, main.enter_room(db, room, "a1"), auth.device_mark("max:909"), via))
            assert auth.demo_guest(db, "max:909") is None  # боту в личке он тоже не администратор
        assert c.get("/api/me", headers=old).status_code == c.get("/api/chats", headers=old).status_code == 401
        assert c.post("/api/demo/reset", json={}, headers=old).status_code == 401
    student = c.post("/api/login/demo", json={"room": room, "person": "s101"}, headers=old)
    assert student.status_code == 200 and not c.get("/api/me", headers=head(student.json()["token"])).json()["admin"]


def test_odd_values_are_refused(c):
    h = demo(c)
    assert c.get(f"/api/materials/{10 ** 30}", headers=h).status_code == 400
    body = b'{"login": "\\ud800", "password": "x"}'
    assert c.post("/api/login/account", content=body, headers={"Content-Type": "application/json"}).status_code == 400
