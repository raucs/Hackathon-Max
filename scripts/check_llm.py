"""Проверка качества нейросети на шести конспектах и вопросах к справочнику.

Запуск там, где в .env есть ключ: python scripts/check_llm.py
Тратит 18 запросов из бесплатного пакета. Свои конспекты: python scripts/check_llm.py папка
Печатает, какая доля вопросов прошла проверку цитатой, сколько лишнего добавила модель, и сами ответы для чтения глазами.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import llm  # noqa: E402

# вопрос студента и начало названия записи, которая обязана найтись; пусто: в справочнике ответа нет
ASK = [("где взять бумажку что я учусь, для работы мамы", "Справка, что я учусь"), ("пришла повестка что делать", "Справка для военкомата"),
       ("посеял студак", "Потерял студенческий"), ("не успеваю закрыть сессию, болел", "Не могу сдать сессию"),
       ("не могу зайти в мудл", "Забыл логин"), ("посоветуй рецепт борща", "")]


def main() -> None:
    if not llm.enabled():
        sys.exit("Нейросеть не настроена: впишите LLM_KEY в .env")
    print("Сервис:", llm.label())
    try:
        print("Модели по порядку:", ", ".join(llm.models()))
    except Exception as e:
        sys.exit(f"Сервис не принял ключ или недоступен: {type(e).__name__} {getattr(getattr(e, 'response', None), 'status_code', '')}")
    asked = passed = failed = removed = hits = 0
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "scripts" / "notes"
    notes = sorted(folder.glob("*.md"))
    for f in notes:
        title, body = f.read_text(encoding="utf-8").strip().split("\n", 1)
        print(f"\n{'=' * 70}\n{title}")
        start = time.time()
        try:
            raw = llm.raw_questions(title, body)
            good = llm.checked(raw, body)
            asked, passed = asked + len(raw), passed + len(good)
            print(f"Вопросы: {len(good)} из {len(raw)} прошли проверку, {time.time() - start:.0f} с")
            for x in raw:
                ok = "+" if any(g["q"] == str(x.get("q", "")).strip() for g in good) else "ВЫБРОШЕН"
                print(f"  {ok} {x.get('q')}\n      верно: {x.get('right')}\n      неверно: {x.get('wrong')}\n      цитата: {x.get('quote')}")
        except llm.Trouble as e:
            failed += 1
            print("Вопросы: не вышло.", e)
        start = time.time()
        try:
            t = llm.tidy(title, body)
            removed += t["dropped"]
            print(f"Конспект: убрано чужих предложений {t['dropped']}, могло потеряться: {', '.join(t['lost']) or 'ничего'}, {time.time() - start:.0f} с\n")
            print(t["text"], "\n\nЧто уточнить:", *(f"\n  - {x['ask']} («{x['quote']}»)" for x in t["unclear"]))
        except llm.Trouble as e:
            failed += 1
            print("Конспект: не вышло.", e)
    print(f"\n{'=' * 70}\nСправочник")
    directory = json.loads((ROOT / "app" / "directory.json").read_text(encoding="utf-8"))
    for q, want in ASK:
        try:
            r = llm.find(q, directory)
        except llm.Trouble as e:
            failed += 1
            print(f"  ОШИБКА {q}: {e}")
            continue
        names = [directory["help"][i]["q"] for i in r["help"]]
        ok = any(n.startswith(want) for n in names) if want else not any(r.values())
        hits += ok
        print(f"  {'+' if ok else 'МИМО'} {q}: {names}, бланков {len(r['forms'])}")
    print(f"\nИТОГ. Вопросов прошло проверку: {passed} из {asked}. Чужих предложений убрано: {removed}."
          f" Справочник: {hits} из {len(ASK)}. Запросов с ошибкой: {failed} из {len(notes) * 2 + len(ASK)}.")


if __name__ == "__main__":
    main()
