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
    if key == "reset":
        await unset_fields(uid, "chat_id", "rename", "caption", "replace", "remove", "thumb")
        await q.message.reply_text("Sab settings reset ho gayi.")
    elif key == "rmthumb":
        await unset_fields(uid, "thumb")
        await q.message.reply_text("Thumbnail hata diya.")
    elif key in PROMPTS:
        await login.abort(uid)
        states[uid] = ("set", key)
        await q.message.reply_text(PROMPTS[key] + "\n/cancel se rok sakte ho.")
    await q.answer()

async def save_setting(m, key):
    """Handle the reply to a settings prompt. Returns the answer text."""
    uid, text = m.from_user.id, (m.text or "").strip()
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
