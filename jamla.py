"""Bir nechta test natijasini bitta umumiy jadvalga birlashtirish."""
from edits import norm


def date_key(d):
    p = (d or "").split(".")
    if len(p) == 3 and all(x.isdigit() for x in p):
        return (0, int(p[2]), int(p[1]), int(p[0]))
    return (1, 0, 0, 0)


def name_key(name):
    """Ism-familiya tartibi, kirill/lotin yozuvi farq qilsa ham bitta o'quvchi deb oladi."""
    return tuple(sorted(norm(w) for w in name.split()))


def combine(tests, absent_zero=True):
    """tests — bitta guruhning test holatlari. (testlar, o'quvchilar) qaytaradi.
    O'quvchi: {name, cells: [ball yoki None], total: umumiy ball, score: umumiy foiz}.
    absent_zero=False bo'lsa, foiz faqat yozgan testlarining savollaridan olinadi."""
    tests = sorted(tests, key=lambda t: date_key(t.get("date")))
    people = {}
    for i, t in enumerate(tests):
        seen = {}
        for s in t["students"]:
            k = name_key(s["name"])
            seen[k] = seen.get(k, 0) + 1
            p = people.setdefault((k, seen[k]), {"name": s["name"], "cells": [None] * len(tests)})
            p["cells"][i] = s["score"]
    out = []
    for p in people.values():
        p["total"] = round(sum(c for c in p["cells"] if c is not None), 1)
        full = sum(t["max"] for c, t in zip(p["cells"], tests) if absent_zero or c is not None)
        p["score"] = p["total"] / full * 100 if full else 0
        out.append(p)
    out.sort(key=lambda p: (-p["score"], -p["total"], p["name"]))
    info = [{"title": t["title"], "date": t.get("date"), "max": t["max"]} for t in tests]
    return info, out
