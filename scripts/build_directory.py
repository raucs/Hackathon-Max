"""Собирает app/directory.json с официальных страниц ВятГУ. Запуск: python scripts/build_directory.py

Имена руководителей вписаны вручную со страницы «Структура» (HEADS): меняются они чаще телефонов, проверяйте при каждом запуске.
Раздел help написан вручную по тем же страницам, у каждой записи есть источник.
"""
import html
import json
import re
from datetime import date
from pathlib import Path

import httpx

SITE = "https://old.vyatsu.ru"
CONTACTS = SITE + "/studentu-1/pervokursniku/adresa-i-telefonyi-uchebnyih-korpusov-fakul-tetov.html"
OKR = SITE + "/sotrudniku/otdel/otdel-koordinatsii-rabotyi-so-studentami-1"
FORMS = OKR + "/blanki-dokumentov-2.html"
OKR_CONTACTS = OKR + "/kontaktyi-i-grafik-rabotyi-vzf.html"
STUDENT = SITE + "/internet-gazeta/nashi-novosti/ya-student.html"
INFO = SITE + "/internet-gazeta/vnimanie-vazhnaya-uchebnaya-informatsiya-dlya-stud.html"
GRANTS = SITE + "/studentu-1/stipendial-noe-obespechenie-i-material-naya-podder.html"
FAQ = SITE + "/studentu-1/pervokursniku/faq-dlya-pervokursnikov.html"
RESTORE = SITE + "/uploads/file/1909/instrukciya_po_polucheniyu_ili_vosstanovleniyu_uchetnoy_zapisi_dlya_dostupa_v_eios.pdf"
CABINET = "https://new.vyatsu.ru/account/doc_creator/templates/"
PHONES = SITE + "/contacts"

HELP = [
    {"q": "Справка, что я учусь в ВятГУ", "where": "Личный кабинет, раздел «Документы»",
     "how": "Подайте заявление на справку. Там же написано, когда и где её забрать. Справки оформляет отдел координации "
            "работы со студентами (ОКР).", "form": "справки по месту требования",
     "phones": ["(8332) 74-25-91", "(8332) 74-26-59"], "source": STUDENT},
    {"q": "Справка об оценках и пройденных предметах", "where": "Личный кабинет, раздел «Документы»",
     "how": "Нужна справка о периоде обучения, она выдаётся по заявлению.", "form": "справки о периоде обучения",
     "phones": ["(8332) 74-26-57"], "source": STUDENT},
    {"q": "Справка для военкомата, отсрочка", "where": "Мобилизационный отдел, Московская, 36, каб. 1-330",
     "how": "По вопросам воинского учёта и отсрочки обращаются сюда, а не в деканат.", "form": "",
     "phones": ["(8332) 742-891"], "source": INFO},
    {"q": "Академический отпуск", "where": "Деканат или дирекция",
     "how": "Отпуск дают по медицинским показаниям, семейным и иным обстоятельствам. Решает комиссия, "
            "поэтому сначала уточните в деканате, какие документы приложить.", "form": "академического отпуска",
     "phones": ["(8332) 74-26-57"], "source": STUDENT},
    {"q": "Потерял студенческий или зачётку", "where": "Деканат",
     "how": "Обратитесь в деканат и напишите заявление на дубликат.", "form": "дубликата студенческого",
     "phones": [], "source": FAQ},
    {"q": "Социальная стипендия", "where": "Деканат",
     "how": "Принесите в деканат справку из органа соцзащиты о назначенной государственной социальной помощи. "
            "Стипендию назначают с даты регистрации справки.", "form": "",
     "phones": ["(8332) 64-19-62", "(8332) 742-808"], "source": GRANTS},
    {"q": "Повышенная академическая стипендия", "where": "Деканат",
     "how": "Условия описаны в Положении о стипендиальном обеспечении на странице источника.",
     "form": "повышенной государственной академической", "phones": ["(8332) 742-808"], "source": GRANTS},
    {"q": "Материальная помощь", "where": "Деканат",
     "how": "Возьмите бланк и уточните в деканате, какие документы подтвердят основание.",
     "form": "материальной помощи", "phones": ["(8332) 742-808"], "source": FORMS},
    {"q": "Перевод на бюджет", "where": "Своя кафедра и деканат",
     "how": "Нужны вакантное бюджетное место, отсутствие долгов и вовремя оплаченное обучение.",
     "form": "вакантное бюджетное", "phones": ["(8332) 74-26-57"], "source": STUDENT},
    {"q": "Перевод в другую группу или на другую программу", "where": "Деканат",
     "how": "Есть отдельные бланки: в другую группу и на иную форму или программу обучения.",
     "form": "переводе", "phones": ["(8332) 74-26-57"], "source": FORMS},
    {"q": "Не могу сдать сессию вовремя", "where": "Деканат",
     "how": "При уважительной причине просят индивидуальный срок промежуточной аттестации. Если долг уже есть, "
            "факультет составляет индивидуальный график (ИГППА) и присылает его на почту.",
     "form": "переносе сроков сесс", "phones": [], "source": STUDENT},
    {"q": "Вопрос по расписанию занятий или сессии", "where": "Отдел организации учебного процесса, Московская, 36, каб. 307",
     "how": "Сюда же обращаются с вопросами об экзаменах в расписании.", "form": "",
     "phones": ["(8332) 742-850", "(8332) 742-849"], "source": INFO},
    {"q": "Забыл логин или пароль от кабинета и Moodle", "where": "new.vyatsu.ru/auth/restore",
     "how": "Восстановите учётную запись на сайте. Нужны данные документа и почта, указанная при поступлении.",
     "form": "", "phones": [], "url": "https://new.vyatsu.ru/auth/restore", "source": RESTORE},
    {"q": "Общежитие", "where": "Студгородок, Ломоносова, 16а, корп. 1",
     "how": "Вопросы по поселению и проживанию.", "form": "", "phones": ["(8332) 53-09-46"], "source": INFO},
    {"q": "Профком студентов", "where": "Московская, 36, каб. 403", "how": "Поддержка и защита прав студентов.",
     "form": "", "phones": ["(8332) 64-02-86"], "source": INFO},
    {"q": "Библиотека", "where": "Научная библиотека, Московская, 36, каб. 207",
     "how": "Часы работы уточните по телефону.", "form": "",
     "phones": ["(8332) 74-28-57"], "source": PHONES},
    {"q": "Медпункт", "where": "Медицинская и оздоровительная служба, Ломоносова, 16а, корпус 2",
     "how": "Если помощь нужна срочно, звоните 103 или 112.", "form": "",
     "phones": ["(8332) 49-38-49"], "source": PHONES},
    {"q": "Практика и трудоустройство", "where": "Центр карьеры, Московская, 36, каб. 1-440",
     "how": "Помогает с работой. О местах и сроках практики спросите также на своей кафедре.", "form": "",
     "phones": ["(8332) 74-25-80"], "source": PHONES},
    {"q": "Поступление, приёмная комиссия", "where": "Приёмная комиссия ВятГУ",
     "how": "Вопросы о поступлении, экзаменах и цене обучения для новых студентов.", "form": "",
     "phones": ["(8332) 74-29-29", "(8332) 64-89-89"], "source": PHONES},
]


