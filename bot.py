"""ZipGrade natijalari uchun Telegram bot.

CSV yuborasiz -> bot ota-onalar uchun rasm chiqaradi (bir nechta guruh bo'lsa, qaysi biri kerakligini so'raydi).
Keyin oddiy matn bilan tuzatish mumkin: 'Tursunov -3', 'Murodjon tepaga', 'qizil 49'.
"""
import asyncio
import copy
import logging
import os
import re
import time

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram import Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, PicklePersistence, filters)

import edits
from jamla import combine, date_key
from render import render_png, render_summary
from zipgrade import parse_export

HERE = os.path.dirname(os.path.abspath(__file__))
GREEN = 80  # yashil chegara o'zgarmaydi
DEFAULT_GROUPS = {"14": {"red": 59}, "17": {"red": 49}, "18": {"red": 49}}
RED_CHOICES = [49, 59, 60]

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bot")

HELP = (
    "📄 ZipGrade’dan eksport qilingan CSV faylni yuboring — rasmni o‘zim chiqaraman. Faylda bir nechta guruh bo‘lsa, qaysi biri kerakligini so‘rayman.\n\n"
    "Rasm chiqqandan keyin shunchaki yozing:\n"
    "• <code>Tursunov -3</code> — balldan ayirish\n"
    "• <code>Begzod +2</code> — ball qo‘shish\n"
    "• <code>Baxtiyorova 0</code> — ballni aniq qo‘yish\n"
    "• <code>Murodjon tepaga</code> / <code>Murodjon pastga</code> — bitta joyga siljitish\n"
    "• <code>+Baxtiyorova Marjona 0</code> — ro‘yxatga yangi o‘quvchi\n"
    "• <code>o‘chir Tursunov</code> — ro‘yxatdan olish\n"
    "• <code>qizil 49</code> — shu rasmdagi qizil chegarani o‘zgartirish\n"
    "• <code>sarlavha Зоология: Насекомые</code> — rasmga test mavzusini qo‘shish\n"
    "• <code>sana 18.12.2026</code>\n"
    "• <code>17-guruh</code> — bir nechta guruh bo‘lsa, boshqasiga o‘tish\n"
    "• <code>o‘chir Tursunov</code>, <code>qizil 49</code>, <code>sarlavha …</code> umumiy jadvalda ham ishlaydi\n"
    "• <code>bekor</code> — oxirgi o‘zgarishni qaytarish\n\n"
    "📊 /jamla — 2, 3 yoki undan ko‘p testni bitta umumiy jadvalga birlashtirish.\n"
    "Buyruqlar: /guruhlar — guruhlar va qizil chegaralar, /fayl — rasmni siqilmagan fayl qilib yuborish."
)


# ---------- sozlamalar va ruxsat ----------

def load_settings():
    cfg = {"BOT_TOKEN": os.environ.get("BOT_TOKEN", ""), "ALLOWED_USERS": os.environ.get("ALLOWED_USERS", "")}
    path = os.path.join(HERE, "sozlamalar.txt")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    if v.strip():
                        cfg[k.strip()] = v.strip()
    cfg["ALLOWED"] = {int(x) for x in re.findall(r"\d+", cfg.get("ALLOWED_USERS", ""))}
    return cfg


CFG = load_settings()


def allowed(update: Update):
    return not CFG["ALLOWED"] or (update.effective_user and update.effective_user.id in CFG["ALLOWED"])


def groups(ctx):
    return ctx.bot_data.setdefault("groups", copy.deepcopy(DEFAULT_GROUPS))


def sort_key(g):
    return (0, int(g)) if g.isdigit() else (1, g)


# ---------- rasm ----------

def questions_ru(n):
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} вопрос"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} вопроса"
    return f"{n} вопросов"


