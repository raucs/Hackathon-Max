"""Тестовые учётки для экспертов: student, teacher и admin.

Показать:         python scripts/test_accounts.py
Сменить пароли:   python scripts/test_accounts.py --new

Каждый, кто вошёл, получает свою комнату с вымышленными людьми. До настоящих групп оттуда не достать,
поэтому пароли простые: слово и три цифры, регистр не важен.
"""
import csv
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import auth  # noqa: E402

PEOPLE = {"student": "s101", "teacher": "t1", "admin": "a1"}
WORDS = "tiger panda zebra music pasta sunny magic berry fresh happy green robot rocket summer winter orange coffee garden".split()

rows = {r["login"]: r["password"] for r in auth.test_accounts()}
if set(rows) != set(PEOPLE) or "--new" in sys.argv[1:]:
    words = secrets.SystemRandom().sample(WORDS, len(PEOPLE))
    # без 0 и 1: на листке их путают с буквами
    rows = {login: word + "".join(secrets.choice("23456789") for _ in range(3)) for login, word in zip(PEOPLE, words)}
    auth.TEST_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(auth.TEST_CSV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["login", "password", "test"], *([k, rows[k], PEOPLE[k]] for k in PEOPLE)])
for login, title in (("student", "Студент"), ("teacher", "Преподаватель"), ("admin", "Администратор")):
    print(f"{title:14} логин {login:8} пароль {rows[login]}")
