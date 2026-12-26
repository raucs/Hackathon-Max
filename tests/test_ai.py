"""Нейросеть на имитации API: настоящий сервис в тестах не вызывается."""
import json
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import ai, config, llm, main
from app.db import connect

NOTE = ("Стек это структура данных, опр. работает по принципу LIFO. Стек хранит адреса возврата функций. "
        "Глубина стека 1024 кадра. Очередь работает иначе, по принципу FIFO. Лекцию читал Петров П.П., группа ИВТб-1301-06-00")
GOOD = {"q": "По какому принципу работает стек?", "right": "LIFO", "wrong": ["FIFO", "FILO", "LILO"], "quote": "работает по принципу LIFO"}


class Fake:
    """Отвечает как GigaChat API: токен по ключу, список моделей, ответ модели."""

    def __init__(self):
        self.tokens, self.sent, self.answer = 0, [], {"questions": [GOOD]}
        self.models, self.codes, self.valid = ["GigaChat-3-Ultra", "GigaChat-2-Max", "GigaChat"], {}, None

    def __call__(self, r: httpx.Request) -> httpx.Response:
        if str(r.url) == llm.OAUTH_URL:
            assert r.headers["authorization"] == "Basic a2V5" and r.headers["rquid"] and r.content == b"scope=GIGACHAT_API_PERS"
            self.tokens += 1
            self.valid = f"Bearer t{self.tokens}"
            return httpx.Response(200, json={"access_token": f"t{self.tokens}", "expires_at": int(time.time() + 1800) * 1000})
        assert r.url.host == "api.giga.chat"
        if r.headers["authorization"] != self.valid:
            return httpx.Response(401, json={"status": 401})
        if r.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": m} for m in self.models]})
        x = json.loads(r.content)
        self.sent.append(x)
        if x["model"] in self.codes:
            return httpx.Response(self.codes[x["model"]], json={})
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer, ensure_ascii=False)
        return httpx.Response(200, json={"choices": [{"message": {"content": text}, "finish_reason": "stop"}]})


@pytest.fixture
def api(monkeypatch):
    fake = Fake()
    for k, v in {"_http": httpx.Client(transport=httpx.MockTransport(fake)), "_token": ("", 0.0), "_plain": False,
                 "_listed": (0.0, set()), "_skip": {}, "_stop": (0.0, "")}.items():
        monkeypatch.setattr(llm, k, v)
    llm._cache.clear()
    llm._sent.clear()
    monkeypatch.setattr(config, "LLM_PROVIDER", "")
    monkeypatch.setattr(config, "LLM_KEY", "a2V5")
    return fake


@pytest.fixture
def c():
    with TestClient(main.app) as client:
        yield client


@pytest.fixture
def student(c):
    main.demo_logins.hits.clear()
    token = c.post("/api/login/demo", json={"code": "demo-1"}).json()["token"]
    c.headers["Authorization"] = "Bearer " + token
    return c


def add(c, body=NOTE):
    return c.post("/api/materials", json={"subject": "Программирование", "title": "Стек", "body": body}).json()["id"]


def test_token_model_and_reuse(api):
    assert llm.questions("Стек", NOTE) == [GOOD]
    llm.questions("Стек", NOTE + " Ещё.")
    assert api.tokens == 1 and [x["model"] for x in api.sent] == ["GigaChat-3-Ultra"] * 2
    assert api.sent[0]["response_format"]["schema"]["required"] == ["questions"]
    llm.questions("Стек", NOTE)
    assert len(api.sent) == 2  # тот же текст второй раз не уходит


def test_studio_key_goes_straight(api, monkeypatch):
    monkeypatch.setattr(config, "LLM_KEY", "aisk_x")
    monkeypatch.setattr(config, "LLM_PROVIDER", "gigachat")  # сервис всё равно определяется по ключу
    seen = []

    def studio(r):
        seen.append((str(r.url), r.headers["authorization"]))
        if r.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "GigaChat-4-37B-A4B"}, {"id": "GigaChat-4-708B-A41B"}]})
        x = json.loads(r.content)
        assert x["model"] == "GigaChat-4-708B-A41B" and x["response_format"]["json_schema"]["name"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"questions": [GOOD]})}, "finish_reason": "stop"}]})
    monkeypatch.setattr(llm, "_http", httpx.Client(transport=httpx.MockTransport(studio)))
    assert llm.questions("Стек", NOTE) == [GOOD]
    base = "https://api.aistudio.giga.chat/v1"
    assert seen == [(base + "/models", "Bearer aisk_x"), (base + "/chat/completions", "Bearer aisk_x")]


