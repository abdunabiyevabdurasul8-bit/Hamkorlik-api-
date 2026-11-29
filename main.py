"""
Telegram bot + avto to'lov (istalgan summa) - Render uchun.
Hamma sozlama Render "Environment" bo'limidan olinadi.
"""
import os
import re
import time
import random
import asyncio
from telethon import TelegramClient, events, Button
from telethon.sessions import StringSession

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["BOT_TOKEN"]
SESSION_STRING = os.environ["SESSION_STRING"]

KARTA_RAQAM = os.environ.get("KARTA_RAQAM", "9860 6067 6078 9275")
KARTA_EGASI = os.environ.get("KARTA_EGASI", "A.Abdurasul")
MIN_SUMMA = int(os.environ.get("MIN_SUMMA", "1000"))
MAX_SUMMA = int(os.environ.get("MAX_SUMMA", "10000000"))
TOLOV_BOTLARI = [x.strip() for x in
                 os.environ.get("TOLOV_BOTLARI", "CardXabarBot,HUMOcardbot").split(",")]
ORDER_VAQTI = 15 * 60

orders = []             # {"user_id", "summa", "created", "status"}
kutayotganlar = set()


def fmt(n):
    return f"{n:,}".replace(",", " ")


def faol(o):
    return o["status"] == "kutilmoqda" and time.time() - o["created"] < ORDER_VAQTI


def buyurtma_yarat(user_id, asosiy):
    orders[:] = [o for o in orders if time.time() - o["created"] < 24 * 3600]
    for o in orders:
        if o["user_id"] == user_id and o["status"] == "kutilmoqda":
            o["status"] = "bekor"
    band = {o["summa"] for o in orders if faol(o)}
    summa = asosiy
    if summa in band:
        for _ in range(100):
            summa = asosiy + random.randint(1, 99)
            if summa not in band:
                break
        else:
            return None
    orders.append({"user_id": user_id, "summa": summa,
                   "created": time.time(), "status": "kutilmoqda"})
    return summa


def summani_ajrat(matn):
    low = matn.lower()
    if "➖" in matn or "списание" in low or "chiqim" in low:
        return None
    m = re.search(r"([\d][\d\s.,]*)\s*(?:UZS|so['’ʻ]?m|сум)", matn, re.I)
    if not m:
        return None
    s = m.group(1).strip().replace(" ", "")
    if re.search(r",\d{1,2}$", s):
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return int(float(s))
    except ValueError:
        return None


async def health_server():
    """Render Web Service port kutadi. Background Worker bo'lsa kerak emas."""
    port = os.environ.get("PORT")
    if not port:
        return

    async def handle(reader, writer):
        try:
            await reader.read(1024)
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
            await writer.drain()
        finally:
            writer.close()

    server = await asyncio.start_server(handle, "0.0.0.0", int(port))
    async with server:
        await server.serve_forever()


async def main():
    user = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)
    bot = TelegramClient(StringSession(), API_ID, API_HASH)

    async def tolov_tasdiqlandi(user_id, summa):
        # >>> To'lov tushganda nima bo'lishini SHU YERDA yozing <<<
        await bot.send_message(
            user_id, f"✅ To'lovingiz qabul qilindi: {fmt(summa)} so'm")
        print("To'landi:", user_id, summa, flush=True)

    async def start(event):
        kutayotganlar.discard(event.sender_id)
        await event.respond(
            "Assalomu alaykum! To'lov qilish uchun tugmani bosing.",
            buttons=[Button.inline("💳 To'lov qilish", b"pay")])

    async def pay(event):
        kutayotganlar.add(event.sender_id)
        await event.respond(
            f"💰 To'lov summasini yozing (so'mda).\n"
            f"Eng kam: {fmt(MIN_SUMMA)}, eng ko'p: {fmt(MAX_SUMMA)}")

    async def summa_keldi(event):
        uid = event.sender_id
        if uid not in kutayotganlar:
            return
        matn = (event.raw_text or "").strip()
        if matn.startswith("/"):
            return
        raqam = re.sub(r"[\s,.]", "", matn)
        if not raqam.isdigit():
            await event.respond("Iltimos, faqat raqam yozing. Masalan: 5000")
            return
        asosiy = int(raqam)
        if asosiy < MIN_SUMMA or asosiy > MAX_SUMMA:
            await event.respond(
                f"Summa {fmt(MIN_SUMMA)} dan {fmt(MAX_SUMMA)} gacha bo'lsin.")
            return
        summa = buyurtma_yarat(uid, asosiy)
        if not summa:
            await event.respond("Hozir band, bir necha daqiqadan keyin urinib ko'ring.")
            return
        kutayotganlar.discard(uid)
        izoh = ""
        if summa != asosiy:
            izoh = (f"\n⚠️ Bu summani boshqa mijoz ham kutayotgani uchun "
                    f"{fmt(summa)} so'm to'lang.")
        await event.respond(
            f"💳 Karta: `{KARTA_RAQAM}`\n👤 {KARTA_EGASI}\n\n"
            f"💰 Aynan shu summani o'tkazing: **{fmt(summa)} so'm**{izoh}\n"
            f"⏳ Vaqt: 15 daqiqa\n\n"
            f"Summa aynan bir xil bo'lishi shart, aks holda to'lov "
            f"avtomatik tasdiqlanmaydi.")

    async def yangi_xabar(event):
        summa = summani_ajrat(event.raw_text or "")
        if not summa:
            return
        for o in orders:
            if o["summa"] == summa and faol(o):
                o["status"] = "tolandi"
                await tolov_tasdiqlandi(o["user_id"], summa)
                return

    bot.add_event_handler(start, events.NewMessage(pattern="/start"))
    bot.add_event_handler(pay, events.CallbackQuery(data=b"pay"))
    bot.add_event_handler(summa_keldi,
                          events.NewMessage(incoming=True, func=lambda e: e.is_private))
    user.add_event_handler(yangi_xabar, events.NewMessage(from_users=TOLOV_BOTLARI))

    await user.connect()
    if not await user.is_user_authorized():
        raise SystemExit("SESSION_STRING yaroqsiz. gen_session.py bilan qayta oling.")
    await bot.start(bot_token=BOT_TOKEN)
    print("Ishga tushdi...", flush=True)
    await asyncio.gather(user.run_until_disconnected(),
                         bot.run_until_disconnected(),
                         health_server())


asyncio.run(main())
