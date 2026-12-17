"""ZipGrade natijalari uchun Telegram bot.

CSV yuborasiz -> bot guruh va sarlavhani so'raydi -> ota-onalar uchun rasm chiqaradi.
Keyin oddiy matn bilan tuzatish mumkin: 'Tursunov -3', 'Murodjon tepaga', 'qizil 49'.
"""
import asyncio
import copy
import logging
import os
import re

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram import Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, PicklePersistence, filters)

import edits
from render import render_png
from zipgrade import paragraphs, parse_export

HERE = os.path.dirname(os.path.abspath(__file__))
GREEN = 80  # yashil chegara o'zgarmaydi
DEFAULT_GROUPS = {"14": {"red": 59}, "17": {"red": 49}, "18": {"red": 49}}
DEFAULT_SUBJECTS = ["Botanika", "Zoologiya"]
RED_CHOICES = [49, 59, 60]

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bot")

HELP = (
    "📄 ZipGrade’dan eksport qilingan CSV faylni yuboring — men guruh va sarlavhani so‘rayman va rasm chiqaraman.\n\n"
    "Rasm chiqqandan keyin shunchaki yozing:\n"
    "• <code>Tursunov -3</code> — balldan ayirish\n"
    "• <code>Begzod +2</code> — ball qo‘shish\n"
    "• <code>Baxtiyorova 0</code> — ballni aniq qo‘yish\n"
    "• <code>Murodjon tepaga</code> / <code>Murodjon pastga</code> — bitta joyga siljitish\n"
    "• <code>+Baxtiyorova Marjona 0</code> — ro‘yxatga yangi o‘quvchi\n"
    "• <code>o‘chir Tursunov</code> — ro‘yxatdan olish\n"
    "• <code>qizil 49</code> — shu rasmdagi qizil chegarani o‘zgartirish\n"
    "• <code>sarlavha Zoologiya: Hasharotlar</code>\n"
    "• <code>sana 18.12.2026</code>\n"
    "• <code>17-guruh</code> — bir nechta guruh bo‘lsa, boshqasiga o‘tish\n"
    "• <code>bekor</code> — oxirgi o‘zgarishni qaytarish\n\n"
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


def subjects(ctx):
    return ctx.bot_data.setdefault("subjects", list(DEFAULT_SUBJECTS))


def sort_key(g):
    return (0, int(g)) if g.isdigit() else (1, g)


# ---------- rasm ----------

def make_png(st):
    sub = f"{st['gid']}-guruh · test natijalari"
    if st.get("date"):
        sub += f" · {st['date']}"
    sub += f" · {st['questions']} savol"
    return render_png(st["students"], st["title"], sub, st["max"], st["red"], GREEN)


async def send_result(msg, st, caption=None):
    await msg.reply_photo(photo=make_png(st), caption=caption)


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
    name = f"{st['gid']}-guruh_{(st.get('date') or 'natija').replace('.', '-')}.png"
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
    ctx.chat_data["queue"] = found
    ctx.chat_data["prev"] = None
    if len(found) > 1:
        names = ", ".join(f"{g['class']} ({len(g['students'])})" for g in found)
        await update.message.reply_text(f"Faylda {len(found)} ta guruh bor: {names}. Har birini alohida so‘rayman.")
    await ask_group(update.message, ctx)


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
    prev = ctx.chat_data.get("prev")
    if prev:
        ctx.chat_data["step"] = "same_title"
        await msg.reply_text(f"Sarlavha oldingidek bo‘lsinmi?\n«{prev}»",
                             reply_markup=Kb([[Btn("Ha", callback_data="st:y"), Btn("Boshqa", callback_data="st:n")]]))
        return
    await ask_title(msg, ctx)


async def ask_title(msg, ctx):
    cur = ctx.chat_data["cur"]
    par = paragraphs(cur["quiz"])
    opts = [f"{s}: {par}" for s in subjects(ctx)[:4]] + [par] if par else [cur["quiz"]]
    opts = [o for i, o in enumerate(opts) if o and o not in opts[:i]]
    ctx.chat_data["title_opts"] = opts
    ctx.chat_data["step"] = "title"
    rows = [[Btn(o, callback_data=f"t:{i}")] for i, o in enumerate(opts)]
    await msg.reply_text("Rasm sarlavhasi qanday bo‘lsin? Tugmani bosing yoki o‘zingiz yozing "
                         "(masalan: Zoologiya: Hasharotlar).", reply_markup=Kb(rows))


async def set_title(msg, ctx, title):
    title = title.strip()[:80]
    if ":" in title:
        subj = title.split(":", 1)[0].strip()
        if subj and not subj.startswith("§"):
            lst = subjects(ctx)
            if subj in lst:
                lst.remove(subj)
            lst.insert(0, subj)
            del lst[8:]
    ctx.chat_data["prev"] = title
    await finish(msg, ctx, title)


async def finish(msg, ctx, title):
    cur = ctx.chat_data["cur"]
    gid = cur["gid"]
    st = {
        "gid": gid, "title": title, "date": cur["date"], "questions": cur["questions"],
        "max": cur["max"] or cur["questions"], "red": groups(ctx)[gid]["red"],
        "students": cur["students"], "undo": [],
    }
    ctx.chat_data.setdefault("results", {})[gid] = st
    ctx.chat_data["active"] = gid
    ctx.chat_data["step"] = None
    ctx.chat_data.pop("cur", None)
    queue = ctx.chat_data.get("queue", [])
    if queue:
        queue.pop(0)
    await send_result(msg, st, caption=f"{gid}-guruh · qizil: {st['red']}% va past")
    if queue:
        await ask_group(msg, ctx)
    elif not ctx.chat_data.get("hinted"):
        ctx.chat_data["hinted"] = True
        await msg.reply_html("Tuzatish uchun shunchaki yozing, masalan <code>Tursunov -3</code>, "
                             "<code>Murodjon tepaga</code> yoki <code>qizil 49</code>. Barcha buyruqlar: /yordam")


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

    if kind == "g":
        if val == "new":
            await ask_new_group(msg, ctx)
        elif step == "pick_group" and val in groups(ctx):
            await q.edit_message_reply_markup(None)
            await msg.reply_text(f"✅ {val}-guruh")
            await pick_group(msg, ctx, val)
    elif kind == "st" and step == "same_title":
        await q.edit_message_reply_markup(None)
        if val == "y":
            await finish(msg, ctx, ctx.chat_data["prev"])
        else:
            await ask_title(msg, ctx)
    elif kind == "t" and step == "title":
        opts = ctx.chat_data.get("title_opts", [])
        if val.isdigit() and int(val) < len(opts):
            await q.edit_message_reply_markup(None)
            await set_title(msg, ctx, opts[int(val)])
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
    step = ctx.chat_data.get("step")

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
    if step == "pick_group":
        m = re.fullmatch(r"(\d{1,4})(?:\s*-?\s*guruh)?", text, re.I)
        if m and m.group(1) in groups(ctx):
            await pick_group(msg, ctx, m.group(1))
        elif m:
            await ask_red(msg, ctx, m.group(1), "new_group_red")
        else:
            await msg.reply_text("Tugmalardan guruhni tanlang yoki raqamini yozing.")
        return
    if step == "title":
        await set_title(msg, ctx, text)
        return
    if step == "same_title":
        await set_title(msg, ctx, text)
        return

    # --- tayyor rasmni tuzatish ---
    m = re.fullmatch(r"(?:guruh\s*)?(\d{1,4})(?:\s*-?\s*guruh)?", text, re.I)
    results = ctx.chat_data.get("results", {})
    if m and m.group(1) in results and ("guruh" in text.lower()):
        ctx.chat_data["active"] = m.group(1)
        await send_result(msg, results[m.group(1)], caption=f"{m.group(1)}-guruh tanlandi")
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
        results[st["gid"]] = prev
        await send_result(msg, prev, caption="↩️ Oxirgi o‘zgarish bekor qilindi")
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
                if g != st["gid"] and len(edits.find(s2["students"], cmd[1])) == 1:
                    other = s2
                    break
        if not other:
            await msg.reply_text(str(e))
            return
        target = other
        snapshot = {k: copy.deepcopy(v) for k, v in other.items() if k != "undo"}
        note = edits.apply(cmd, other)
        ctx.chat_data["active"] = other["gid"]
    target["undo"].append(snapshot)
    del target["undo"][:-20]
    await send_result(msg, target, caption=f"✏️ {note} · {target['gid']}-guruh")


async def on_error(update, ctx: ContextTypes.DEFAULT_TYPE):
    log.error("Xato", exc_info=ctx.error)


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
    app.add_handler(CommandHandler("fayl", cmd_file))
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