def make_png(st):
    # rasm ichidagi barcha yozuvlar rus tilida; test nomi faqat «sarlavha …» yozilsa chiqadi
    group = f"{st['gid']}-я группа"
    parts = [st.get("topic"), st.get("date")]
    if st.get("kind") == "sum":
        k = len(st["tests"])
        parts.append(f"{k} {'теста' if k < 5 else 'тестов'}")
        sub = " · ".join(p for p in parts if p)
        return render_summary(st["students"], st["tests"], group, "результаты тестов", sub, st["red"], GREEN)
    parts.append(questions_ru(st["questions"]))
    sub = " · ".join(p for p in parts if p)
    return render_png(st["students"], group, "результаты теста", sub, st["max"], st["red"], GREEN)


async def send_result(msg, st, note=None):
    """Rasm doim yozuvsiz ketadi (ota-onalarga uzatish uchun); izoh alohida xabar bo'ladi."""
    if note:
        await msg.reply_text(note)
    await msg.reply_photo(photo=make_png(st))


# ---------- /start, /guruhlar ----------

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not allowed(update):
        await update.message.reply_text(f"Bu bot shaxsiy. Sizning ID: {uid}")
        return
    await update.message.reply_html(f"Assalomu alaykum! Sizning Telegram ID: <code>{uid}</code>\n\n" + HELP)


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if allowed(update):
        await update.message.reply_html(HELP)


def groups_view(ctx):
    gs = groups(ctx)
    lines = ["<b>Guruhlar</b> (yashil — 80% va yuqori, o‘zgarmaydi):"]
    rows = []
    for g in sorted(gs, key=sort_key):
        lines.append(f"• {g}-guruh — qizil: {gs[g]['red']}% va past")
        rows.append([Btn(f"✏️ {g}-guruh qizil", callback_data=f"eg:{g}"),
                     Btn("🗑", callback_data=f"dg:{g}")])
    rows.append([Btn("➕ Yangi guruh qo‘shish", callback_data="g:new")])
    return "\n".join(lines), Kb(rows)


