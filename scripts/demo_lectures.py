"""Конспекты по лекциям Moodle в демо. Сначала их делает scripts/all_notes.py, в демо готовое появляется само.

python scripts/demo_lectures.py           снова связать после --off
python scripts/demo_lectures.py --status  что готово, по предметам
python scripts/demo_lectures.py --off     убрать из демо
"""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import autonotes  # noqa: E402
from app.db import connect, init  # noqa: E402

ARGS = set(sys.argv[1:])
if ARGS - {"--status", "--off"}:
    sys.exit(__doc__)
init()
autonotes.init()
db = connect()
if "--off" in ARGS:
    print(f"Убрано копий из демо: {autonotes.unshare(db)}")
elif "--status" not in ARGS:
    autonotes.save(db, demo=True)
    print(f"Включено. Добавлено копий тем, кто уже в демо: {autonotes.share_all(db)}")
ready = autonotes.lectures(db)
print(f"Семестр: {autonotes.term() or 'не указан, впишите MOODLE_TERM в .env и перезапустите'}. В демо: {'да' if autonotes.in_demo(db) else 'нет'}. Готово конспектов по лекциям: {len(ready)}")
for subject, n in Counter(x[0] for x in ready).items():
    print(f"  {subject}: {n}")
