"""Тестовые учётки для экспертов: student, starosta, teacher и admin.

Показать:         python scripts/test_accounts.py     (недостающие добавит, выданные пароли не тронет)
Сменить пароли:   python scripts/test_accounts.py --new
Отключить вход:   python scripts/test_accounts.py --off     (кто уже вошёл, тоже выйдет, демо-комнаты сотрутся)

Каждый, кто вошёл, получает свою комнату с вымышленными людьми. До настоящих групп оттуда не достать,
поэтому пароли простые: слово и три цифры, регистр не важен.
"""
import csv
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import auth, db, demo, univer  # noqa: E402

TITLES = {"student": "Студент", "starosta": "Староста", "teacher": "Преподаватель", "admin": "Администратор"}
WORDS = "tiger panda zebra music pasta sunny magic berry fresh happy green robot rocket summer winter orange coffee garden".split()


def people() -> dict[str, str]:
    """Логин и человек из emulator.sql. Старосту узнаём по его пометке там же."""
    univer.init()
    found = {"student": demo.STUDENT, "teacher": demo.TEACHER, "admin": "a1"}
    elder = next((s["id"] for s in univer.students(demo.GROUP) if s.get("elder")), None)
    return found | ({"starosta": elder} if elder else {})


def update(new: bool = False) -> dict[str, str]:
    who = people()
    rows = {} if new else {r["login"]: r["password"] for r in auth.test_accounts() if r["login"] in who}
    free = [w for w in WORDS if not any(p.startswith(w) for p in rows.values())]
    for login in who:
        if login not in rows:
            word = free.pop(secrets.randbelow(len(free)))
            rows[login] = word + "".join(secrets.choice("23456789") for _ in range(3))  # без 0 и 1: на листке их путают с буквами
    auth.TEST_CSV.parent.mkdir(parents=True, exist_ok=True)
    fresh = auth.TEST_CSV.with_suffix(".new")
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["login", "password", "test"], *([k, rows[k], who[k]] for k in who)])
    os.replace(fresh, auth.TEST_CSV)
    return rows


def switch_off() -> None:
    auth.TEST_CSV.unlink(missing_ok=True)
    db.init()
    base = db.connect()
    base.execute("DELETE FROM users WHERE space<>'real'")  # в комнатах только вымышленные люди
    base.close()


if __name__ == "__main__":
    if "--off" in sys.argv[1:]:
        switch_off()
        sys.exit("Тестовый вход отключён, демо-комнаты стёрты. Включить снова с новыми паролями: та же команда без --off")
    ready = update("--new" in sys.argv[1:])
    for login, title in TITLES.items():
        if login in ready:
            print(f"{title:14} логин {login:9} пароль {ready[login]}")
