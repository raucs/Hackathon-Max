"""Граф знаний и тест без нейросети.

Связи. Из каждого материала берём понятия: существительные и пары «прилагательное + существительное»
в начальной форме. Вес понятия тем больше, чем чаще оно в материале и чем реже в остальных (TF-IDF).
Близость двух материалов считается косинусом, а общие понятия показываются как объяснение связи.

Вопросы. Определения («X — это Y», «Y называется X») превращаются в вопросы с вариантами,
остальные предложения с важными понятиями становятся вопросами с пропуском.
"""
import hashlib
import math
import random
import re
from collections import Counter
from functools import lru_cache

import pymorphy3

_morph = pymorphy3.MorphAnalyzer()
_WORD = re.compile(r"[А-Яа-яЁё]+(?:-[А-Яа-яЁё]+)*|[A-Za-z][A-Za-z+#]*")
# Длина и вложенность скобок ограничены намеренно: иначе файл из одних «[» разбирался бы минутами и держал весь сервер
_WIKI = re.compile(r"\[\[([^\[\]|#\n]{1,200})(?:#[^\[\]|\n]{0,200})?(?:\|([^\[\]\n]{1,200}))?\]\]")
# Слова, которые есть в любом конспекте и ничего не говорят о теме
STOP = set("""пример случай вид тип часть раз число значение вопрос ответ тема лекция конспект слайд страница рисунок
таблица глава раздел пункт способ метод подход образ основа помощь результат работа задача решение свойство понятие
определение название обозначение условие правило смысл роль цель место время год день человек студент преподаватель
автор книга курс предмет занятие материал слово буква знак форма формула величина количество множество группа ряд
порядок отношение соответствие качество сторона конец начало момент том который каждый данный другой такой весь
различный общий основной новый большой малый первый второй третий следующий последний должный возможный нужный
простой сложный важный также область объект элемент действие процесс состояние точка единица шаг ход этап
млн млрд тыс руб процент век январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь весна лето осень зима
друг рис табл см др пр the and for with from this that are""".split())
_FIXED = {"данные": "данные", "данных": "данные", "данным": "данные", "данными": "данные"}

_ROMAN = re.compile(r"[ivxlc]+")
LINK_MIN = 0.07
LINKS_PER_NODE = 5


@lru_cache(maxsize=60_000)
def _tag(word: str) -> tuple[str, str]:
    low = word.lower()
    if low in _FIXED:
        return "N", _FIXED[low]
    if re.match(r"[a-z]", low):
        return ("N", low) if len(low) > 1 else ("", low)
    p = _morph.parse(low)[0]
    pos = p.tag.POS
    if pos == "NOUN" and not {"Name", "Surn", "Patr"} & set(p.tag.grammemes) and len(p.normal_form) > 2:
        return "N", p.normal_form
    if pos == "ADJF":
        return "A", p.normal_form
    if pos == "PRTF":  # начальная форма причастия у словаря глагол: «вложенный» → «вложить»
        form = p.inflect({"sing", "masc", "nomn"})
        return "A", form.word if form else p.normal_form
    return "", p.normal_form


@lru_cache(maxsize=20_000)
def _genitive(word: str) -> bool:
    p = _morph.parse(word.lower())[0]
    return p.tag.POS == "NOUN" and p.tag.case == "gent"


@lru_cache(maxsize=20_000)
def _phrase(adj: str, noun: str) -> str:
    """Согласует прилагательное с существительным: «линейный» + «функция» даёт «линейная функция»."""
    n = next((x for x in _morph.parse(noun) if x.tag.POS == "NOUN" and x.normal_form == noun), None)
    a = next((x for x in _morph.parse(adj) if x.tag.POS in ("ADJF", "PRTF")), None)
    if n and a:
        want = {"plur"} if n.tag.number == "plur" else {"sing", n.tag.gender or "masc"}
        form = a.inflect(want | {"nomn"})
        if form:
            return f"{form.word} {noun}"
    return f"{adj} {noun}"


