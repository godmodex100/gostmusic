import time

from pyrogram import filters
from pyrogram.enums import ChatMemberStatus, ParseMode
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
from ShrutixMusic import nand
from ShrutixMusic.utils.database import is_started_user, mark_started_user


PREFIXES = (".", "/", ",", "!")
COOLDOWN_SECONDS = 60
_last_warn = {}


@nand.on_message(
    filters.group
    & filters.incoming
    & ~filters.service
    & ~filters.via_bot
    & filters.text
)
async def start_gate(client, message: Message):
    user = message.from_user
    if not user or user.is_bot or user.is_self:
        return
    text = (message.text or "").strip()
    if not text or text[0] not in PREFIXES:
        return
    if await is_started_user(user.id):
        return
    try:
        member = await client.get_chat_member(message.chat.id, user.id)
        if member.status in (
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.OWNER,
        ):
            return
    except Exception:
        pass
    now = time.time()
    if now - _last_warn.get(user.id, 0) < COOLDOWN_SECONDS:
        return
    _last_warn[user.id] = now
    await message.reply_text(
        f"🚫 {user.mention}, you haven't started the bot yet!\n"
        "Tap the button below, press <b>Start</b> in my DM, then try again.",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("🔗 Start the Bot", url=f"https://t.me/{config.BOT_USERNAME}")]]
        ),
        parse_mode=ParseMode.HTML,
    )


@nand.on_message(filters.command(["start"]) & filters.private)
async def gate_mark_started(client, message: Message):
    if message.from_user:
        await mark_started_user(message.from_user.id)