async def cmd_groups(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    if ctx.chat_data.get("step"):
        ctx.chat_data["step"] = None
        ctx.chat_data.pop("cur", None)
        ctx.chat_data["queue"] = []
    text, kb = groups_view(ctx)
    await update.message.reply_html(text, reply_markup=kb)


async def cmd_file(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    st = active(ctx)
    if not st:
        await update.message.reply_text("Hali rasm yo‘q. Avval CSV yuboring.")
        return
    name = f"{st['gid']}-группа_{'сводная_' if st.get('kind') == 'sum' else ''}{(st.get('date') or 'результаты').replace('.', '-').replace(' ', '')}.png"
    await update.message.reply_document(document=make_png(st), filename=name)


# ---------- CSV qabul qilish ----------

async def on_document(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    doc = update.message.document
    if not (doc.file_name or "").lower().endswith(".csv"):
        await update.message.reply_text("Menga ZipGrade’dan eksport qilingan .csv fayl kerak.")
        return
    data = await (await doc.get_file()).download_as_bytearray()
    try:
        found = parse_export(bytes(data))
    except Exception as e:  # noqa: BLE001
        log.exception("CSV o'qilmadi")
        await update.message.reply_text(f"Faylni o‘qib bo‘lmadi: {e}")
        return
    if not found:
        await update.message.reply_text("Faylda o‘quvchilar topilmadi.")
        return
    if sum_active(ctx):
        await sum_add_file(update.message, ctx, found)
        return
    ctx.chat_data["queue"] = []
    ctx.chat_data.pop("cur", None)
    ctx.chat_data["found"] = found
    if len(found) > 1:
        await ask_source(update.message, ctx)
        return
    ctx.chat_data["file_id"] = time.time_ns()
    await pick_source(update.message, ctx, 0)


def source_label(g):
    return g["class"] or "Guruhsiz"


async def ask_source(msg, ctx):
    """Faylda bir nechta guruh bo'lsa: qaysi birini chiqarish kerakligini so'raydi."""
    found = ctx.chat_data["found"]
    # eski fayl tugmalari yangi faylga ta'sir qilmasligi uchun
    fid = ctx.chat_data["file_id"] = time.time_ns()
    ctx.chat_data["step"] = "pick_source"
    order = sorted(range(len(found)), key=lambda i: sort_key(found[i]["number"] or "~"))
    rows = [[Btn(f"{source_label(found[i])} · {len(found[i]['students'])} o‘quvchi", callback_data=f"src:{fid}:{i}")]
            for i in order]
    await msg.reply_text(f"📄 {found[0]['quiz']}\nFaylda {len(found)} ta guruh bor.\n\n"
                         "Qaysi guruh natijasi kerak? Faqat o‘shani chiqaraman.\n"
                         "(Keyin boshqasi kerak bo‘lsa, shu yerdagi tugmasini bosing.)", reply_markup=Kb(rows))


async def pick_source(msg, ctx, i):
    cur = copy.deepcopy(ctx.chat_data["found"][i])
    ctx.chat_data["queue"] = [cur]
    if cur["number"] in groups(ctx):  # guruh tanish — qayta so'ramaymiz
        ctx.chat_data["cur"] = cur
        await pick_group(msg, ctx, cur["number"])
    else:
        await ask_group(msg, ctx)


async def ask_group(msg, ctx):
    cur = ctx.chat_data["queue"][0]
    ctx.chat_data["cur"] = cur
    ctx.chat_data["step"] = "pick_group"
    gs = groups(ctx)
    order = sorted(gs, key=sort_key)
    if cur["number"] in gs:
        order.remove(cur["number"])
        order.insert(0, cur["number"])
    buttons = [Btn(("✅ " if g == cur["number"] else "") + f"{g}-guruh", callback_data=f"g:{g}") for g in order]
    rows = [buttons[i:i + 3] for i in range(0, len(buttons), 3)]
    rows.append([Btn("➕ Yangi guruh", callback_data="g:new")])
    text = (f"📄 {cur['quiz']}\n"
            f"Fayldagi guruh: {cur['class'] or '—'} · {len(cur['students'])} o‘quvchi · {cur['questions']} savol\n\n"
            "Qaysi guruh?")
    await msg.reply_text(text, reply_markup=Kb(rows))


async def pick_group(msg, ctx, gid):
    cur = ctx.chat_data.get("cur")
    if not cur:
        return
    cur["gid"] = gid
    await finish(msg, ctx, auto_title(cur["quiz"]))


def auto_title(quiz):
    """'14. Виноградные, астровые (§53-55)' -> 'Виноградные, астровые (§53–55)'."""
    t = re.sub(r"^\s*\d+\s*[.)]\s*", "", quiz or "")
    t = re.sub(r"\s*\(\s*сертификат\s*\)", "", t, flags=re.I)
    t = re.sub(r"(\d)\s*-\s*(\d)", r"\1–\2", t)
    return " ".join(t.split()) or "Результаты теста"


def new_state(ctx, cur, gid, title):
    return {
        "gid": gid, "title": title, "date": cur["date"], "questions": cur["questions"],
        "max": cur["max"] or cur["questions"], "red": groups(ctx)[gid]["red"],
        "students": cur["students"], "undo": [], "hkey": (gid, cur["quiz"], cur["date"]),
    }


def remember(ctx, st):
    """Umumiy jadval uchun testni (tuzatishlari bilan) eslab qoladi."""
    h = ctx.chat_data.setdefault("history", {})
    h.pop(st["hkey"], None)
    h[st["hkey"]] = st
    while len(h) > 60:
        h.pop(next(iter(h)))


async def finish(msg, ctx, title):
    cur = ctx.chat_data["cur"]
    gid = cur["gid"]
    st = new_state(ctx, cur, gid, title)
    remember(ctx, st)
    ctx.chat_data.setdefault("results", {})[gid] = st
    ctx.chat_data["active"] = gid
    ctx.chat_data["step"] = None
    ctx.chat_data.pop("cur", None)
    queue = ctx.chat_data.get("queue", [])
    if queue:
        queue.pop(0)
    await send_result(msg, st)
    if queue:
        await ask_group(msg, ctx)
    elif not ctx.chat_data.get("hinted"):
        ctx.chat_data["hinted"] = True
        await msg.reply_html("Tuzatish uchun shunchaki yozing, masalan <code>Tursunov -3</code>, "
                             "<code>Murodjon tepaga</code>, <code>qizil 49</code> yoki "
                             "<code>sarlavha Зоология: Насекомые</code>. Barcha buyruqlar: /yordam")


# ---------- umumiy jadval (/jamla) ----------

SUM_TTL = 3600  # bir soat tegilmasa, yig'ish rejimi o'zi yopiladi


def sum_active(ctx):
    s = ctx.chat_data.get("sum")
    if s and time.time() - s["t"] > SUM_TTL:
        ctx.chat_data.pop("sum", None)
        s = None
    return s


def sum_tests(ctx, gid):
    h = ctx.chat_data.get("history", {})
    return sorted((k for k in h if k[0] == gid), key=lambda k: date_key(h[k].get("date")))


async def cmd_sum(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    ctx.chat_data["step"] = None
    ctx.chat_data.pop("cur", None)
    # har safar bo'sh boshlanadi: faqat shu yerda yuborilgan (yoki belgilangan) testlar kiradi
    ctx.chat_data["sum"] = {"t": time.time(), "id": time.time_ns() % 10**9, "gid": None, "sel": [], "zero": True}
    await sum_panel(update.message, ctx)


async def sum_add_file(msg, ctx, found):
    s = sum_active(ctx)
    h = ctx.chat_data.setdefault("history", {})
    notes, gids = [], []
    for cur in found:
        gid = cur["number"] or (s["gid"] if len(found) == 1 else None)
        if not gid:
            notes.append(f"⚠️ «{auto_title(cur['quiz'])}» faylida guruh raqami yo‘q ({len(cur['students'])} o‘quvchi), qo‘shilmadi. "
                         "Avval guruhni tanlang, keyin faylni qayta yuboring.")
            continue
        if gid not in groups(ctx):
            groups(ctx)[gid] = {"red": 59}
            notes.append(f"➕ {gid}-guruh ro‘yxatga qo‘shildi, qizil: 59% va past (/guruhlar orqali o‘zgartirasiz).")
        st = new_state(ctx, cur, gid, auto_title(cur["quiz"]))
        if st["hkey"] not in h:  # oldin tuzatilgan bo'lsa, tuzatilgani qoladi
            remember(ctx, st)
        elif h[st["hkey"]]["undo"]:
            notes.append(f"ℹ️ «{st['title']}» ({gid}-guruh): siz tuzatgan ballar olindi.")
        if st["hkey"] not in s["sel"]:
            s["sel"].append(st["hkey"])
        gids.append(gid)
    if s["gid"] is None and len(set(gids)) == 1:
        s["gid"] = gids[0]
    elif s["gid"] and gids and s["gid"] not in gids:
        notes.append(f"⚠️ Bu fayl {', '.join(gids)}-guruhniki, hozir esa {s['gid']}-guruh jadvali yig‘ilyapti.")
    s["t"] = time.time()
    await sum_panel(msg, ctx, notes)


def sum_view(ctx, notes=()):
    s = ctx.chat_data["sum"]
    h = ctx.chat_data.get("history", {})
    have = sorted({k[0] for k in h}, key=sort_key)
    cb = f"s:{s['id']}:"
    lines, rows = list(notes), []
    if lines:
        lines.append("")
    if s["gid"]:
        keys = sum_tests(ctx, s["gid"])
        n = sum(k in s["sel"] for k in keys)
        lines.append(f"📊 Umumiy jadval · {s['gid']}-guruh · {n} ta test belgilangan")
        lines.append("Yana CSV yuborishingiz mumkin. Hammasi tayyor bo‘lsa, «Jadvalni chiqarish»ni bosing."
                     if n >= 2 else "Kamida 2 ta test kerak. CSV fayllarni yuboring.")
        for i, k in enumerate(keys):
            t = h[k]
            label = ("✅ " if k in s["sel"] else "▫️ ") + (f"{t['date']} · " if t.get("date") else "") + t["title"]
            rows.append([Btn(label[:60], callback_data=f"{cb}t{i}")])
        if n >= 2:
            rows.append([Btn("Yozmagan testi: 0 ball" if s["zero"] else "Yozmagan testi: foizga kirmaydi",
                             callback_data=cb + "z")])
            rows.append([Btn(f"📊 Jadvalni chiqarish ({n})", callback_data=cb + "ok")])
        others = [g for g in have if g != s["gid"]]
    else:
        lines.append("📊 Umumiy jadval")
        lines.append("Qaysi guruh uchun? (Yoki yana CSV yuboring.)" if have else
                     "Birlashtiriladigan testlarning CSV fayllarini yuboring (2, 3 yoki undan ko‘p, birdaniga ham bo‘ladi).")
        others = have
    btns = [Btn(f"{g}-guruh", callback_data=f"{cb}g{g}") for g in others]
    rows += [btns[i:i + 3] for i in range(0, len(btns), 3)]
    rows.append([Btn("✖️ Bekor qilish", callback_data=cb + "x")])
    return "\n".join(lines), Kb(rows)


async def sum_panel(msg, ctx, notes=()):
    s = ctx.chat_data["sum"]
    text, kb = sum_view(ctx, notes)
    old = s.pop("panel", None)
    sent = await msg.reply_text(text, reply_markup=kb)
    if sent is not None:
        s["panel"] = sent.message_id
    if old:  # bir nechta fayl birdaniga kelganda eski panel qolib ketmasin
        try:
            await ctx.bot.delete_message(msg.chat_id, old)
        except Exception:  # noqa: BLE001
            pass


async def sum_button(q, ctx, val):
    msg = q.message
    sid, _, act = val.partition(":")
    s = sum_active(ctx)
    if not s or sid != str(s["id"]):
        await q.edit_message_reply_markup(None)
        await msg.reply_text("Bu oyna eskirgan. Qaytadan /jamla ni bosing.")
        return
    s["t"] = time.time()
    if act == "x":
        ctx.chat_data.pop("sum", None)
        await q.edit_message_text("Umumiy jadval bekor qilindi.")
        return
    if act == "ok":
        await sum_finish(msg, ctx, q)
        return
    if act == "z":
        s["zero"] = not s["zero"]
    elif act.startswith("g"):
        s["gid"] = act[1:]
    elif act.startswith("t"):
        keys = sum_tests(ctx, s["gid"])
        i = int(act[1:])
        if i < len(keys):
            (s["sel"].remove if keys[i] in s["sel"] else s["sel"].append)(keys[i])
    text, kb = sum_view(ctx)
    await q.edit_message_text(text, reply_markup=kb)


async def sum_finish(msg, ctx, q=None):
    s = ctx.chat_data["sum"]
    h = ctx.chat_data.get("history", {})
    gid = s["gid"]
    keys = [k for k in sum_tests(ctx, gid) if k in s["sel"]] if gid else []
    if len(keys) < 2:
        await msg.reply_text("Kamida 2 ta test kerak. Yana CSV yuboring.")
        return
    tests, students = combine([h[k] for k in keys], s["zero"])
    dates = [t["date"] for t in tests if t.get("date")]
    st = {
        "kind": "sum", "gid": gid, "title": "", "tests": tests, "students": students,
        "date": "" if not dates else dates[0] if dates[0] == dates[-1] else f"{dates[0]} – {dates[-1]}",
        "max": 100, "red": groups(ctx).get(gid, {"red": 59})["red"], "undo": [],
    }
    ctx.chat_data.setdefault("results", {})["sum"] = st
    ctx.chat_data["active"] = "sum"
    ctx.chat_data.pop("sum", None)
    if q:
        await q.edit_message_reply_markup(None)
    await send_result(msg, st)
    miss = [p["name"] for p in students if None in p["cells"]]
    if miss:
        shown = "\n".join(f"• {n}" for n in miss[:30])
        await msg.reply_text(f"ℹ️ {len(miss)} o‘quvchi hamma testni yozmagan "
                             f"({'yozmagan testi 0 ball hisoblandi' if s['zero'] else 'foizi faqat yozgan testlaridan olindi'}):\n{shown}\n\n"
                             "Bitta o‘quvchi ikki marta chiqqan bo‘lsa, ZipGrade’da ismi har xil yozilgan.")


# ---------- guruh qo'shish / o'zgartirish ----------

async def ask_new_group(msg, ctx):
    ctx.chat_data["step"] = "new_group_number"
    await msg.reply_text("Yangi guruh raqamini yozing (masalan: 19).")


async def ask_red(msg, ctx, gid, step):
    ctx.chat_data["step"] = step
    ctx.chat_data["red_for"] = gid
    rows = [[Btn(f"{r}% va past", callback_data=f"r:{r}") for r in RED_CHOICES]]
    await msg.reply_text(f"{gid}-guruh uchun qizil chegara qancha? Tugmani bosing yoki son yozing.\n"
                         "(Yashil — 80% va yuqori, o‘zgarmaydi.)", reply_markup=Kb(rows))


async def save_red(msg, ctx, value):
    if not 0 <= value < GREEN - 1:
        await msg.reply_text(f"Qizil chegara 0 dan {GREEN - 2} gacha bo‘lishi kerak.")
        return
    gid = ctx.chat_data.get("red_for")
    step = ctx.chat_data.get("step")
    groups(ctx).setdefault(gid, {})["red"] = value
    ctx.chat_data["step"] = None
    await msg.reply_text(f"✅ {gid}-guruh: qizil — {value}% va past.")
    if step == "new_group_red" and ctx.chat_data.get("cur"):
        await pick_group(msg, ctx, gid)


# ---------- tugmalar ----------

async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not allowed(update):
        return
    data = q.data
    msg = q.message
    kind, _, val = data.partition(":")
    step = ctx.chat_data.get("step")

    if kind == "s":
        await sum_button(q, ctx, val)
    elif kind == "src":
        fid, _, i = val.partition(":")
        found = ctx.chat_data.get("found") or []
        if fid == str(ctx.chat_data.get("file_id")) and i.isdigit() and int(i) < len(found):
            await msg.reply_text(f"✅ {source_label(found[int(i)])}")
            await pick_source(msg, ctx, int(i))
        else:
            await msg.reply_text("Bu fayl eskirgan. CSV faylni qayta yuboring.")
    elif kind == "g":
        if val == "new":
            await ask_new_group(msg, ctx)
        elif step == "pick_group" and val in groups(ctx):
            await q.edit_message_reply_markup(None)
            await msg.reply_text(f"✅ {val}-guruh")
            await pick_group(msg, ctx, val)
    elif kind == "r" and step in ("new_group_red", "edit_group_red"):
        await q.edit_message_reply_markup(None)
        await save_red(msg, ctx, int(val))
    elif kind == "eg" and val in groups(ctx):
        await ask_red(msg, ctx, val, "edit_group_red")
    elif kind == "dg" and val in groups(ctx):
        await msg.reply_text(f"{val}-guruh ro‘yxatdan olinsinmi?",
                             reply_markup=Kb([[Btn("Ha, olib tashla", callback_data=f"dgy:{val}"),
                                               Btn("Yo‘q", callback_data="x:")]]))
    elif kind == "dgy" and val in groups(ctx):
        groups(ctx).pop(val, None)
        await q.edit_message_text(f"🗑 {val}-guruh olib tashlandi.")
    elif kind == "x":
        await q.edit_message_reply_markup(None)


# ---------- matn ----------

def active(ctx):
    return ctx.chat_data.get("results", {}).get(ctx.chat_data.get("active"))


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    msg = update.message
    text = msg.text.strip()
    if text.startswith("/"):  # /bekor, /rasm
        text = text[1:].split("@")[0].strip()
    step = ctx.chat_data.get("step")
    if text.lower() == "bekor" and (step or sum_active(ctx)):
        ctx.chat_data["step"] = None
        ctx.chat_data.pop("cur", None)
        ctx.chat_data.pop("sum", None)
        await msg.reply_text("Bekor qilindi.")
        return

    if step == "new_group_number":
        m = re.fullmatch(r"(\d{1,4})(?:\s*-?\s*guruh)?", text, re.I)
        if not m:
            await msg.reply_text("Faqat guruh raqamini yozing, masalan: 19")
            return
        gid = m.group(1)
        if gid in groups(ctx):
            if ctx.chat_data.get("cur"):
                await pick_group(msg, ctx, gid)
                return
            await msg.reply_text(f"{gid}-guruh allaqachon bor. Chegarasini /guruhlar orqali o‘zgartirasiz.")
            ctx.chat_data["step"] = None
            return
        await ask_red(msg, ctx, gid, "new_group_red")
        return
    if step in ("new_group_red", "edit_group_red"):
        m = re.fullmatch(r"(\d{1,2})\s*%?", text)
        if not m:
            await msg.reply_text("Son yozing, masalan: 49")
            return
        await save_red(msg, ctx, int(m.group(1)))
        return
    if step == "pick_source":
        m = re.fullmatch(r"(\d{1,4})(?:\s*-?\s*guruh)?", text, re.I)
        hits = [i for i, g in enumerate(ctx.chat_data["found"]) if m and g["number"] == m.group(1)]
        if len(hits) == 1:
            await pick_source(msg, ctx, hits[0])
        else:
            await msg.reply_text("Yuqoridagi tugmalardan guruhni tanlang.")
        return
    if step == "pick_group":
        m = re.fullmatch(r"(\d{1,4})(?:\s*-?\s*guruh)?", text, re.I)
        if m and m.group(1) in groups(ctx):
            await pick_group(msg, ctx, m.group(1))
        elif m:
            await ask_red(msg, ctx, m.group(1), "new_group_red")
        else:
            await msg.reply_text("Tugmalardan guruhni tanlang yoki raqamini yozing.")
        return

    if text.lower().lstrip("/") in ("jamla", "umumiy", "umumiy jadval"):
        await cmd_sum(update, ctx)
        return
    if sum_active(ctx):
        if text.lower() in ("tayyor", "bo'ldi", "bo‘ldi"):
            await sum_finish(msg, ctx)
        else:
            await msg.reply_text("Hozir umumiy jadval yig‘ilyapti: CSV yuboring yoki tugmalardan birini bosing. "
                                 "Chiqish uchun «Bekor qilish».")
        return

    # --- tayyor rasmni tuzatish ---
    m = re.fullmatch(r"(?:guruh\s*)?(\d{1,4})(?:\s*-?\s*guruh)?", text, re.I)
    results = ctx.chat_data.get("results", {})
    if m and m.group(1) in results and ("guruh" in text.lower()):
        ctx.chat_data["active"] = m.group(1)
        await send_result(msg, results[m.group(1)], note=f"{m.group(1)}-guruh tanlandi")
        return

    st = active(ctx)
    if not st:
        await msg.reply_html("Avval ZipGrade CSV faylini yuboring.\n\n" + HELP)
        return
    cmd = edits.parse(text)
    if cmd is None:
        await msg.reply_html("Tushunmadim 🙂 Masalan: <code>Tursunov -3</code>, <code>Murodjon tepaga</code>, "
                             "<code>qizil 49</code>. Hammasi: /yordam")
        return
    if cmd[0] == "show":
        await send_result(msg, st)
        return
    if cmd[0] == "undo":
        if not st["undo"]:
            await msg.reply_text("Qaytariladigan o‘zgarish yo‘q.")
            return
        prev = st["undo"].pop()
        prev["undo"] = st["undo"]
        results[ctx.chat_data["active"]] = prev
        if prev.get("hkey") in ctx.chat_data.get("history", {}):
            ctx.chat_data["history"][prev["hkey"]] = prev
        await send_result(msg, prev, note="↩️ Oxirgi o‘zgarish bekor qilindi")
        return

    if st.get("kind") == "sum" and cmd[0] in ("delta", "set", "add"):
        await msg.reply_html("Umumiy jadvaldagi ballar testlardan olinadi, bu yerda ball o‘zgarmaydi. "
                             "Avval o‘sha testning CSV faylini oddiy holatda yuborib tuzating, keyin /jamla ni qaytadan bosing: "
                             "tuzatilgan ballar o‘zi olinadi.")
        return
    target = st
    snapshot = {k: copy.deepcopy(v) for k, v in st.items() if k != "undo"}
    try:
        note = edits.apply(cmd, st)
    except ValueError as e:
        # boshqa guruhlarda qidirib ko'ramiz
        other = None
        if cmd[0] in ("delta", "set", "move", "remove") and "topilmadi" in str(e):
            for g, s2 in results.items():
                if s2 is not st and s2.get("kind") != "sum" and len(edits.find(s2["students"], cmd[1])) == 1:
                    other = s2
                    break
        if not other:
            await msg.reply_text(str(e))
            return
        target = other
        snapshot = {k: copy.deepcopy(v) for k, v in other.items() if k != "undo"}
        note = edits.apply(cmd, other)
        ctx.chat_data["active"] = other["gid"]
    if cmd[0] == "title":
        target["topic"] = target["title"]  # endi rasmda ham ko'rinadi
    target["undo"].append(snapshot)
    del target["undo"][:-20]
    await send_result(msg, target, note=f"✏️ {note} · {target['gid']}-guruh")


async def on_error(update, ctx: ContextTypes.DEFAULT_TYPE):
    log.error("Xato", exc_info=ctx.error)


# Telegram'dagi «Menu» tugmasida chiqadigan buyruqlar
MENU = [
    ("jamla", "📊 Bir nechta testni bitta jadvalga jamlash"),
    ("bekor", "↩️ Oxirgi o‘zgarishni qaytarish"),
    ("rasm", "🖼 Oxirgi rasmni qayta yuborish"),
    ("fayl", "📎 Rasmni sifatli fayl qilib yuborish"),
    ("guruhlar", "👥 Guruhlar va qizil chegaralar"),
    ("yordam", "❓ Barcha buyruqlar va misollar"),
]


async def set_menu(app):
    try:
        await app.bot.set_my_commands(MENU)
    except Exception:  # noqa: BLE001
        log.exception("Menyu o'rnatilmadi")


def build_app(proxy=None):
    """Bot ilovasini yig'adi (noutbuk ham, PythonAnywhere ham shuni ishlatadi)."""
    token = CFG.get("BOT_TOKEN")
    if not token or "BU_YERGA" in token:
        raise SystemExit("sozlamalar.txt faylida BOT_TOKEN yozilmagan.")
    persistence = PicklePersistence(filepath=os.path.join(HERE, "bot_xotira.pickle"))
    builder = Application.builder().token(token).persistence(persistence)
    if proxy:
        builder = builder.proxy(proxy).get_updates_proxy(proxy)
    app = builder.build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler(["yordam", "help"], cmd_help))
    app.add_handler(CommandHandler("guruhlar", cmd_groups))
    app.add_handler(CommandHandler(["jamla", "umumiy"], cmd_sum))
    app.add_handler(CommandHandler("fayl", cmd_file))
    app.add_handler(CommandHandler(["bekor", "rasm"], on_text))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    return app


def main():
    app = build_app()
    # Python 3.14+ da event loop avtomatik yaratilmaydi — o'zimiz yaratamiz
    asyncio.set_event_loop(asyncio.new_event_loop())
    log.info("Bot ishga tushdi. To'xtatish uchun: Ctrl+C")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
