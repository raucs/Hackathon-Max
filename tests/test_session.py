"""Вход в cookie, которую не видят скрипты, и защита от запросов с чужих сайтов."""
import pytest
from fastapi.testclient import TestClient

from app import main
from tests.test_api import c, demo, fresh_limits  # noqa: F401

A, B = {"X-Tab": "aaaaaaaa"}, {"X-Tab": "bbbbbbbb"}


@pytest.fixture
def web(c):
    return TestClient(main.app, base_url="https://testserver")


def enter(web, tab, **who):
    token = web.post("/api/login/demo", json={"code": "demo-1", **who}, headers=tab).json()["token"]
    assert not web.post("/api/session", json={"token": token}, headers=tab).json()["cookie"]  # ещё не знаем, приняли ли её
    assert web.post("/api/session", json={"token": token}, headers=tab).json()["cookie"]
    return token


def me(web, tab):
    return web.get("/api/me", headers=tab)


def test_cookie_login_and_tabs(web):
    enter(web, A)
    r = web.post("/api/session", json={}, headers=A)
    assert all(x in r.headers["set-cookie"] for x in ("__Host-vyatguru", "HttpOnly", "Secure", "SameSite=None", "Path=/")) and r.json()["user"]
    first = me(web, A).json()
    # новая вкладка открывается с тем же входом, а смена человека в ней не трогает первую
    assert web.post("/api/session", json={}, headers=B).json()["user"]
    enter(web, B, room=first["room"], person="t1")
    assert me(web, B).json()["role"] == "teacher" and me(web, A).json()["id"] == first["id"]
    assert web.post("/api/logout", json={}, headers=B).status_code == 200
    assert me(web, A).status_code == 200 and me(web, A).json()["id"] == first["id"]
    web.post("/api/logout", json={}, headers=A)
    assert me(web, A).status_code == 401 and not web.post("/api/session", json={}, headers=A).json()["user"]


def test_foreign_site_cannot_write(web):
    enter(web, A)
    for evil in ({"Origin": "https://evil.ru"}, {"Sec-Fetch-Site": "cross-site"}, {"Origin": "null"}):
        assert web.post("/api/logout", json={}, headers={**A, **evil}).status_code == 403
        assert web.delete("/api/me", headers={**A, **evil}).status_code == 403
    assert web.patch("/api/me", json={"subgroup": 2}, headers={**A, "Origin": "https://testserver", "Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_old_header_still_works_and_bad_token_does_not(c, web):
    old = demo(c)
    assert web.get("/api/me", headers=old).status_code == 200  # телефоны, вошедшие до обновления
    assert web.post("/api/session", json={"token": "x" * 40}).status_code == 401
    assert web.post("/api/session", json={}).json() == {"cookie": False, "user": False}


def test_closed_tabs_do_not_pile_up(web):
    token = enter(web, A)
    for i in range(20):
        web.post("/api/session", json={"token": token}, headers={"X-Tab": f"{i:08x}"})
    assert len(web.cookies) <= 8
