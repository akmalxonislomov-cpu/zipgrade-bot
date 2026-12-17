"""Natijalar rasmini chizish."""
import io
import os

from PIL import Image, ImageDraw, ImageFont

_HERE = os.path.dirname(os.path.abspath(__file__))
_FONT_DIR = os.path.join(_HERE, "fonts")
_cache = {}

RED = "#D64545"
YELLOW = "#F2C230"
GREEN = "#2E9E5B"


def _font(weight, size):
    key = (weight, size)
    if key not in _cache:
        path = os.path.join(_FONT_DIR, f"Inter-{weight}.otf")
        if not os.path.exists(path):  # zaxira: Windows shrifti
            path = "C:/Windows/Fonts/arialbd.ttf" if weight in ("Bold", "SemiBold") else "C:/Windows/Fonts/arial.ttf"
        _cache[key] = ImageFont.truetype(path, size)
    return _cache[key]


def percent(score, max_points):
    return round(score / max_points * 100) if max_points else 0


def render_png(students, title, subtitle, max_points, red, green=80):
    """students — tartiblangan ro'yxat [{'name','score'}]. PNG baytlarini qaytaradi.
    Rang: foiz <= red qizil, foiz >= green yashil, qolgani sariq."""
    W, RH, top = 1080, 58, 250
    n = len(students)
    H = top + 64 + n * RH + 150
    im = Image.new("RGB", (W, H), "#F7F6F2")
    d = ImageDraw.Draw(im)

    d.rectangle([0, 0, W, 200], fill="#1F4E3D")
    tsize = 52
    while d.textlength(title, font=_font("Bold", tsize)) > W - 120 and tsize > 30:
        tsize -= 2
    d.text((60, 48 + (52 - tsize) // 2), title, font=_font("Bold", tsize), fill="white")
    d.text((60, 122), subtitle, font=_font("Regular", 30), fill="#CFE3DA")

    hf = _font("SemiBold", 26)
    y = top
    d.text((60, y), "№", font=hf, fill="#6B6B6B")
    d.text((140, y), "O‘quvchi", font=hf, fill="#6B6B6B")
    d.text((W - 320, y), f"Тест ({max_points})", font=hf, fill="#6B6B6B", anchor="ra")
    d.text((W - 150, y), "Foiz", font=hf, fill="#6B6B6B", anchor="ma")
    y += 48
    d.line([60, y, W - 60, y], fill="#D9D6CC", width=2)
    y += 8

    name_max = W - 320 - 90 - 140
    for i, s in enumerate(students):
        if i % 2 == 0:
            d.rectangle([40, y, W - 40, y + RH], fill="#FFFFFF")
        cy = y + RH // 2
        p = percent(s["score"], max_points)
        d.text((60, cy), str(i + 1), font=_font("Medium", 28), fill="#555555", anchor="lm")
        nsize = 30
        while d.textlength(s["name"], font=_font("Medium", nsize)) > name_max and nsize > 20:
            nsize -= 1
        d.text((140, cy), s["name"], font=_font("Medium", nsize), fill="#1E1E1E", anchor="lm")
        d.text((W - 320, cy), f"{s['score']:g}", font=_font("SemiBold", 30), fill="#1E1E1E", anchor="rm")
        if p <= red:
            bg, fg = RED, "#FFFFFF"
        elif p >= green:
            bg, fg = GREEN, "#FFFFFF"
        else:
            bg, fg = YELLOW, "#3A2E00"
        px = W - 240
        d.rounded_rectangle([px, cy - 21, W - 60, cy + 21], radius=21, fill=bg)
        d.text((px + 90, cy), f"{p}%", font=_font("Bold", 28), fill=fg, anchor="mm")
        y += RH

    y += 40
    lx = 60
    lf = _font("Medium", 28)
    for label, color in [(f"{red}% va past", RED), (f"{red + 1}–{green - 1}%", YELLOW), (f"{green}% va yuqori", GREEN)]:
        d.rounded_rectangle([lx, y, lx + 30, y + 30], radius=8, fill=color)
        d.text((lx + 42, y + 15), label, font=lf, fill="#333333", anchor="lm")
        lx += d.textlength(label, font=lf) + 110

    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()
