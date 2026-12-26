"""Личный код преподавателя: python scripts/teacher_code.py "Иванова А.И."

Код подходит только к этой фамилии. Имя пишите так, как оно стоит в расписании.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import auth, config, univer  # noqa: E402

name = " ".join(sys.argv[1:])
if not config.TEACHER_CODE:
    sys.exit("Сначала задайте TEACHER_CODE в .env")
if not univer.valid_name(name):
    sys.exit('Нужны фамилия и инициалы, например: python scripts/teacher_code.py "Иванова А.И."')
print(univer.initials(name), auth.teacher_code(name))
