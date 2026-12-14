import os
import tempfile

from pyrogram import filters

import login
from core import Button, Markup, bot, can_manage, private, states
from db import get_user, set_fields, unset_fields, is_premium
from saver import ffmpeg_jpg

PROMPTS = {
    "set_chat": "Chat ID bhejo (-100...). Topic ke liye -100.../TOPIC_ID. Bot aur aap dono wahan admin hone chahiye.",
    "rename": "File name me lagane wala tag bhejo.",
    "set_footer": "Footer text bhejo.",
    "set_replace": "Aise bhejo: OLD | NEW",
    "set_delete": "Caption se hatane wala text bhejo.",
    "setthumb": "Thumbnail wali photo bhejo.",
}
REMOVERS = ["remove_chat", "remove_footer", "rmthumb", "reset"]

def rules_list(doc, key):
    if key == "replace":
        rows = [f"{old} -> {new}" for old, new in doc["replace"]]
    else:
        rows = doc["delete_words"]
    return "\n".join(rows) or "Koi rule nahi."

async def ask(uid, key):
    await login.abort(uid)
    states[uid] = ("set", key)
    return PROMPTS[key] + "\n/cancel se rok sakte ho."

async def clear(uid, key):
    states.pop(uid, None)
    if key == "reset":
        await unset_fields(uid, "target_chat", "rename", "footer", "replace",
                           "delete_words", "thumb", "caption_above")
        return "Sab settings reset ho gayi."
    field, reply = {"remove_chat": ("target_chat", "Ab files private chat me aayengi."),
                    "remove_footer": ("footer", "Footer hata diya."),
                    "rmthumb": ("thumb", "Thumbnail hata diya.")}[key]
    await unset_fields(uid, field)
    return reply

async def toggle_above(uid):
    value = not (await get_user(uid))["caption_above"]
    await set_fields(uid, caption_above=value)
    return f"Caption ab media ke {'upar' if value else 'neeche'} aayega."

def argument(m):
    parts = (m.text or m.caption or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) == 2 else ""

@bot.on_message(filters.command(list(PROMPTS)) & private)
async def setting_cmd(_, m):
    """With an argument it saves at once, without one it asks."""
    uid, key = m.from_user.id, m.command[0].lower()
    value = argument(m)
    if value or (key == "setthumb" and m.photo):
        states.pop(uid, None)
        return await m.reply_text(await save_setting(m, key, value))
    await m.reply_text(await ask(uid, key))

@bot.on_message(filters.command(REMOVERS) & private)
async def clear_cmd(_, m):
    await m.reply_text(await clear(m.from_user.id, m.command[0].lower()))

@bot.on_message(filters.command("caption_above") & private)
async def above_cmd(_, m):
    await m.reply_text(await toggle_above(m.from_user.id))

@bot.on_message(filters.command(["remove_replace", "remove_delete"]) & private)
async def remove_rule_cmd(_, m):
    uid, value = m.from_user.id, argument(m)
    key = "replace" if m.command[0].lower() == "remove_replace" else "delete_words"
    doc = await get_user(uid)
    if not value:
        return await m.reply_text(f"Current rules:\n{rules_list(doc, key)}\n\nHatane ke liye: /{m.command[0]} TEXT")
    left = [r for r in doc[key] if (r[0] if key == "replace" else r) != value]
    if len(left) == len(doc[key]):
        return await m.reply_text("Ye rule nahi mila.")
    await set_fields(uid, **{key: left})
    await m.reply_text("Rule hata diya.")

@bot.on_message(filters.command("settings") & private)
async def settings_menu(_, m):
    states.pop(m.from_user.id, None)
    rows = [[("Set Chat", "set_chat"), ("Remove Chat", "remove_chat")],
            [("Rename Tag", "rename"), ("Caption Upar/Neeche", "caption_above")],
            [("Add Replace", "set_replace"), ("Add Delete", "set_delete")],
            [("Set Footer", "set_footer"), ("Remove Footer", "remove_footer")],
            [("Set Thumbnail", "setthumb"), ("Remove Thumbnail", "rmthumb")],
            [("Reset All", "reset")]]
    await m.reply_text("Settings chuno:", reply_markup=Markup(
        [[Button(t, callback_data=f"set:{k}") for t, k in row] for row in rows]))

@bot.on_callback_query(filters.regex(r"^set:"))
async def settings_click(_, q):
    uid, key = q.from_user.id, q.data.split(":", 1)[1]
    if key == "caption_above":
        await q.message.reply_text(await toggle_above(uid))
    elif key in REMOVERS:
        await q.message.reply_text(await clear(uid, key))
    elif key in PROMPTS:
        await q.message.reply_text(await ask(uid, key))
    await q.answer()

async def save_setting(m, key, value=None):
    """Save one setting. Returns the answer text."""
    uid = m.from_user.id
    text = (m.text or "").strip() if value is None else value
    if key == "setthumb":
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
    if key == "set_chat":
        chat, _, topic = text.partition("/")
        if not chat.lstrip("-").isdigit() or (topic and not topic.isdigit()):
            return "Galat ID."
        sender = bot
        if await is_premium(uid):
            sender = await login.get_custom_bot(uid) or bot
        try:
            if not await can_manage(sender, int(chat), uid):
                return "Aap us chat ke admin nahi ho."
            where = {"reply_to_message_id": int(topic)} if topic else {}
            await sender.send_message(int(chat), "Test: files ab yahan aayengi.", **where)
        except Exception as e:
            return f"Chat access fail (bot ko admin banao): {e}"
        await set_fields(uid, target_chat=text)
    elif key == "set_replace":
        old, sep, new = text.partition("|")
        old, new = old.strip(), new.strip()
        if not sep or not old:
            return "Format: OLD | NEW"
        pairs = [p for p in (await get_user(uid))["replace"] if p[0] != old]
        await set_fields(uid, replace=(pairs + [[old, new]])[-30:])
    elif key == "set_delete":
        words = [w for w in (await get_user(uid))["delete_words"] if w != text]
        await set_fields(uid, delete_words=(words + [text])[-30:])
    elif key == "set_footer":
        await set_fields(uid, footer=text[:500])
    else:
        await set_fields(uid, rename=text[:60])
    return "Save ho gaya."
