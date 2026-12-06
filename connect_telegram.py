"""
connect_telegram.py — Run this ONCE before starting the server to authorize
the Telethon session.  It will prompt for your phone number OTP / 2FA.

Usage:
    python connect_telegram.py
"""
import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

load_dotenv()

API_ID   = int(os.environ["TELEGRAM_API_ID"])
API_HASH = os.environ["TELEGRAM_API_HASH"]
PHONE    = os.environ.get("TELEGRAM_PHONE", "")
SESSION  = os.environ.get("TELEGRAM_SESSION_NAME", "televault")


async def main():
    client = TelegramClient(SESSION, API_ID, API_HASH)
    await client.connect()

    if not await client.is_user_authorized():
        print(f"[*] Authorizing for phone: {PHONE}")
        await client.send_code_request(PHONE)
        code = input("Enter the OTP from Telegram: ").strip()
        try:
            await client.sign_in(PHONE, code)
        except SessionPasswordNeededError:
            pw = input("2FA password: ").strip()
            await client.sign_in(password=pw)

    me = await client.get_me()
    print(f"[✓] Logged in as: {me.first_name} (@{me.username})")

    # Quick sanity: check we can reach the public channel
    pub_id_str = os.environ.get("TELEGRAM_PUBLIC_CHANNEL_ID", "0")
    if pub_id_str and pub_id_str != "0":
        try:
            entity = await client.get_entity(int(pub_id_str))
            print(f"[✓] Public channel: {getattr(entity, 'title', entity.id)}")
        except Exception as e:
            print(f"[!] Could not reach public channel {pub_id_str}: {e}")

    await client.disconnect()
    print(f"[✓] Session saved as '{SESSION}.session' — you can now run: python main.py")


if __name__ == "__main__":
    asyncio.run(main())
