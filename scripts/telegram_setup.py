"""Turn Telegram on or off. Opened by telegram.bat.

    python scripts/telegram_setup.py          sign April's account in and choose who she answers
    python scripts/telegram_setup.py off      sign it out
"""

import asyncio
import getpass
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PAIRING_SECONDS = 600

BEFORE = """This lets you chat with April, send her voice notes and call her in Telegram.

April needs a Telegram account of her own, with a phone number that isn't yours:
Telegram can't call your own account, and its bots can't take calls.

Before you go on:
  1. Make that account in the Telegram app, with the second number.
  2. Signed in as that account, open https://my.telegram.org > API development tools
     and create an app. Any name will do. It shows an API ID and an API hash.

Good to know:
  - Telegram watches accounts used through apps like this one, and may ban them.
    Don't use an account you can't lose.
  - Whoever can use YOUR Telegram can control this PC through April. Turn on
    two-step verification, and a passcode in the Telegram app.
"""


def ask_api():
    while True:
        api_id = input("API ID: ").strip()
        api_hash = getpass.getpass("API hash (it stays hidden while you type or paste): ").strip()
        if re.fullmatch(r"\d{1,10}", api_id) and re.fullmatch(r"[0-9a-fA-F]{32}", api_hash):
            return int(api_id), api_hash
        print("The ID is a number, and the hash has 32 letters and digits. Try again.\n")


async def pair(client, code, seconds=PAIRING_SECONDS):
    """Wait for the code. Its sender becomes the only person April answers."""

    from telethon import events

    found = asyncio.get_running_loop().create_future()

    async def on_message(event):
        if event.is_private and not event.out and event.raw_text.strip() == code and not found.done():
            sender = await event.get_sender()
            if sender is not None and not sender.bot and not event.message.fwd_from and not found.done():
                found.set_result(sender)

    client.add_event_handler(on_message, events.NewMessage(incoming=True))
    return await asyncio.wait_for(found, seconds)


async def turn_on():
    from api import telegram
    from telethon.errors import RPCError

    api_id, api_hash = ask_api()
    client = telegram.make_client(api_id, api_hash)
    signed_in = paired = False
    try:
        await client.start(
            phone=lambda: input("April's phone number, with country code (like +44...): ").strip(),
            code_callback=lambda: input("The code Telegram sent to April's account: ").strip(),
            password=lambda: getpass.getpass("April's two-step verification password (hidden): "),
        )
        signed_in = True
        me = await client.get_me()
        code = f"{secrets.randbelow(10**8):08d}"
        print("\nSigned in. Now, on your phone with YOUR OWN Telegram account, send this message")
        print(f"to April's account ({'@' + me.username if me.username else '+' + str(me.phone)}):\n")
        print(f"    {code}\n")
        print("Waiting up to 10 minutes...")
        owner = await pair(client, code)
        telegram.save_settings({
            "api_id": api_id, "api_hash": api_hash, "session": client.session.save(),
            "owner": owner.id, "owner_hash": owner.access_hash,
        })
        paired = True
        await client.send_message(owner, "Hello. From now on I answer you here, and nobody else.")
        print(f"\nDone. April answers only {owner.first_name or 'you'}.")
        print("If JARVIS is running, she is there in a few seconds. Otherwise, start JARVIS.")
        return 0
    except asyncio.TimeoutError:
        print("\nThe code didn't arrive. Run telegram.bat again to retry.")
    except (RPCError, ValueError, RuntimeError, ConnectionError) as problem:
        print(f"\nTelegram said: {problem}")
    finally:
        # A sign-in that nothing uses must not stay open.
        if signed_in and not paired:
            await client.log_out()
        await client.disconnect()
    return 1


async def turn_off():
    from api import telegram

    settings = telegram.load_settings()
    telegram.forget_settings()
    if settings is None:
        print("Telegram is off.")
        return 0
    client = telegram.make_client(settings["api_id"], settings["api_hash"], settings["session"])
    try:
        await client.connect()
        await client.log_out()
        print("Telegram is off, and April's account is signed out of this PC.")
    except Exception as problem:
        print(f"Telegram is off on this PC, but April's account couldn't be signed out ({type(problem).__name__}).")
        print("To finish, open Settings > Devices in her Telegram app and end the JARVIS session.")
    finally:
        await client.disconnect()
    return 0


def main(arguments):
    try:
        import pytgcalls  # noqa: F401
        import telethon  # noqa: F401
    except ImportError:
        print("Part of this isn't installed yet. Run setup.bat, then telegram.bat again.")
        return 1
    if arguments == ["off"]:
        return asyncio.run(turn_off())

    from api import telegram

    if telegram.load_settings():
        print("Telegram is already on. To change the account or the owner, run this first: telegram.bat off")
        return 0
    print(BEFORE)
    return asyncio.run(turn_on())


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (KeyboardInterrupt, EOFError):
        sys.exit(1)
