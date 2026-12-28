import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, space TEXT NOT NULL DEFAULT 'real', max_id TEXT UNIQUE, account TEXT UNIQUE,
  name TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'student' CHECK(role IN ('student','teacher')),
  grp TEXT NOT NULL DEFAULT '', subgroup INTEGER NOT NULL DEFAULT 0,
  subs TEXT NOT NULL DEFAULT '{}', created_at INTEGER NOT NULL,
  person TEXT NOT NULL DEFAULT '', ai TEXT NOT NULL DEFAULT '');  -- ai: какому сервису разрешил отправку или 'no'; person: в демо номер из эмулятора, у преподавателя имя как в расписании
CREATE INDEX IF NOT EXISTS users_space ON users(space);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS materials(
  id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  code TEXT NOT NULL UNIQUE, subject TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL,
  body TEXT NOT NULL, ai_questions TEXT NOT NULL DEFAULT '[]', created_at INTEGER NOT NULL,
  versions TEXT NOT NULL DEFAULT '[]');  -- прежние тексты, чтобы вернуть своё после правки
-- Счётчик запросов к нейросети. Без внешнего ключа: удаление профиля не должно обнулять общий лимит
CREATE TABLE IF NOT EXISTS ai_use(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, demo INTEGER NOT NULL, at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ai_use_at ON ai_use(at);
-- Кому материал открыт. Владелец тоже здесь, поэтому граф собирается одним запросом.
CREATE TABLE IF NOT EXISTS shelf(
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  material_id INTEGER NOT NULL REFERENCES materials ON DELETE CASCADE,
  added_at INTEGER NOT NULL, PRIMARY KEY(user_id, material_id));
CREATE INDEX IF NOT EXISTS shelf_material ON shelf(material_id);
CREATE TABLE IF NOT EXISTS link_marks(
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  a INTEGER NOT NULL REFERENCES materials ON DELETE CASCADE,
  b INTEGER NOT NULL REFERENCES materials ON DELETE CASCADE,
  mark INTEGER NOT NULL, PRIMARY KEY(user_id, a, b));
CREATE TABLE IF NOT EXISTS quizzes(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  items TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS answers(
  quiz_id INTEGER NOT NULL REFERENCES quizzes ON DELETE CASCADE, n INTEGER NOT NULL,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  material_id INTEGER NOT NULL REFERENCES materials ON DELETE CASCADE,
  ok INTEGER NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(quiz_id, n));
CREATE INDEX IF NOT EXISTS answers_user ON answers(user_id, material_id);
-- grps (добавляется ниже): ',ИВТб-1301-06-00,ИВТб-1302-06-00,', когда приём общий для нескольких групп. В grp тогда первая из них
CREATE TABLE IF NOT EXISTS receptions(
  id INTEGER PRIMARY KEY, space TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
  host_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, by_teacher INTEGER NOT NULL,
  grp TEXT NOT NULL, subgroup INTEGER NOT NULL DEFAULT 0, teacher TEXT NOT NULL, subject TEXT NOT NULL,
  room TEXT NOT NULL, until_at INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'signup'
    CHECK(state IN ('signup','closed','live','done')),
  secret TEXT NOT NULL, commitment TEXT NOT NULL, number TEXT, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS receptions_grp ON receptions(space, grp);
-- pos: место в очереди, ticket: случайный номер записи. ticket и secret, commitment, number у приёма остались от прежнего жребия и не читаются
CREATE TABLE IF NOT EXISTS entries(
  id INTEGER PRIMARY KEY, reception_id INTEGER NOT NULL REFERENCES receptions ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, name TEXT NOT NULL, work TEXT NOT NULL DEFAULT '',
  ticket TEXT NOT NULL, prio INTEGER NOT NULL DEFAULT 0, late INTEGER NOT NULL DEFAULT 0, pos INTEGER,
  drawn_pos INTEGER, state TEXT NOT NULL DEFAULT 'waiting' CHECK(state IN ('waiting','now','done')),
  done_at INTEGER, UNIQUE(reception_id, user_id));
-- Темы пар. body (добавляется ниже): лекция, которую приложил преподаватель. Копия темы у каждого своя, строка в topic_copies остаётся и после удаления копии
CREATE TABLE IF NOT EXISTS topics(
  id INTEGER PRIMARY KEY, space TEXT NOT NULL, grp TEXT NOT NULL, day TEXT NOT NULL, start TEXT NOT NULL,
  subject TEXT NOT NULL, sub INTEGER NOT NULL DEFAULT 0, title TEXT NOT NULL,
  source TEXT NOT NULL CHECK(source IN ('teacher','moodle')), start_at INTEGER NOT NULL, end_at INTEGER NOT NULL,
  UNIQUE(space, grp, day, start, subject, sub));
-- kind (добавляется ниже): пусто у лекции и у темы преподавателя, practice или lab у темы, вставшей на пару сама: на граф она не идёт.
-- notice: номер объявления с файлом лекции. topic_off: преподаватель убрал тему, сама она на эту пару не вернётся
CREATE TABLE IF NOT EXISTS topic_off(
  space TEXT NOT NULL, grp TEXT NOT NULL, day TEXT NOT NULL, start TEXT NOT NULL, subject TEXT NOT NULL, sub INTEGER NOT NULL,
  PRIMARY KEY(space, grp, day, start, subject, sub));
CREATE TABLE IF NOT EXISTS topic_copies(
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  topic_id INTEGER NOT NULL REFERENCES topics ON DELETE CASCADE,
  material_id INTEGER REFERENCES materials ON DELETE SET NULL, PRIMARY KEY(user_id, topic_id));
CREATE INDEX IF NOT EXISTS topic_copies_material ON topic_copies(material_id);
-- Темы всех курсов Moodle за время учёбы. wide=1: предмет есть в расписании, тему видит вся группа,
-- остальные курсы видит только владелец учётки, с которой они прочитаны
CREATE TABLE IF NOT EXISTS moodle_topics(
  id INTEGER PRIMARY KEY, grp TEXT NOT NULL, course_id INTEGER NOT NULL, item TEXT NOT NULL,
  subject TEXT NOT NULL, title TEXT NOT NULL, term TEXT NOT NULL, ord INTEGER NOT NULL,
  wide INTEGER NOT NULL, UNIQUE(grp, course_id, item));
CREATE TABLE IF NOT EXISTS moodle_copies(
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  topic_id INTEGER NOT NULL REFERENCES moodle_topics ON DELETE CASCADE,
  material_id INTEGER REFERENCES materials ON DELETE SET NULL, PRIMARY KEY(user_id, topic_id));
CREATE INDEX IF NOT EXISTS moodle_copies_material ON moodle_copies(material_id);
-- Объявления преподавателя. to_person: одному студенту, 'user:5' или номер из эмулятора
CREATE TABLE IF NOT EXISTS notices(
  id INTEGER PRIMARY KEY, space TEXT NOT NULL, author_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  author TEXT NOT NULL, grp TEXT NOT NULL, subgroup INTEGER NOT NULL DEFAULT 0, to_person TEXT NOT NULL DEFAULT '',
  to_name TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS notices_grp ON notices(space, grp, created_at);
CREATE TABLE IF NOT EXISTS notice_files(
  id INTEGER PRIMARY KEY, notice_id INTEGER NOT NULL REFERENCES notices ON DELETE CASCADE,
  code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, size INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS notice_files_notice ON notice_files(notice_id);
CREATE TABLE IF NOT EXISTS notice_reads(
  notice_id INTEGER NOT NULL REFERENCES notices ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, PRIMARY KEY(notice_id, user_id));
CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, value TEXT NOT NULL, at INTEGER NOT NULL);
"""


def connect() -> sqlite3.Connection:
    db = sqlite3.connect(config.DB_PATH, isolation_level=None, check_same_thread=False, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init() -> None:
    Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    db = connect()
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    for table, column, default in (("receptions", "grps", ""), ("sessions", "device", ""), ("sessions", "via", ""), ("users", "person", ""), ("users", "ai", ""), ("materials", "versions", "[]"), ("topics", "body", ""), ("topics", "kind", ""), ("topics", "notice", "")):  # старая база
        if column not in {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")
    if "start_at" not in {r["name"] for r in db.execute("PRAGMA table_info(receptions)")}:
        db.execute("ALTER TABLE receptions ADD COLUMN start_at INTEGER NOT NULL DEFAULT 0")  # 0: начали сразу, как открыли
    db.close()


def get_db():
    db = connect()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def tx(db: sqlite3.Connection):
    """Пишущая транзакция. IMMEDIATE сразу берёт блокировку, поэтому проверка и запись неделимы."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def prepared(db: sqlite3.Connection, space: str, table: str) -> int:
    """Последний номер строки, с которой комната открылась. Всё, что больше, добавили гости."""
    row = db.execute("SELECT value FROM cache WHERE key=?", ("prepared:" + space,)).fetchone()
    return json.loads(row["value"]).get(table, 0) if row else 0
