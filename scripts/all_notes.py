"""Конспекты нейросетью по всем пустым темам семестра MOODLE_TERM на графе владельца учётки Moodle.

python scripts/all_notes.py                  включить, дальше работает само приложение
python scripts/all_notes.py --only-lectures  то же, но темы без файла лекции оставить пустыми
python scripts/all_notes.py --status         сколько готово
python scripts/all_notes.py --stop           остановить, готовое останется
python scripts/all_notes.py --retry          ещё раз взяться за темы, которые не вышли
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import autonotes, llm  # noqa: E402
from app.db import connect, init  # noqa: E402

ARGS = set(sys.argv[1:])
if ARGS - {"--only-lectures", "--status", "--stop", "--retry"}:
    sys.exit(__doc__)
init()
autonotes.init()
db = connect()
if "--stop" in ARGS:
    autonotes.save(db, on=False, text="Остановлено командой")
elif "--status" not in ARGS:
    if not llm.enabled():
        sys.exit("Нейросеть не подключена: в .env нет LLM_KEY")
    if not autonotes.term():
        sys.exit("Не указан семестр: впишите MOODLE_TERM в .env, например «осень 2022», и перезапустите приложение")
    if "--retry" in ARGS:
        db.execute("DELETE FROM auto_notes WHERE kind=''")
    autonotes.save(db, on=True, titles="--only-lectures" not in ARGS, text="Включено, начинаем")
    print(f"Включено. Тексты лекций уходят в {llm.label()}.")
r = autonotes.report(db)
print(f"Семестр: {r['term'] or 'не указан'}. Состояние: {r['text']}")
print(f"Тем: {r['total']}. Готово по лекциям: {r['lecture']}, черновиков по названию: {r['title']}, написано людьми: {r['people']}."
      f" Осталось: {r['left']}, не вышло: {len(r['failed'])}. Запросов за сутки: {r['used']}")
if r["left"]:
    print(f"Осталось запросов к модели: от {r['left']} до {r['left'] * llm.MAX_PARTS}")
elif not r["total"]:
    print("Тем за этот семестр на графе нет. Проверьте MOODLE_TERM и строки moodle в журнале." if r["owner"] else "Владелец учётки Moodle ещё не входил в приложение.")
for x in r["failed"]:
    print("  не вышло:", x)