def get(url: str) -> str:
    r = httpx.get(url, timeout=40)
    r.raise_for_status()
    return r.text


def lines(page: str) -> list[str]:
    page = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", "", page)
    page = re.sub(r"(?i)<(br|/p|/tr|/div|/li|/h\d|/td|/th)[^>]*>", "\n", page)
    page = html.unescape(re.sub("<[^>]+>", " ", page))
    return [t for t in (" ".join(x.split()) for x in page.split("\n")) if t]


def contacts(rows: list[str]) -> tuple[list[dict], list[dict]]:
    split = rows.index("Институты и факультеты:")
    buildings, faculties = [], []
    for row in rows[:split]:
        if m := re.match(r"(?:Учебный )?корпус\s*№\s*(\d+)$", row, re.I):
            buildings.append({"n": int(m[1]), "address": "", "phone": ""})
        elif buildings and (m := re.search(r"((?:ул\.|Студенческий проезд).*)", row)) and not buildings[-1]["address"]:
            buildings[-1]["address"] = re.sub(r"ул\.\s*", "ул. ", m[1]).strip()
        elif buildings and row.startswith("Тел") and not buildings[-1]["phone"]:
            buildings[-1]["phone"] = re.search(r"\(8332\)\s*[\d-]+", row)[0]
    institute = ""
    for row in rows[split + 1:]:
        if row.startswith("Подписка"):
            break
        if re.match(r"(?:ИНСТИТУТ|\w+ИЙ ИНСТИТУТ|КОЛЛЕДЖ)", row):
            name = row.capitalize()
            institute = name
            faculties.append({"name": name, "institute": "", "building": 0, "room": "", "phone": "", "email": []})
        elif re.match(r"Факультет|.+ факультет$", row):
            faculties.append({"name": row, "institute": institute, "building": 0, "room": "", "phone": "", "email": []})
        elif faculties:
            f = faculties[-1]
            if m := re.search(r"корпус\s*№\s*(\d+)", row):
                f["building"] = int(m[1])
            if m := re.search(r"каб\.\s*(?:№\s*)?(\d+\w?(?:,\s*\d+\w?)?)", row):
                f["room"] = m[1]
            if row.startswith("Тел"):
                f["phone"] = re.sub(r"^Тел\w*\.?:\s*", "", row)
            f["email"] += re.findall(r"[\w.]+@vyatsu\.ru", row)
    return buildings, faculties