def clean(text: str) -> str:
    """Убирает разметку, оставляя предложения."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = _WIKI.sub(lambda m: m[2] or m[1], text)
    text = re.sub(r"!?\[([^\[\]]{0,500})\]\([^)\n]{0,500}\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[*_`]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", text)
    return re.sub(r"^[^\S\n]*(?:[-*+>•]|\d+[.)])[^\S\n]+", "", text, flags=re.M)


@lru_cache(maxsize=500)
def terms(title: str, text: str) -> dict[str, float]:
    """Понятия материала и сколько раз встретились. Слова из названия весят больше."""
    out: Counter = Counter()
    for source, weight in ((title, 3), (clean(text), 1)):
        for line in re.split(r"[\n.,;:!?()«»\"—–]+", source):
            prev = ("", "")
            for w in _WORD.findall(line):
                pos, lemma = _tag(w)
                if pos == "N" and lemma not in STOP and not _ROMAN.fullmatch(lemma):  # «XIII» и «млн» темы не связывают
                    out[lemma] += weight
                    if prev[0] == "A" and prev[1] not in STOP:
                        out[_phrase(prev[1], lemma)] += weight * 1.5
                    elif prev[0] == "N" and _genitive(w):  # «система счисления», «стек вызовов»
                        out[f"{prev[1]} {w.lower()}"] += weight * 1.5
                prev = (pos, lemma)
    return dict(out)


def wiki_links(text: str) -> set[str]:
    return {m[1].strip().split("/")[-1].lower() for m in _WIKI.finditer(text)}


def build_links(items: list[dict], marks: dict[tuple[int, int], int]) -> tuple[list[dict], list[dict]]:
    return build_graph(items, marks)[:2]


def build_graph(items: list[dict], marks: dict[tuple[int, int], int]) -> tuple[list[dict], list[dict], list[dict]]:
    """Связи материалов, общие понятия и связи предметов. items: id, title, body, у тем лекций ещё start_at. marks: решения студента, 1 связь подтверждена, -1 скрыта."""
    # тема, которую только что поставили, состоит из одного названия: ей хватает одного общего понятия
    bare = {m["id"] for m in items if not m["body"]}
    course: dict[str, list] = {}
    for m in items:
        at = m.get("ord") or m.get("start_at")
        if at:
            course.setdefault(m["subject"], []).append((at, m["id"]))
    chain = {tuple(sorted((x[1], y[1]))) for row in course.values() for x, y in zip(sorted(row), sorted(row)[1:])}
    bags = {m["id"]: terms(m["title"], m["body"]) for m in items}
    df = Counter(t for bag in bags.values() for t in bag)
    n = len(items)
    vec: dict[int, dict[str, float]] = {}
    for i, bag in bags.items():
        v = {t: (1 + math.log(c)) * math.log(1 + n / df[t]) for t, c in bag.items() if df[t] > 1}
        norm = math.sqrt(sum(((1 + math.log(c)) * math.log(1 + n / df[t])) ** 2 for t, c in bag.items())) or 1
        vec[i] = {t: x / norm for t, x in v.items()}
    by_title = {m["title"].strip().lower(): m["id"] for m in items}
    manual = {tuple(sorted((m["id"], by_title[t]))) for m in items for t in wiki_links(m["body"])
              if t in by_title and by_title[t] != m["id"]}

    found = []
    # сравниваем только пары с общими понятиями: при сотнях тем перебор всех пар слишком долгий
    who: dict[str, list[int]] = {}
    for i, v in vec.items():
        for t in v:
            who.setdefault(t, []).append(i)
    pairs = {(min(a, b), max(a, b)) for ids in who.values() for x, a in enumerate(ids) for b in ids[x + 1:]}
    for key in sorted(pairs | chain | manual | {k for k, v in marks.items() if v == 1 and k[0] in vec and k[1] in vec}):
        a, b = key
        small, large = sorted((vec[a], vec[b]), key=len)
        parts = {t: v * large[t] for t, v in small.items() if t in large}
        score = sum(parts.values())
        if score < LINK_MIN and key not in manual and marks.get(key) != 1 and key not in chain:
            continue
        why = _top(parts)
        if key in manual or marks.get(key) == 1:
            kind = "manual" if key in manual else "confirmed"
        elif score >= LINK_MIN and (len(why) > 1 or why and {a, b} & bare):
            kind = "auto"
        elif key in chain:
            kind, why = "course", []
        else:
            continue
        if marks.get(key) != -1:
            found.append({"a": key[0], "b": key[1], "kind": kind, "score": round(score, 3), "why": why})
    # у каждого материала оставляем самые сильные найденные связи, иначе граф превращается в клубок
    keep, used = [], Counter()
    for e in sorted(found, key=lambda e: (e["kind"] == "auto", -e["score"])):
        if e["kind"] != "auto" or min(used[e["a"]], used[e["b"]]) < LINKS_PER_NODE:
            keep.append(e)
            used[e["a"]] += 1
            used[e["b"]] += 1
    return keep, _concepts(bags, vec, df, n), _bridges(items, found)


def _bridges(items: list[dict], found: list[dict]) -> list[dict]:
    """Какие предметы перекликаются: сколько пар тем связано и какими понятиями."""
    subject = {m["id"]: m.get("subject", "") for m in items}
    words: dict[tuple[str, str], Counter] = {}
    count: Counter = Counter()
    for e in found:
        pair = tuple(sorted((subject[e["a"]], subject[e["b"]])))
        if pair[0] != pair[1]:
            count[pair] += 1
            words.setdefault(pair, Counter()).update(e["why"])
    return [{"a": a, "b": b, "count": c, "why": [w for w, _ in words[a, b].most_common(3)]} for (a, b), c in count.most_common()]


def _top(parts: dict[str, float], limit: int = 5) -> list[str]:
    out: list[str] = []
    seen: list[set[str]] = []
    for t in sorted(parts, key=lambda t: (-parts[t] * (1.3 if " " in t else 1), t)):
        lemmas = {_tag(w)[1] for w in t.split()}
        if not any(lemmas <= s or s <= lemmas for s in seen):  # «счисление» рядом с «система счисления» лишнее
            out.append(t)
            seen.append(lemmas)
        if len(out) == limit:
            break
    return out


def _concepts(bags, vec, df, n) -> list[dict]:
    """Понятия, которые соединяют несколько материалов, но не все сразу."""
    weight = {t: sum(v.get(t, 0) for v in vec.values()) for t, c in df.items() if 2 <= c <= max(3, n * 0.6)}
    names = _top(weight, max(6, min(24, n)))
    return [{"name": t, "materials": [i for i, bag in bags.items() if t in bag]} for t in names]


# ---------- вопросы ----------
_SENT = re.compile(r"(?<=[.!?])(?<!\sр\.)(?<!\sсв\.)(?<!\sим\.)\s+(?=[А-ЯЁA-Z«\"])|\n+")
_DEF = re.compile(r"^(?P<term>[А-ЯЁA-Z][^—–.:!?]{1,58}?(?:\s[—–]\s[А-ЯЁ][а-яё]+(?=\s+[—–-]\s))?)\s+[—–-]\s+(?:это\s+)?(?P<text>.{20,240}?)[.;]?$")
VAGUE = {"причина", "причины", "цель", "цели", "задача", "задачи", "итог", "итоги", "результат", "результаты", "значение", "последствие", "последствия",
         "особенность", "особенности", "основа", "основные", "пример", "примеры"}  # без уточнения «чего» вопрос о них не решить
_YEAR = re.compile(r"(?<![\d–—-])(1\d{3}|20[0-2]\d)(?=\s?(?:г\.|год))|^(1\d{3}|20[0-2]\d)(?=\s[—–-]\s)")
_CALLED = re.compile(r"^(?P<text>[А-ЯЁ].{15,200}?)\s+назыв(?:ается|аются|ают)\s+(?P<term>[^,.;:]{3,50})[.;]?$")


def sentences(text: str) -> list[str]:
    out = []
    for line in clean(text).split("\n"):
        if line.lstrip().startswith("#"):
            continue
        out += [" ".join(s.split()) for s in _SENT.split(line)]
    return [s for s in out if 25 <= len(s) <= 300]


# «…во главе с Д.», «…; в 1981 г.»: предложение разрезано на сокращении, вопрос по нему не понять
_CUT = re.compile(r"(\s[А-ЯЁ]\.|[;,]\s+в\s+\d{4}\s+г\.|[:?])$")


def _whole(text: str) -> bool:
    """Скобки и кавычки закрыты: иначе тире стояло внутри них и получился обрывок."""
    return text.count("(") == text.count(")") and text.count("«") == text.count("»")


def _named(word: str) -> bool:
    """Слово может стоять в именительном падеже. Глаголы и числа не проверяем."""
    forms = [p.tag for p in _morph.parse(word) if p.tag.POS in ("NOUN", "ADJF", "PRTF")]
    return not forms or any(t.case == "nomn" for t in forms)


def _nominative(term: str) -> str:
    """«называется стеком вызовов» даёт «стек вызовов»."""
    out = term.split()
    for i, w in enumerate(out):
        p = next((x for x in _morph.parse(w) if x.tag.case == "ablt"), None)
        form = p.inflect({"nomn"}) if p else None
        if not form:
            break
        out[i] = form.word
        if p.tag.POS == "NOUN":
            break
    return " ".join(out)


def _sound(term: str, body: str) -> bool:
    """Похоже на понятие и его смысл, а не на обрывок предложения с тире."""
    words = _WORD.findall(term)
    if not _whole(term) or not _whole(body) or words[0].lower() in VAGUE:
        return False
    if any(_morph.parse(w)[0].tag.POS in ("VERB", "PRTS", "INFN", "PRED") for w in words) or _morph.parse(words[0])[0].tag.POS in ("PREP", "CONJ", "PRCL"):
        return False
    first = _WORD.match(body)
    return _named(words[0]) and (not first or _named(first[0]))


@lru_cache(maxsize=500)
def definitions(text: str) -> tuple[tuple[str, str, str], ...]:
    out, seen = [], set()
    for s in sentences(text):
        m = _DEF.match(s) or _CALLED.match(s)
        if not m:
            continue
        term, body = m["term"].strip(" \""), m["text"].strip(" ,")
        if term[:1] == "«" and term[-1:] == "»" and term.count("«") == 1:
            term = term[1:-1]
        if m.re is _CALLED:
            term = _nominative(term)
        words = _WORD.findall(term)
        if not 1 <= len(words) <= 5 or not any(_tag(w)[0] == "N" for w in words) or term.lower() in seen:
            continue
        if term.split()[0].lower() in ("если", "это", "при", "для", "так", "то", "он", "она", "они", "пример"):
            continue
        if not _sound(term, body):
            continue
        seen.add(term.lower())
        out.append((term[0].upper() + term[1:], body[0].upper() + body[1:].rstrip(".;"), s))
    return tuple(out)


def _key(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:12]


def questions(material: dict, others: list[dict], rng: random.Random) -> list[dict]:
    """Вопросы по одному материалу. Неверные варианты берутся из него и из соседних."""
    own = definitions(material["body"])
    near = [d for m in others if m["subject"] == material["subject"] for d in definitions(m["body"])]
    far = [d for m in others if m["subject"] != material["subject"] for d in definitions(m["body"])]
    out = []
    for term, body, quote in own:
        wrong = _pick([[d for d in own if d[0] != term], near, far], term, rng)
        if len(wrong) < 3:
            continue
        if rng.random() < 0.5:
            q, right, bad = f"Что такое «{term}»?", body, [w[1] for w in wrong]
        else:
            q, right, bad = f"О чём речь: «{body}»?", term, [w[0] for w in wrong]
        out.append(_question(material, q, right, bad, quote, rng))
    out += _years(material, {q["quote"] for q in out}, rng)
    out += _cloze(material, others, {q["quote"] for q in out}, rng)
    return out


def _pick(shelves: list[list], term: str, rng: random.Random) -> list:
    """Неверные варианты: сначала из этой темы, потом из этого предмета и только потом из чужих."""
    out, names = [], {term.lower()}
    for shelf in shelves:
        for d in rng.sample(shelf, len(shelf)):
            if d[0].lower() not in names:
                names.add(d[0].lower())
                out.append(d)
            if len(out) == 3:
                return out
    return out


def _years(material: dict, used: set[str], rng: random.Random) -> list[dict]:
    """Вопросы на даты. Неверные годы берутся из той же темы, ближайшие к верному."""
    rows = [(s, _YEAR.findall(s)) for s in sentences(material["body"])]
    known = {int(a or b) for _, found in rows for a, b in found}
    out, taken = [], set()
    for s, found in rows:
        if len(found) != 1 or s in used or len(s) > 220 or _CUT.search(s) or not _whole(s) or len(re.findall(r"\d{4}", s)) != 1:
            continue
        year = int(found[0][0] or found[0][1])
        rest = [w for w in _WORD.findall(s) if len(w) > 3]
        wrong = sorted((y for y in known if y != year and abs(y - year) <= 60), key=lambda y: abs(y - year))[:5]
        if year in taken or len(rest) < 3 or len(wrong) < 3:
            continue
        taken.add(year)
        out.append(_question(material, "Какой год пропущен? " + s.replace(str(year), "_____"), str(year), [str(y) for y in rng.sample(wrong, 3)], s, rng))
    return out


def _shown(lemma: str) -> str:
    """Имена собственные в вариантах ответа с большой буквы."""
    return lemma[:1].upper() + lemma[1:] if {"Geox", "Orgn"} & set(_morph.parse(lemma)[0].tag.grammemes) else lemma


def _cloze(material: dict, others: list[dict], used: set[str], rng: random.Random) -> list[dict]:
    bag = terms(material["title"], material["body"])
    # одно слово кириллицей: латинский вариант среди русских сразу выдаёт ответ
    plain = re.compile(r"[а-яё-]+").fullmatch
    key = [t for t in sorted(bag, key=lambda t: (-bag[t], t)) if plain(t) and not _ROMAN.fullmatch(t)][:14]
    spare = [t for m in others for t in list(terms(m["title"], m["body"]))[:20] if plain(t) and t not in bag]
    out, taken = [], set()
    for s in sentences(material["body"]):
        if s in used or len(s) > 220 or len(s) < 45 or _CUT.search(s) or not _whole(s):
            continue
        if _morph.parse(s.split()[0])[0].tag.mood == "impr":  # «Приведите примеры…» это задание, а не факт
            continue
        hits = [(w, _tag(w)[1]) for w in _WORD.findall(s) if _tag(w)[0] == "N"]
        # имя посреди фразы пропускаем, если в вариантах оно вышло бы со строчной буквы
        word, lemma = next(((w, l) for w, l in hits if l in key and l not in taken and not (w[0].isupper() and s.find(w) > 0 and _shown(l)[0].islower())), ("", ""))
        inside = {l for _, l in hits}
        wrong = [t for t in key if t != lemma and t not in inside]
        rng.shuffle(wrong)
        extra = sorted(set(spare) - inside - {lemma})
        rng.shuffle(extra)
        wrong = (wrong + extra)[:3]
        if not word or len(wrong) < 3:
            continue
        taken.add(lemma)
        blank = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", "_____", s)
        out.append(_question(material, f"Какое слово пропущено (дано в начальной форме)? {blank}", _shown(lemma), [_shown(w) for w in wrong], s, rng))
    return out


def _question(material, text, right, wrong, quote, rng) -> dict:
    options = [right, *wrong]
    rng.shuffle(options)
    return {"material_id": material["id"], "key": _key(str(material["id"]), text), "q": text,
            "options": options, "right": options.index(right), "quote": quote}


def make_quiz(targets: list[dict], everything: list[dict], size: int = 6, seed: int | None = None) -> list[dict]:
    """По очереди берёт вопросы из каждого материала. targets стоят в порядке важности."""
    rng = random.Random(seed)
    piles = []
    for m in targets:
        same = [x for x in everything if x["id"] != m["id"] and x["subject"] == m["subject"]]
        rest = [x for x in everything if x["id"] != m["id"] and x["subject"] != m["subject"]]
        pile = questions(m, same + rest, rng)
        defs = [q for q in pile if not q["q"].startswith("Какое слово")]
        cloze = [q for q in pile if q["q"].startswith("Какое слово")]
        years = [q for q in defs if q["q"].startswith("Какой год")]
        defs = [q for q in defs if q not in years]
        rng.shuffle(defs)
        rng.shuffle(cloze)
        rng.shuffle(years)
        for q in m.get("ai_questions", []):
            defs.insert(0, _question(m, q["q"], q["right"], list(q["wrong"]), q["quote"], rng))
        piles.append(defs[:4] + years[:3] + defs[4:] + cloze + years[3:])  # разные виды вопросов вперемешку: одни даты скучны
    out = []
    while len(out) < size and any(piles):
        for pile in piles:
            if pile and len(out) < size:
                out.append(pile.pop(0))
    return out


def level(results: list[int]) -> str:
    """Оценка темы по последним ответам, свежие важнее. Пустая строка: ещё не проверяли."""
    if not results:
        return ""
    last = results[-8:]
    weights = [0.75 ** (len(last) - 1 - i) for i in range(len(last))]
    share = sum(w * r for w, r in zip(weights, last)) / sum(weights)
    return "gap" if share < 0.6 else "ok" if share < 0.85 or len(last) < 3 else "strong"
