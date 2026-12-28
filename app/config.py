"""Настройки из окружения и файла .env."""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_env = ROOT / ".env"
if _env.exists():
    for _line in _env.read_text(encoding="utf-8").splitlines():
        if "=" in _line and not _line.lstrip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip("\"'"))


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    return default if not raw else raw in ("1", "true", "yes", "on")


PORT = int(os.getenv("PORT") or 8000)
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")
DB_PATH = os.getenv("DB_PATH") or str(ROOT / "data" / "vyatguru.db")
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
BOT_NAME = os.getenv("BOT_NAME", "").lstrip("@")
DEMO_MODE = _flag("DEMO_MODE", True)
DEMO_CODE = os.getenv("DEMO_CODE", "")
GUEST_LOGIN = _flag("GUEST_LOGIN", True)  # вход в общую демо-комнату кнопкой, без логина и пароля
TEACHER_CODE = os.getenv("TEACHER_CODE", "")
ACCOUNTS_CSV = ROOT / (os.getenv("ACCOUNTS_CSV") or "accounts.csv")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "").strip().lower()
# juggl: лучи от центра с раскрытием веток; map: прежняя карта с кругами предметов
GRAPH_VIEW = os.getenv("GRAPH_VIEW", "").strip().lower() or "juggl"
LLM_URL = os.getenv("LLM_URL", "").rstrip("/")
LLM_KEY = os.getenv("LLM_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "").strip()
LLM_PER_USER = int(os.getenv("LLM_PER_USER") or 40)
LLM_DAILY = int(os.getenv("LLM_DAILY") or 600)
LLM_NOTES_DAILY = int(os.getenv("LLM_NOTES_DAILY") or 600)  # отдельный запас для конспектов по всем темам
VYATSU_LOGIN = os.getenv("VYATSU_LOGIN", "").strip()
VYATSU_PASSWORD = os.getenv("VYATSU_PASSWORD", "")
# Кто ведёт список чатов. По умолчанию владелец учётки из .env.
ADMIN_LOGINS = {x.strip().lower() for x in (os.getenv("ADMIN_LOGINS") or VYATSU_LOGIN).split(",") if x.strip()}
MAX_API_URL = (os.getenv("MAX_API_URL") or "https://platform-api2.max.ru").rstrip("/")
# адрес часто копируют из браузера вместе со страницей входа
MOODLE_URL = re.sub(r"(?:/+(?:login|my))?(?:/+(?:index|token)\.php)?/*$", "", os.getenv("MOODLE_URL", "").strip().split("?")[0])
MOODLE_TOKEN = os.getenv("MOODLE_TOKEN", "")
# За какой семестр брать темы: «осень 2023», «весна 2024» или «все». Пусто: все, а в журнал пишется пробный отбор первой осени.
MOODLE_TERM = os.getenv("MOODLE_TERM", "").strip().lower()
MOODLE_COURSES = {int(x) for x in re.findall(r"\d+", os.getenv("MOODLE_COURSES", ""))}  # эти курсы берём в любом случае
MOODLE_GROUP = (os.getenv("MOODLE_GROUP") or os.getenv("VYATSU_GROUP", "")).strip()
SCHEDULE_HOST = "https://old.vyatsu.ru"
