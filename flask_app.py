"""PythonAnywhere uchun: Telegram xabarlarni shu veb-ilovaga yuboradi (webhook).

Bir marta brauzerda https://<login>.pythonanywhere.com/ ni oching — webhook o'rnatiladi.
"""
import asyncio
import hashlib
import logging
import os

from flask import Flask, abort, request
from telegram import Update

import bot

log = logging.getLogger("flask_app")

# Bepul akkauntlarda tashqi internetga faqat shu proksi orqali chiqiladi
PROXY = "http://proxy.server:3128" if os.environ.get("PYTHONANYWHERE_DOMAIN") or os.environ.get("PYTHONANYWHERE_SITE") else None
TOKEN = bot.CFG.get("BOT_TOKEN", "")
SECRET = hashlib.sha256(TOKEN.encode()).hexdigest()[:32]
HOOK_PATH = f"/hook/{SECRET}"

app = Flask(__name__)

@app.route("/ping")
def ping():
    return "ok"
    
_loop = asyncio.new_event_loop()
asyncio.set_event_loop(_loop)
_tg = None


def tg():
    global _tg
    if _tg is None:
        a = bot.build_app(proxy=PROXY)
        _loop.run_until_complete(a.initialize())
        _loop.run_until_complete(bot.set_menu(a))
        _tg = a
    return _tg


@app.get("/")
def home():
    if not TOKEN or "BU_YERGA" in TOKEN:
        return "❌ sozlamalar.txt da BOT_TOKEN yozilmagan.", 500
    a = tg()
    url = request.host_url.replace("http://", "https://").rstrip("/") + HOOK_PATH
    info = _loop.run_until_complete(a.bot.get_webhook_info())
    if info.url != url:
        _loop.run_until_complete(a.bot.set_webhook(url=url, secret_token=SECRET,
                                                   allowed_updates=Update.ALL_TYPES,
                                                   drop_pending_updates=False))
        info = _loop.run_until_complete(a.bot.get_webhook_info())
    me = a.bot.username
    text = f"✅ Bot ishlayapti: @{me}<br>Webhook ulangan."
    if info.last_error_message:
        text += f"<br>Oxirgi xato: {info.last_error_message}"
    return f"<html><body style='font-family:sans-serif;font-size:20px'>{text}</body></html>"


@app.post(HOOK_PATH)
def hook():
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != SECRET:
        abort(403)
    a = tg()
    update = Update.de_json(request.get_json(force=True), a.bot)

    async def go():
        await a.process_update(update)
        await a.update_persistence()

    try:
        _loop.run_until_complete(go())
    except Exception:  # noqa: BLE001 — Telegram qayta-qayta yubormasligi uchun baribir 200 qaytaramiz
        log.exception("Xabarni qayta ishlashda xato")
    return "ok"
