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


def _fit(text, font, width):
    if font.getlength(text) <= width:
        return text
    while text and font.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip(" ,(") + "…"


def _header(d, W, group, label, subtitle):
    """Yuqori qism: katta guruh nomi, yonida izoh, tagida sana va boshqalar."""
    d.rectangle([0, 0, W, 200], fill="#1F4E3D")
    gf = _font("Bold", 68)
    d.text((60, 108), group, font=gf, fill="white", anchor="ls")
    d.text((60 + gf.getlength(group) + 28, 108), label, font=_font("Medium", 40), fill="#DDEBE4", anchor="ls")
    size = 30
    while size > 22 and _font("Regular", size).getlength(subtitle) > W - 120:
        size -= 1
    f = _font("Regular", size)
    d.text((60, 162), _fit(subtitle, f, W - 120), font=f, fill="#CFE3DA", anchor="ls")


def render_png(students, group, label, subtitle, max_points, red, green=80):
    """students — tartiblangan ro'yxat [{'name','score'}]. PNG baytlarini qaytaradi.
    Rang: foiz <= red qizil, foiz >= green yashil, qolgani sariq."""
    W, RH, top = 1080, 58, 250
    n = len(students)
    H = top + 64 + n * RH + 150
    im = Image.new("RGB", (W, H), "#F7F6F2")
    d = ImageDraw.Draw(im)
    _header(d, W, group, label, subtitle)

    hf = _font("SemiBold", 26)
    y = top
    d.text((60, y), "№", font=hf, fill="#6B6B6B")
    d.text((140, y), "Ученик", font=hf, fill="#6B6B6B")
    d.text((W - 320, y), f"Тест ({max_points})", font=hf, fill="#6B6B6B", anchor="ra")
    d.text((W - 150, y), "Процент", font=hf, fill="#6B6B6B", anchor="ma")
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
    for label, color in [(f"{red}% и ниже", RED), (f"{red + 1}–{green - 1}%", YELLOW), (f"{green}% и выше", GREEN)]:
        d.rounded_rectangle([lx, y, lx + 30, y + 30], radius=8, fill=color)
        d.text((lx + 42, y + 15), label, font=lf, fill="#333333", anchor="lm")
        lx += d.textlength(label, font=lf) + 110

    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def _color(p, red, green):
    return RED if p <= red else GREEN if p >= green else YELLOW


def render_summary(students, tests, group, label, subtitle, red, green=80):
    """Umumiy jadval: har bir test bali, umumiy ball va foiz.
    students — [{'name','cells','total','score'}], tests — [{'max'}]."""
    n, k = len(students), len(tests)
    RH, CW, TOT, PCT, NAME = 58, 116, 140, 200, 430
    W = max(1080, 140 + NAME + k * CW + TOT + PCT + 60)
    top = 250
    H = top + 96 + n * RH + 150
    im = Image.new("RGB", (W, H), "#F7F6F2")
    d = ImageDraw.Draw(im)
    _header(d, W, group, label, subtitle)

    hf = _font("SemiBold", 26)
    x0 = W - 60 - PCT - TOT - k * CW    # birinchi test ustunining chap cheti
    xt = W - 60 - PCT - TOT // 2        # umumiy ball ustuni markazi
    y = top
    d.text((60, y), "№", font=hf, fill="#6B6B6B")
    d.text((140, y), "Ученик", font=hf, fill="#6B6B6B")
    sf = _font("Medium", 24)
    for i, t in enumerate(tests):
        cx = x0 + i * CW + CW // 2
        d.text((cx, y), f"Тест {i + 1}", font=hf, fill="#6B6B6B", anchor="ma")
        d.text((cx, y + 34), f"({t['max']:g})", font=sf, fill="#8A8A8A", anchor="ma")
    d.text((xt, y), "Общий", font=hf, fill="#1F4E3D", anchor="ma")
    d.text((xt, y + 34), f"({sum(t['max'] for t in tests):g})", font=sf, fill="#8A8A8A", anchor="ma")
    d.text((W - 60 - 80, y), "Процент", font=hf, fill="#6B6B6B", anchor="ma")
    y += 80
    d.line([60, y, W - 60, y], fill="#D9D6CC", width=2)
    y += 8

    name_max = x0 - 140 - 16
    for i, s in enumerate(students):
        if i % 2 == 0:
            d.rectangle([40, y, W - 40, y + RH], fill="#FFFFFF")
        cy = y + RH // 2
        d.text((60, cy), str(i + 1), font=_font("Medium", 28), fill="#555555", anchor="lm")
        nsize = 30
        while d.textlength(s["name"], font=_font("Medium", nsize)) > name_max and nsize > 20:
            nsize -= 1
        nf = _font("Medium", nsize)
        d.text((140, cy), _fit(s["name"], nf, name_max), font=nf, fill="#1E1E1E", anchor="lm")
        for j, c in enumerate(s["cells"]):
            cx = x0 + j * CW + CW // 2
            if c is None:
                d.text((cx, cy), "—", font=_font("Medium", 26), fill="#9A9A9A", anchor="mm")
                continue
            d.text((cx, cy), f"{c:g}", font=_font("Medium", 30), fill="#1E1E1E", anchor="mm")
        d.text((xt, cy), f"{s['total']:g}", font=_font("Bold", 30), fill="#1F4E3D", anchor="mm")
        p = round(s["score"])
        bg = _color(p, red, green)
        px = W - 60 - 160
        d.rounded_rectangle([px, cy - 21, W - 60, cy + 21], radius=21, fill=bg)
        d.text((px + 80, cy), f"{p}%", font=_font("Bold", 28), fill="#3A2E00" if bg == YELLOW else "#FFFFFF", anchor="mm")
        y += RH

    y += 40
    lx = 60
    lf = _font("Medium", 28)
    for label, color in [(f"{red}% и ниже", RED), (f"{red + 1}–{green - 1}%", YELLOW), (f"{green}% и выше", GREEN)]:
        d.rounded_rectangle([lx, y, lx + 30, y + 30], radius=8, fill=color)
        d.text((lx + 42, y + 15), label, font=lf, fill="#333333", anchor="lm")
        lx += d.textlength(label, font=lf) + 80
    if any(c is None for s in students for c in s["cells"]):
        d.text((lx, y + 15), "— не писал(а)", font=lf, fill="#777777", anchor="lm")

    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()
