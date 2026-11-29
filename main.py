import os
import re
import sys
import time
import asyncio

from telethon import TelegramClient, events, Button
from telethon.sessions import StringSession

# ---------- SOZLAMALAR ----------
REQUIRED = ["API_ID", "API_HASH", "BOT_TOKEN", "SESSION_STRING", "KARTA_RAQAM", "KARTA_EGASI"]
missing = [k for k in REQUIRED if not os.environ.get(k)]
if missing:
    print("YETISHMAYAPTI:", ", ".join(missing), flush=True)
    sys.exit(1)

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"].strip()
BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
SESSION_STRING = os.environ["SESSION_STRING"].strip()
KARTA_RAQAM = os.environ["KARTA_RAQAM"]
KARTA_EGASI = os.environ["KARTA_EGASI"]

MIN_SUMMA = 1000
MAX_SUMMA = 10_000_000
AMAL_QILISH = 15 * 60  # 15 daqiqa

# Qaysi botlardan kelgan xabarlar o'qiladi (username ichida shu so'z bo'lsa)
BOT_KALITLARI = ("humo", "xabar", "uzcard")

userbot = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)
bot = TelegramClient(StringSession(), API_ID, API_HASH)

# ---------- BUYURTMALAR (xotirada) ----------
orders = {}          # summa -> {"user_id":..., "expires":...}
user_state = {}      # user_id -> "summa_kutish"
balances = {}        # user_id -> balans (so'm)
lock = asyncio.Lock()


def tozala():
    now = time.time()
    for s in [s for s, o in orders.items() if o["expires"] < now]:
        del orders[s]


def noyob_summa(base):
    tozala()
    if base not in orders:
        return base
    for q in range(1, 100):
        if base + q not in orders:
            return base + q
    return None


def fmt(n):
    return f"{n:,}".replace(",", " ")


# ---------- SUMMANI AJRATISH ----------
def son_ol(s):
    s = s.replace("\u00a0", " ").replace(" ", "").strip()
    if not s:
        return None
    if "." in s and "," in s:
        if s.rfind(".") > s.rfind(","):
            s = s.replace(",", "")
        else:
            s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        a, b = s.rsplit(",", 1)
        s = a.replace(",", "") + ("." + b if len(b) == 2 else b)
    elif "." in s:
        a, b = s.rsplit(".", 1)
        s = a.replace(".", "") + ("." + b if len(b) == 2 else b)
    try:
        return int(float(s))
    except ValueError:
        return None


def summa_top(text):
    pats = [
        r"➕\s*([\d][\d\s\u00a0.,]*)",
        r"([\d][\d\s\u00a0.,]*)\s*(?:UZS|uzs|so['‘’`ʻ]?m|сум)",
    ]
    for p in pats:
        m = re.search(p, text)
        if m:
            v = son_ol(m.group(1))
            if v:
                return v
    return None


def kirim_mi(text):
    t = text.lower()
    if "➖" in text:
        return False
    belgilar = ("➕", "пополн", "kirim", "tushum", "to'ldirish", "popolnenie")
    return any(b in t for b in belgilar)


# ---------- USERBOT: to'lov xabarini o'qish ----------
@userbot.on(events.NewMessage(incoming=True, func=lambda e: e.is_private))
async def tolov_keldi(event):
    try:
        sender = await event.get_sender()
        uname = (getattr(sender, "username", "") or "").lower()
        is_bot = bool(getattr(sender, "bot", False))
        text = event.raw_text or ""
        if not is_bot or not any(k in uname for k in BOT_KALITLARI):
            return

        print("KELDI:", uname, repr(text[:200]), flush=True)
        if not kirim_mi(text):
            return

        summa = summa_top(text)
        print("SUMMA:", summa, flush=True)
        if not summa:
            return

        async with lock:
            tozala()
            order = orders.pop(summa, None)
        if not order:
            print("BUYURTMA TOPILMADI:", summa, flush=True)
            return

        uid = order["user_id"]
        balances[uid] = balances.get(uid, 0) + summa
        await bot.send_message(
            uid,
            f"✅ To'lovingiz qabul qilindi!\n💰 Summa: {fmt(summa)} so'm\n"
            f"💼 Balansingiz: {fmt(balances[uid])} so'm",
        )
        print("TOLOV QABUL:", summa, order["user_id"], flush=True)
    except Exception as e:
        print("XATO (tolov_keldi):", repr(e), flush=True)


