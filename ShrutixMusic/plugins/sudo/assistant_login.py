import asyncio

from pyrogram import filters
from pyrogram.errors import (
    PhoneNumberInvalid,
    PhoneCodeInvalid,
    PhoneCodeExpired,
    SessionPasswordNeeded,
    PasswordHashInvalid,
)
from pyrogram.types import Message

from ShrutixMusic import LOGGER, nand, userbot
from ShrutixMusic.core.call import Shruti
from ShrutixMusic.misc import SUDOERS
from ShrutixMusic.utils.database import (
    delete_assistant_session,
    get_assistant_sessions,
    save_assistant_session,
)


SESSION_TIMEOUT = 300
pending = {}


def _slot_from_text(text: str):
    parts = text.strip().split()
    if len(parts) != 2 or parts[1] not in ("1", "2", "3", "4", "5"):
        return None
    return int(parts[1])


def _cleanup(user_id: int):
    state = pending.pop(user_id, None)
    if state and state.get("client"):
        try:
            asyncio.create_task(state["client"].disconnect())
        except Exception:
            pass


@nand.on_message(filters.command(["addassistant", "assistantlogin"]) & SUDOERS & filters.private)
async def assistant_login_start(client, message: Message):
    slot = _slot_from_text(message.text)
    if slot is None:
        return await message.reply_text(
            "**Usage:** `/addassistant 1` … `/addassistant 5`\n"
            "You will be asked for phone number, OTP and 2FA password (if set)."
        )
    if message.from_user.id in pending:
        return await message.reply_text("You already have a login in progress. Send /cancelassistant first.")
    pending[message.from_user.id] = {"slot": slot, "stage": "phone"}
    await message.reply_text(
        f"**Assistant {slot} login started.**\n\n"
        "1️⃣ Send the phone number now (with country code, e.g. `+91XXXXXXXXXX`).\n"
        "2️⃣ I will send the OTP request to Telegram.\n"
        "3️⃣ Send the OTP code you receive.\n"
        "4️⃣ If 2FA is enabled, send the password.\n\n"
        "Send /cancelassistant to abort."
    )


@nand.on_message(filters.command(["cancelassistant"]) & SUDOERS & filters.private)
async def assistant_login_cancel(client, message: Message):
    if message.from_user.id not in pending:
        return await message.reply_text("No login in progress.")
    _cleanup(message.from_user.id)
    await message.reply_text("❌ Assistant login cancelled.")


@nand.on_message(filters.private & SUDOERS & ~filters.command([
    "start", "help", "addassistant", "assistantlogin", "cancelassistant", "assistantlist",
    "delassistant", "restart", "play", "vplay", "skip", "end", "pause", "resume",
]))
async def assistant_login_step(client, message: Message):
    state = pending.get(message.from_user.id)
    if not state:
        return
    slot = state["slot"]
    stage = state["stage"]
    text = (message.text or "").strip()

    if stage == "phone":
        if not text.startswith("+"):
            return await message.reply_text("Send the phone number with country code, e.g. `+91XXXXXXXXXX`.")
        state["phone"] = text
        from pyrogram import Client

        login_client = Client(
            name=f"assistant_login_{message.from_user.id}",
            api_id=nand.api_id,
            api_hash=nand.api_hash,
            in_memory=True,
        )
        state["client"] = login_client
        await login_client.connect()
        try:
            sent = await login_client.send_code(state["phone"])
            state["phone_code_hash"] = sent.phone_code_hash
            state["stage"] = "otp"
            await message.reply_text(
                "📩 Telegram sent the OTP to that number.\n\n"
                "Send the code here. If Telegram sent it in `1 2 3 4 5` format, send it as `12345`."
            )
        except PhoneNumberInvalid:
            _cleanup(message.from_user.id)
            await message.reply_text("❌ That phone number is invalid. Try /addassistant again.")
        except Exception as exc:
            _cleanup(message.from_user.id)
            await message.reply_text(f"❌ Failed to send OTP: `{type(exc).__name__}` — try again.")
        return

    if stage == "otp":
        code = text.replace(" ", "")
        if not code.isdigit():
            return await message.reply_text("Send the OTP digits only, e.g. `12345`.")
        login_client = state["client"]
        try:
            await login_client.sign_in(state["phone"], state["phone_code_hash"], code)
        except SessionPasswordNeeded:
            state["stage"] = "password"
            return await message.reply_text(
                "🔐 This account has 2FA enabled.\nSend the **password** now (it will not be stored)."
            )
        except (PhoneCodeInvalid, PhoneCodeExpired):
            return await message.reply_text("❌ That code is invalid or expired. Send the correct OTP again.")
        except Exception as exc:
            _cleanup(message.from_user.id)
            return await message.reply_text(
                f"❌ Sign-in failed: `{type(exc).__name__}`. Try /addassistant again."
            )
        await _finish_login(message, state, slot)
        return

    if stage == "password":
        login_client = state["client"]
        try:
            await login_client.check_password(text)
        except PasswordHashInvalid:
            return await message.reply_text("❌ Wrong password. Send it again.")
        except Exception as exc:
            _cleanup(message.from_user.id)
            return await message.reply_text(f"❌ Password check failed: `{type(exc).__name__}`.")
        await _finish_login(message, state, slot)
        return


async def _finish_login(message: Message, state: dict, slot: int):
    login_client = state["client"]
    try:
        me = await login_client.get_me()
        session_string = await login_client.export_session_string()
        await save_assistant_session(slot, session_string, message.from_user.id)
        assistant_me = await userbot.activate(slot, session_string)
        try:
            await Shruti.activate(slot, session_string)
        except Exception as call_exc:
            LOGGER(__name__).error(
                "Assistant %s saved, but PyTgCalls activation failed: %s: %s",
                slot,
                type(call_exc).__name__,
                call_exc,
            )
            try:
                await login_client.disconnect()
            except Exception:
                pass
            pending.pop(message.from_user.id, None)
            await message.reply_text(
                "⚠️ Session saved, but voice-call activation failed.\nUse /restart to load it fully."
            )
            return
        try:
            await login_client.disconnect()
        except Exception:
            pass
        pending.pop(message.from_user.id, None)
        await message.reply_text(
            f"✅ **Assistant {slot} activated** as {assistant_me.first_name} (`{assistant_me.id}`).\n\n"
            "You can use it in a group immediately. The session is stored server-side, not in chat."
        )
    except Exception as exc:
        _cleanup(message.from_user.id)
        await message.reply_text(
            f"❌ Failed to save/activate session: `{type(exc).__name__}`. Try /addassistant again."
        )


@nand.on_message(filters.command(["assistantlist"]) & SUDOERS)
async def assistant_list(client, message: Message):
    docs = await get_assistant_sessions()
    if not docs:
        return await message.reply_text("No dynamic assistant sessions saved yet.")
    lines = ["**Saved assistant sessions:**"]
    for doc in docs:
        added_by = doc.get("added_by", "unknown")
        lines.append(f"• `{doc['slot']}` — added by `{added_by}`")
    lines.append("\nUse /delassistant <slot> to remove one.")
    await message.reply_text("\n".join(lines))


@nand.on_message(filters.command(["delassistant"]) & SUDOERS)
async def assistant_delete(client, message: Message):
    slot = _slot_from_text(message.text)
    if slot is None:
        return await message.reply_text("**Usage:** `/delassistant 1` … `/delassistant 5`")
    removed = await delete_assistant_session(slot)
    if removed:
        await message.reply_text(
            f"🗑 Assistant {slot} removed. Restart the bot to stop using it."
        )
    else:
        await message.reply_text("That slot has no saved session.")
