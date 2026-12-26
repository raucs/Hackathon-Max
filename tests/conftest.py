import os
import tempfile

os.environ.update(DB_PATH=os.path.join(tempfile.mkdtemp(), "test.db"), BOT_TOKEN="test-token", BOT_NAME="",
                  DEMO_MODE="true", TEACHER_CODE="teach-1", DEMO_CODE="demo-1", VYATSU_LOGIN="stud000001", VYATSU_PASSWORD="local-test",
                  VYATSU_NAME="Тест Тестов", VYATSU_GROUP="ИВТб-1301-06-00", VYATSU_SUBGROUP="1",
                  ACCOUNTS_CSV="/nonexistent.csv", MOODLE_URL="",  LLM_URL="", LLM_MODEL="")

from app import places, split  # noqa: E402

split.warm = lambda groups: None  # не ходим за расписанием всего семестра при каждом запуске
places.warm = lambda: None
