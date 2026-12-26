"""Ссылки на чаты групп с сервера.

Один чат:   python scripts/chat.py https://max.ru/join/... [ИВТб-1301-06-00]
Список:     python scripts/chat.py - < chats.csv     (строки «группа;ссылка;подгруппа;название»)

Группу можно не писать, тогда берётся VYATSU_GROUP. Список лежит в базе, в git его не кладите.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import chats, db  # noqa: E402

if len(sys.argv) < 2:
    sys.exit(__doc__)
db.init()
chats.init()
base = db.connect()
if sys.argv[1] == "-":
    text = sys.stdin.read()
else:
    group = " ".join(sys.argv[2:]) or os.getenv("VYATSU_GROUP", "")
    if not group:
        sys.exit("Напишите группу после ссылки: VYATSU_GROUP не задана")
    text = f"{group};{sys.argv[1]}"
result = chats.load(base, "real", text)
print("Сохранено чатов:", result["added"])
sys.exit("\n".join(result["errors"]) or None)
