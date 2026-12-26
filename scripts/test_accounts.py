"""Тестовые учётки: python scripts/test_accounts.py

Создаёт преподавателя, администратора и студента с новыми случайными паролями и один раз показывает пароли.
Все трое попадают в отдельную тестовую комнату с вымышленными людьми и до настоящих групп не дотягиваются.
Повторный запуск меняет пароли.
"""
import csv
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import auth, univer  # noqa: E402

rows = [("test-teacher", "t1"), ("test-admin", "a1"), ("test-student", "s101")]
univer.init()
auth.TEST_CSV.parent.mkdir(parents=True, exist_ok=True)
with open(os.open(auth.TEST_CSV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", newline="") as f:
    out = csv.writer(f)
    out.writerow(["login", "password", "test"])
    for login, pid in rows:
        password = "-".join(secrets.token_hex(2) for _ in range(3))
        out.writerow([login, password, pid])
        print(f"{login:14} {password:16} {univer.person(pid)['name']}")