# ---------- BOT: mijoz bilan ishlash ----------
ASOSIY_TUGMA = [
    [Button.text("💳 To'lov qilish", resize=True)],
    [Button.text("💰 Balans", resize=True)],
]


@bot.on(events.NewMessage(pattern="/start"))
async def start(event):
    user_state.pop(event.sender_id, None)
    await event.respond("Xush kelibsiz! To'lov qilish uchun tugmani bosing 👇", buttons=ASOSIY_TUGMA)


@bot.on(events.NewMessage(incoming=True))
async def xabar(event):
    text = (event.raw_text or "").strip()
    uid = event.sender_id
    if text.startswith("/"):
        return

    if text == "💰 Balans":
        user_state.pop(uid, None)
        await event.respond(
            f"💼 Balansingiz: {fmt(balances.get(uid, 0))} so'm", buttons=ASOSIY_TUGMA
        )
        return

    if text == "💳 To'lov qilish":
        user_state[uid] = "summa_kutish"
        await event.respond(
            f"Summani yozing (so'mda).\nMinimal: {fmt(MIN_SUMMA)}, maksimal: {fmt(MAX_SUMMA)}"
        )
        return

    if user_state.get(uid) != "summa_kutish":
        await event.respond("To'lov qilish uchun tugmani bosing 👇", buttons=ASOSIY_TUGMA)
        return

    digits = re.sub(r"[\s,.]", "", text)
    if not digits.isdigit():
        await event.respond("Faqat raqam yozing. Masalan: 5000")
        return
    base = int(digits)
    if base < MIN_SUMMA or base > MAX_SUMMA:
        await event.respond(f"Summa {fmt(MIN_SUMMA)} dan {fmt(MAX_SUMMA)} gacha bo'lishi kerak.")
        return

    async with lock:
        # eski buyurtmasini o'chiramiz
        for s in [s for s, o in orders.items() if o["user_id"] == uid]:
            del orders[s]
        summa = noyob_summa(base)
        if summa is None:
            await event.respond("Hozir band, birozdan keyin urinib ko'ring.")
            return
        orders[summa] = {"user_id": uid, "expires": time.time() + AMAL_QILISH}

    user_state.pop(uid, None)
    await event.respond(
        "💳 To'lov ma'lumotlari:\n\n"
        f"Karta: `{KARTA_RAQAM}`\n"
        f"Egasi: {KARTA_EGASI}\n"
        f"💰 O'tkazing: **{fmt(summa)} so'm**\n\n"
        "⚠️ Aynan shu summani o'tkazing (tiyinigacha).\n"
        "⏳ Buyurtma 15 daqiqa amal qiladi.",
        buttons=ASOSIY_TUGMA,
    )


# ---------- Render uchun kichik HTTP server ----------
async def http_handle(reader, writer):
    try:
        await reader.read(1024)
        body = b"OK"
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 2\r\nConnection: close\r\n\r\n" + body
        )
        await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()


async def main():
    port = int(os.environ.get("PORT", "10000"))
    await asyncio.start_server(http_handle, "0.0.0.0", port)

    await userbot.connect()
    if not await userbot.is_user_authorized():
        print(
            "XATO: SESSION_STRING yaroqsiz yoki bekor qilingan. "
            "gen_session.py bilan yangisini oling va Render Environment'ga qo'ying.",
            flush=True,
        )
        sys.exit(1)
    await bot.start(bot_token=BOT_TOKEN)

    me = await userbot.get_me()
    print("Ishga tushdi... Userbot akkaunt:", me.first_name, me.id, flush=True)

    await asyncio.gather(
        userbot.run_until_disconnected(),
        bot.run_until_disconnected(),
    )


if __name__ == "__main__":
    asyncio.run(main())