def test_minute_limit_is_shared(api, monkeypatch):
    monkeypatch.setattr(config, "LLM_KEY", "aisk_x")
    calls = []

    def studio(r):
        calls.append(r)
        return httpx.Response(429, headers={"retry-after": "30"})
    monkeypatch.setattr(llm, "_http", httpx.Client(transport=httpx.MockTransport(studio)))
    for i in range(3):  # после отказа с Retry-After сервис не дёргаем
        assert llm.questions("Стек", f"{NOTE} {i}") == []
    assert len(calls) == 1
    monkeypatch.setattr(llm, "_stop", (0.0, ""))
    llm._sent.extend([time.monotonic()] * 25)
    with pytest.raises(llm.Trouble, match="очередь"):
        llm.raw_questions("Стек", NOTE)
    assert len(calls) == 1


def test_expired_token_is_renewed(api):
    llm.questions("Стек", NOTE)
    api.valid = "Bearer отозван"
    assert llm.questions("Стек", NOTE + " Ещё.") == [GOOD] and api.tokens == 2


def test_unavailable_models_are_skipped(api):
    api.models = ["GigaChat-2-Max", "GigaChat"]
    api.codes = {"GigaChat-2-Max": 402}
    assert llm.questions("Стек", NOTE) == [GOOD]
    assert [x["model"] for x in api.sent] == ["GigaChat-2-Max", "GigaChat"]
    llm.questions("Стек", NOTE + " Ещё.")
    assert api.sent[-1]["model"] == "GigaChat" and len(api.sent) == 3


def test_all_packages_spent(api):
    api.codes = dict.fromkeys(api.models, 402)
    with pytest.raises(llm.Trouble, match="запас"):
        llm.raw_questions("Стек", NOTE)
    n = len(api.sent)
    with pytest.raises(llm.Trouble):
        llm.raw_questions("Стек", NOTE)
    assert len(api.sent) == n  # пустой запас не дёргаем каждый раз


def test_private_data_is_hidden_and_restored(api):
    api.answer = {"questions": [{**GOOD, "quote": "Лекцию читал [скрыто1], группа [скрыто2]"}]}
    found = llm.questions("Стек", NOTE + " Орлову сказать, почта a@b.ru, тел. 8 912 345-67-89, stud000001", ["Орлов Иван"])
    out = json.dumps(api.sent, ensure_ascii=False)
    for secret in ("Петров", "ИВТб", "Орлов", "a@b.ru", "345-67", "stud000001"):
        assert secret not in out
    assert found[0]["quote"] == "Лекцию читал Петров П.П., группа ИВТб-1301-06-00"


def test_one_request_at_a_time(api, monkeypatch):
    now, most = 0, 0
    send = llm._send

    def slow(*a):
        nonlocal now, most
        now += 1
        most = max(most, now)
        time.sleep(0.03)
        try:
            return send(*a)
        finally:
            now -= 1
    monkeypatch.setattr(llm, "_send", slow)
    jobs = [threading.Thread(target=llm.questions, args=("Т", f"{NOTE} {i}")) for i in range(5)]
    [t.start() for t in jobs], [t.join() for t in jobs]
    assert most == 1 and len(api.sent) == 5 and llm.waiting() == 0


def test_tidy_drops_what_student_did_not_write():
    text = ("## Стек\n**Стек** — это структура данных, определение которой связано с принципом LIFO.\n- Хранит адреса возврата функций.\n"
            "- Глубина стека 1024 кадра. Глубина бывает 4096 кадров.\n- Изобретён Тьюрингом вместе с компилятором Фортрана.\n"
            "Подробнее на https://example.com\n\nОчередь работает по принципу FIFO.")
    out, dropped, lost = llm.verify(NOTE, text)
    assert "LIFO" in out and "1024" in out and "FIFO" in out and dropped == 3
    assert not any(x in out for x in ("4096", "Тьюринг", "example"))
    assert "лекция" not in lost and "петров" not in lost