def forms(page: str) -> list[dict]:
    out: dict[str, str] = {}
    for m in re.finditer(r'<a\b[^>]*href="(/uploads/file/[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        text = " ".join(html.unescape(re.sub("<[^>]+>", "", m[2])).split())
        out[m[1]] = (out.get(m[1], "") + " " + text).strip()
    # на странице название иногда разбито на две ссылки или потеряло первую букву
    fix = {"оверенность": "Доверенность", "гру пп": "группу", " ,": ",", "обучен ии": "обучении", "сесси и": "сессии",
           "устано вленных": "установленных", "сесси и,": "сессии", "а ттестации": "аттестации", "п лану": "плану",
           "обучающих ся": "обучающихся", "о выдача карты": "о выдаче карты", "« Вятский": "«Вятский"}
    result = []
    for url, name in out.items():
        for a, b in fix.items():
            name = name.replace(a, b)
        name = re.sub(r"к нем$", "к нему", re.sub(r"другую групп$", "другую группу", name)).replace("ВО « »", "ВО «ВятГУ»")
        name = re.sub(r"^(Заявление .{20,}?) Заявление .*$", r"\1", name)  # одна ссылка записана дважды
        if re.match(r"Заявлени|Доверенн|Согласи", name):
            result.append({"name": name, "url": SITE + url})
    return result


STRUCTURE = "https://new.vyatsu.ru/sveden/struct/"
# Руководители со страницы «Структура», там же должность. Сверены по копии от октября 2026
HEADS = {
    "Институт биологии и биотехнологии": ("Директор", "Мартинсон Екатерина Александровна"),
    "Институт экономики и менеджмента": ("Директор", "Савельева Надежда Константиновна"),
    "Факультет менеджмента и сервиса": ("Декан", "Соболева Ольга Николаевна"),
    "Факультет экономики и финансов": ("Декан", "Горячих Светлана Павловна"),
    "Факультет истории, политических наук и культурологии": ("Декан", "Ефимова Наталья Михайловна"),
    "Факультет филологии и медиакоммуникаций": ("Декан", "Игошина Юлия Викторовна"),
    "Факультет лингвистики": ("Декан", "Обухова Ольга Николаевна"),
    "Факультет международного образования": ("Декан", "Меркулова Ирина Александровна"),
    "Институт математики и информационных систем": ("Директор", "Чистяков Геннадий Андреевич"),
    "Факультет автоматики и вычислительной техники": ("И. о. декана", "Репкин Дмитрий Александрович"),
    "Факультет компьютерных и физико-математических наук": ("И. о. декана", "Чистяков Геннадий Андреевич"),
    "Колледж": ("Директор", "Вахрушева Людмила Викторовна"),
}
RECTOR = {"post": "Ректор ВятГУ", "name": "Пугач Валентин Николаевич", "source": "https://www.vyatsu.ru/contacts/15"}
VICE = {"source": "https://new.vyatsu.ru/sveden/managers/", "people": [
    {"post": "Проректор по образованию", "name": "Никулин Сергей Викторович"},
    {"post": "Проректор по науке и инновациям", "name": "Литвинец Сергей Геннадьевич"},
    {"post": "Проректор по молодежной политике и воспитательной деятельности", "name": "Кувалдин Юрий Иванович"},
    {"post": "Проректор по информатизации и цифровому развитию", "name": "Седов Дмитрий Владимирович"},
    {"post": "Проректор по международной деятельности", "name": "Фомин Сергей Валерьевич"},
    {"post": "Проректор по стратегическому развитию и проектной деятельности", "name": "Бажин Константин Сергеевич"},
    {"post": "Проректор по хозяйственной деятельности и комплексной безопасности образовательного процесса", "name": "Бучков Георгий Николаевич"},
    {"post": "Проректор по управлению имущественным комплексом", "name": "Перескоков Александр Викторович"},
]}  # список с сайта на 28.12.2026


def main() -> None:
    buildings, faculties = contacts(lines(get(CONTACTS)))
    for f in faculties:
        if f["name"] in HEADS:
            f["post"], f["head"] = HEADS[f["name"]]
    data = {"checked": date.today().isoformat(), "help": HELP, "faculties": faculties, "buildings": buildings,
            "forms": forms(get(FORMS)), "cabinet": CABINET, "rector": RECTOR, "vice": VICE,
            "sources": {"contacts": CONTACTS, "forms": FORMS, "okr": OKR_CONTACTS, "heads": STRUCTURE},
            "okr": {"name": "Отдел координации работы со студентами (ОКР)", "room": "каб. 5-108", "building": 5,
                    "phone": "(8332) 74-26-57", "email": "okr@vyatsu.ru"}}
    assert len(buildings) > 15 and len(faculties) > 15 and len(data["forms"]) > 30, "страница ВятГУ изменилась"
    for h in HELP:
        assert not h["form"] or any(h["form"] in f["name"] for f in data["forms"]), h
    path = Path(__file__).resolve().parent.parent / "app" / "directory.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(buildings), "корпусов,", len(faculties), "подразделений,", len(data["forms"]), "бланков")


if __name__ == "__main__":
    main()
