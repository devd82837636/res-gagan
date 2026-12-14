import os
import tempfile

from pyrogram import filters

import login
from core import Button, Markup, bot, can_manage, private, states
from db import get_user, set_fields, unset_fields, is_premium
from saver import ffmpeg_jpg

PROMPTS = {
    "chat_id": "Chat ID bhejo (-100...). Topic ke liye -100.../TOPIC_ID. Bot aur aap dono wahan admin hone chahiye.",
    "rename": "File name me lagane wala tag bhejo.",
    "caption": "Custom caption bhejo.",
    "replace": "Aise bhejo: 'purana' 'naya'",
    "remove": "Hatane wale words space se alag karke bhejo.",
    "thumb": "Thumbnail wali photo bhejo.",
}

@bot.on_message(filters.command("settings") & private)
async def settings_menu(_, m):
    states.pop(m.from_user.id, None)
    rows = [[("Set Chat ID", "chat_id"), ("Rename Tag", "rename")],
            [("Caption", "caption"), ("Replace Words", "replace")],
            [("Remove Words", "remove"), ("Set Thumbnail", "thumb")],
            [("Remove Thumbnail", "rmthumb"), ("Reset All", "reset")]]
    await m.reply_text("Settings chuno:", reply_markup=Markup(
        [[Button(t, callback_data=f"set:{k}") for t, k in row] for row in rows]))

@bot.on_callback_query(filters.regex(r"^set:"))
async def settings_click(_, q):
    uid, key = q.from_user.id, q.data.split(":", 1)[1]
    if key in ("reset", "rmthumb"):
        await q.message.reply_text(await clear(uid, key))
    elif key in PROMPTS:
        await q.message.reply_text(await ask(uid, key))
    await q.answer()

COMMAND_KEYS = {"setchat": "chat_id", "rename": "rename", "caption": "caption",
                "replace": "replace", "remove": "remove", "setthumb": "thumb"}

async def ask(uid, key):
    await login.abort(uid)
    states[uid] = ("set", key)
    return PROMPTS[key] + "\n/cancel se rok sakte ho."

async def clear(uid, key):
    states.pop(uid, None)
    if key == "reset":
        await unset_fields(uid, "chat_id", "rename", "caption", "replace", "remove", "thumb")
        return "Sab settings reset ho gayi."
    await unset_fields(uid, "thumb")
    return "Thumbnail hata diya."

@bot.on_message(filters.command(list(COMMAND_KEYS)) & private)
async def setting_cmd(_, m):
    """/rename @tag saves at once; /rename alone asks for the value."""
    uid = m.from_user.id
    key = COMMAND_KEYS[m.command[0].lower()]
    parts = (m.text or "").split(maxsplit=1)
    value = parts[1].strip() if len(parts) == 2 else ""
    if value or (key == "thumb" and m.photo):
        states.pop(uid, None)
        return await m.reply_text(await save_setting(m, key, value))
    await m.reply_text(await ask(uid, key))

@bot.on_message(filters.command(["rmthumb", "reset"]) & private)
async def clear_cmd(_, m):
    await m.reply_text(await clear(m.from_user.id, m.command[0].lower()))

async def save_setting(m, key, value=None):
    """Save one setting. Returns the answer text."""
    uid = m.from_user.id
    text = (m.text or "").strip() if value is None else value
    if key == "thumb":
        if not m.photo:
            return "Photo bhejo."
        with tempfile.TemporaryDirectory() as tmp:
            raw = await m.download(file_name=os.path.join(tmp, "raw.jpg"))
            small = await ffmpeg_jpg(raw, os.path.join(tmp, "thumb.jpg"))
            if not small:
                return "Thumbnail nahi ban paya."
            with open(small, "rb") as f:
                await set_fields(uid, thumb=f.read())
        return "Thumbnail save ho gaya."
    if not text:
        return "Text bhejo."
    if key == "chat_id":
        chat, _, topic = text.partition("/")
        if not chat.lstrip("-").isdigit() or (topic and not topic.isdigit()):
            return "Galat ID."
        sender = bot
        if await is_premium(uid):
            sender = await login.get_custom_bot(uid) or bot
        try:
            if not await can_manage(sender, int(chat), uid):
                return "Aap us chat ke admin nahi ho."
        except Exception as e:
            return f"Chat check fail (bot ko admin banao): {e}"
        await set_fields(uid, chat_id=text)
    elif key == "replace":
        parts = text.split("'")
        if len(parts) != 5 or not parts[1]:
            return "Format galat hai. Aise: 'purana' 'naya'"
        doc = await get_user(uid)
        pairs = [p for p in doc.get("replace", []) if p[0] != parts[1]]
        await set_fields(uid, replace=pairs + [[parts[1], parts[3]]])
    elif key == "remove":
        doc = await get_user(uid)
        await set_fields(uid, remove=sorted(set(doc.get("remove", []) + text.split())))
    else:
        await set_fields(uid, **{key: text[:60 if key == "rename" else 800]})
    return "Save ho gaya."
