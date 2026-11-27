"""
Bir marta ishlatiladi (Pydroid'da). Render'da emas.
Chiqqan uzun matnni Render'da SESSION_STRING ga qo'yasiz.
"""
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

API_ID = 12345                    # my.telegram.org
API_HASH = "API_HASH_SHU_YERGA"

with TelegramClient(StringSession(), API_ID, API_HASH) as client:
    print("\nSESSION_STRING (hech kimga bermang):\n")
    print(client.session.save())
