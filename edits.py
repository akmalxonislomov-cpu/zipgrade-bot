"""Matnli buyruqlar: 'Tursunov -3', 'Murodjon tepaga', 'qizil 49' va h.k."""
import re

_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "ғ": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "қ": "q", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ў": "o",
    "ф": "f", "х": "x", "ҳ": "h", "ц": "s", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "",
    "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}
_SUFFIXES = ("ning", "ni", "ga", "dan", "da", "ka", "qa")


def norm(text):
    """Kirill/lotin yozuvini solishtirish uchun bir xil ko'rinishga keltiradi."""
    t = "".join(_CYR.get(c, c) for c in text.lower())
    t = re.sub(r"[ʻʼ'’`‘]", "", t)
    t = t.replace("ye", "e").replace("x", "h").replace("q", "k").replace("dj", "j")
    # o'/u, iy/i aralashib yoziladi (Тўйчиев = Tuychiev = To'ychiyev)
    t = t.replace("u", "o").replace("iy", "i")
    return t


def _tokens(text):
    return [norm(w) for w in re.split(r"\s+", text.strip()) if w]


def _strip_suffix(tok):
    for s in _SUFFIXES:
        if tok.endswith(s) and len(tok) - len(s) >= 3:
            return tok[: -len(s)]
    return tok


def find(students, query):
    """So'rovga mos o'quvchilar indekslari."""
    q = _tokens(query)
    if not q:
        return []
    for variant in (q, [_strip_suffix(t) for t in q]):
        hits = []
        for i, s in enumerate(students):
            name_toks = _tokens(s["name"])
            if all(any(nt.startswith(qt) for nt in name_toks) for qt in variant):
                hits.append(i)
        if hits:
            return hits
    return []


def resort(students):
    """Ball bo'yicha qayta tartiblash; teng ballilar joriy tartibini saqlaydi."""
    students.sort(key=lambda s: -s["score"])


_UP = r"(?:tepaga|yuqoriga|tepa|yuqori|↑|⬆️?)"
_DOWN = r"(?:pastga|past|↓|⬇️?)"
_FILLER = r"(?:\s+(?:bitta|bir|ikkita|uchta|ta|ko'?tar|ko‘tar|ko'tar|tushir|qil|qo'?y|qo‘y))*"


_COUNT = r"(\d+|bitta|bir|ikkita|ikki|uchta|uch)"
_WORDS = {"bitta": 1, "bir": 1, "ikkita": 2, "ikki": 2, "uchta": 3, "uch": 3}


def _count(x):
    if not x:
        return 1
    return int(x) if x.isdigit() else _WORDS.get(x.lower(), 1)


def parse(text):
    """Matnni buyruqqa aylantiradi: (turi, ...) yoki None."""
    t = text.strip()
    low = t.lower()
    if low in ("bekor", "bekor qil", "orqaga", "undo"):
        return ("undo",)
    if low in ("rasm", "qayta", "rasmni yubor"):
        return ("show",)
    m = re.fullmatch(r"qizil\s*:?\s*(\d{1,3})\s*%?", low)
    if m:
        return ("red", int(m.group(1)))
    m = re.fullmatch(r"sarlavha\s*:?\s+(.+)", t, re.I | re.S)
    if m:
        return ("title", m.group(1).strip())
    m = re.fullmatch(r"sana\s*:?\s+(.+)", t, re.I)
    if m:
        return ("date", m.group(1).strip())
    m = re.fullmatch(r"(?:o['‘ʻ]?chir|ochir|delete)\s+(.+)", t, re.I)
    if m:
        return ("remove", m.group(1).strip())
    m = re.fullmatch(r"\+\s*(\D+?)\s+(\d+(?:[.,]\d+)?)", t)
    if m:
        return ("add", m.group(1).strip(), float(m.group(2).replace(",", ".")))
    m = re.fullmatch(rf"(.+?)\s+(?:{_COUNT}\s*(?:ta)?\s+)?{_UP}{_FILLER}", t, re.I)
    if m:
        return ("move", m.group(1).strip(), -_count(m.group(2)))
    m = re.fullmatch(rf"(.+?)\s+(?:{_COUNT}\s*(?:ta)?\s+)?{_DOWN}{_FILLER}", t, re.I)
    if m:
        return ("move", m.group(1).strip(), _count(m.group(2)))
    m = re.fullmatch(r"(\D+?)\s*([+-])\s*(\d+(?:[.,]\d+)?)", t)
    if m:
        delta = float(m.group(3).replace(",", "."))
        return ("delta", m.group(1).strip(), delta if m.group(2) == "+" else -delta)
    m = re.fullmatch(r"(\D+?)\s*=?\s+(\d+(?:[.,]\d+)?)", t)
    if m:
        return ("set", m.group(1).strip(), float(m.group(2).replace(",", ".")))
    return None


def _num(x):
    return int(x) if float(x).is_integer() else round(x, 1)


def apply(cmd, g):
    """Buyruqni guruh holatiga qo'llaydi. Javob matnini qaytaradi.
    Mos o'quvchi topilmasa yoki bir nechta topilsa ValueError chiqaradi."""
    kind = cmd[0]
    st = g["students"]
    if kind == "red":
        if not 0 <= cmd[1] < 79:
            raise ValueError("Qizil chegara 0 dan 78 gacha bo'lishi kerak.")
        g["red"] = cmd[1]
        return f"Qizil: {cmd[1]}% va past"
    if kind == "title":
        g["title"] = cmd[1]
        return "Sarlavha o'zgardi"
    if kind == "date":
        g["date"] = cmd[1]
        return "Sana o'zgardi"
    if kind == "add":
        st.append({"name": cmd[1], "score": _num(cmd[2])})
        resort(st)
        return f"{cmd[1]} qo'shildi ({_num(cmd[2])})"

    i = _one(st, cmd[1])
    s = st[i]
    if kind == "remove":
        st.pop(i)
        return f"{s['name']} ro'yxatdan olindi"
    if kind == "delta":
        s["score"] = _num(max(0, min(g["max"], s["score"] + cmd[2])))
        resort(st)
        return f"{s['name']}: {s['score']}"
    if kind == "set":
        s["score"] = _num(max(0, min(g["max"], cmd[2])))
        resort(st)
        return f"{s['name']}: {s['score']}"
    if kind == "move":
        j = max(0, min(len(st) - 1, i + cmd[2]))
        st.insert(j, st.pop(i))
        return f"{s['name']}: {j + 1}-o'rin"
    raise ValueError("Noma'lum buyruq")


def _one(students, query):
    hits = find(students, query)
    if not hits:
        raise ValueError(f"«{query}» topilmadi.")
    if len(hits) > 1:
        names = "\n".join("• " + students[i]["name"] for i in hits)
        raise ValueError(f"«{query}» bo'yicha bir nechta o'quvchi bor:\n{names}\nFamiliya va ismni to'liqroq yozing.")
    return hits[0]
