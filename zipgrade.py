"""ZipGrade eksport (CSV) faylini o'qish."""
import csv
import io
import re

_MONTHS = {
    "янв": 1, "фев": 2, "мар": 3, "апр": 4, "май": 5, "мая": 5, "июн": 6,
    "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _num(s):
    s = (s or "").strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def parse_date(text):
    """'дек. 17 2026 01:23 PM' -> '17.12.2026'."""
    m = re.search(r"([A-Za-zА-Яа-яЁё]+)\.?\s+(\d{1,2}),?\s+(\d{4})", text or "")
    if not m:
        return ""
    mon = _MONTHS.get(m.group(1).lower()[:3])
    if not mon:
        return ""
    return f"{int(m.group(2)):02d}.{mon:02d}.{m.group(3)}"


def group_number(class_name):
    m = re.search(r"\d+", class_name or "")
    return m.group(0) if m else ""


def paragraphs(quiz_name):
    """'... (§56-59)' -> '§56–59'."""
    m = re.search(r"§\s*(\d+)\s*(?:[-–—]\s*(\d+))?", quiz_name or "")
    if not m:
        return ""
    return f"§{m.group(1)}–{m.group(2)}" if m.group(2) else f"§{m.group(1)}"


def parse_export(data: bytes):
    """Fayldagi har bir guruh (QuizClass) uchun ro'yxat qaytaradi.

    ZipGrade ba'zan sonlarni '51,0' ko'rinishida, qo'shtirnoqsiz yozadi —
    shunda har bir son ikki ustunga bo'linib ketadi. Ikkala holat ham hisobga olingan.
    """
    text = data.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or "QuizName" not in rows[0][0]:
        raise ValueError("Bu ZipGrade eksport fayliga o'xshamaydi.")
    header = rows[0]
    questions = sum(1 for h in header if re.fullmatch(r"Stu\d+", h))
    groups = {}
    for r in rows[1:]:
        if len(r) < 12 or not any(x.strip() for x in r):
            continue
        split = len(r) > len(header)
        if split:
            earned = _num(r[6] + "." + r[7])
            possible = _num(r[8] + "." + r[9])
            created = r[12]
        else:
            earned = _num(r[6])
            possible = _num(r[7])
            created = r[9]
        cls = r[1].strip()
        name = f"{r[3].strip()} {r[2].strip()}".strip()
        g = groups.setdefault(cls, {
            "class": cls,
            "number": group_number(cls),
            "quiz": r[0].strip(),
            "date": parse_date(created),
            "questions": questions,
            "max": 0,
            "students": [],
        })
        g["max"] = max(g["max"], int(round(possible)))
        score = int(earned) if float(earned).is_integer() else round(earned, 1)
        g["students"].append({"name": name, "score": score})
    for g in groups.values():
        g["students"].sort(key=lambda s: (-s["score"], s["name"]))
    return list(groups.values())