def test_consent_tidy_apply_restore(student, api):
    mid = add(student)
    assert api.sent == []  # без согласия ничего не уходит
    assert student.post(f"/api/ai/materials/{mid}/tidy").status_code == 403
    student.post("/api/ai/consent", json={"ok": True})
    assert student.get("/api/me").json()["ai"] == "yes"
    api.answer = {"text": "## Стек\nСтек — это структура данных, работает по принципу LIFO. Стек хранит адреса возврата функций. "
                          "Глубина стека 1024 кадра.\n\nОчередь работает по принципу FIFO.",
                  "unclear": [{"quote": "Очередь работает иначе", "ask": "Чем именно?"}, {"quote": "Нет такого", "ask": "?"}]}
    r = student.post(f"/api/ai/materials/{mid}/tidy")
    assert r.status_code == 200, r.text
    assert len(r.json()["unclear"]) == 1 and student.get(f"/api/materials/{mid}").json()["body"] == NOTE
    student.post(f"/api/ai/materials/{mid}/apply", json={"body": r.json()["text"]})
    m = student.get(f"/api/materials/{mid}").json()
    assert m["body"].startswith("## Стек") and m["versions"] == 1
    student.post(f"/api/ai/materials/{mid}/restore")
    m = student.get(f"/api/materials/{mid}").json()
    assert m["body"] == NOTE and m["versions"] == 0


def test_questions_get_into_quiz(student, api):
    student.post("/api/ai/consent", json={"ok": True})
    mid = add(student)  # с согласием вопросы составляются сами
    q = student.post("/api/quiz", json={"material_id": mid}).json()["items"]
    assert GOOD["q"] in [x["q"] for x in q]
    assert student.post(f"/api/ai/materials/{mid}/questions").json() == {"count": 1}


def test_foreign_material_is_not_sent(student, api):
    mid = add(student)
    code = student.get(f"/api/materials/{mid}").json()["link"].split("m_")[1]
    room = student.get("/api/me").json()["room"]
    other = {"Authorization": "Bearer " + student.post("/api/login/demo", json={"room": room}).json()["token"]}
    student.post("/api/ai/consent", json={"ok": True}, headers=other)
    student.post(f"/api/shared/{code}", headers=other)
    assert student.get(f"/api/materials/{mid}", headers=other).status_code == 200
    for what in ("tidy", "questions", "apply", "restore"):
        assert student.post(f"/api/ai/materials/{mid}/{what}", json={"body": "x" * 50}, headers=other).status_code == 404
    assert api.sent == []


def test_directory_returns_only_known_records(student, api):
    student.post("/api/ai/consent", json={"ok": True})
    api.answer = {"help": [0, 0, 999, "1", True], "forms": [2], "faculties": [-1], "phone": "+7 000"}
    r = student.post("/api/ai/directory", json={"q": "где взять справку об учёбе"})
    assert r.json() == {"help": [0], "forms": [2], "faculties": []}
    api.answer = "не знаю"
    assert student.post("/api/ai/directory", json={"q": "где столовая"}).status_code == 503


def test_limits_and_refund(student, api, monkeypatch):
    student.post("/api/ai/consent", json={"ok": True})
    monkeypatch.setattr(config, "LLM_PER_USER", 1)
    api.answer = "сломано"
    assert student.post("/api/ai/directory", json={"q": "вопрос один"}).status_code == 503
    api.answer = {"help": [], "forms": [], "faculties": []}
    assert student.post("/api/ai/directory", json={"q": "вопрос один"}).status_code == 200  # неудача не считается
    assert student.post("/api/ai/directory", json={"q": "вопрос два"}).status_code == 429


def test_changing_service_asks_again(student, api, monkeypatch):
    student.post("/api/ai/consent", json={"ok": True})
    monkeypatch.setattr(config, "LLM_PROVIDER", "cloudru")
    assert student.get("/api/me").json()["ai"] == ""
    assert ai.consent({"ai": "no"}) == "no"


def test_old_database_gets_new_columns(tmp_path, monkeypatch):
    from app import db as base
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "old.db"))
    old = connect()
    old.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, space TEXT, max_id TEXT, account TEXT, name TEXT, role TEXT, grp TEXT, subgroup INTEGER, subs TEXT, created_at INTEGER)")
    old.execute("CREATE TABLE materials(id INTEGER PRIMARY KEY, owner_id INTEGER, code TEXT, subject TEXT, title TEXT, kind TEXT, body TEXT, ai_questions TEXT, created_at INTEGER)")
    old.close()
    base.init()
    new = connect()
    assert "ai" in {r["name"] for r in new.execute("PRAGMA table_info(users)")}
    assert "versions" in {r["name"] for r in new.execute("PRAGMA table_info(materials)")}
    new.close()
