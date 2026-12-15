import os
import tempfile

from pyrogram import filters

import login
from core import Button, Markup, bot, can_manage, private, states
from db import get_user, set_fields, unset_fields, is_premium
from lang import tx
from saver import ffmpeg_jpg

PROMPT_KEYS = ["set_chat", "rename", "set_footer", "set_replace", "set_delete", "setthumb"]
REMOVERS = ["remove_chat", "remove_footer", "rmthumb", "reset"]
MAX_CHATS = 3

def parse_targets(text):
    """'-100123/5,-100456' -> [(-100123, 5), (-100456, None)]"""
    out = []
    for part in (text or "").split(","):
        chat, _, topic = part.strip().partition("/")
        if chat.lstrip("-").isdigit():
            out.append((int(chat), int(topic) if topic.isdigit() else None))
    return out

def rules_list(doc, key):
    if key == "replace":
        rows = [f"{old} -> {new}" for old, new in doc["replace"]]
    else:
        rows = doc["delete_words"]
    return "\n".join(rows)

async def ask(uid, key):
    await login.abort(uid)
    states[uid] = ("set", key)
    return await tx(uid, f"p_{key}") + await tx(uid, "stop_hint")

async def clear(uid, key):
    states.pop(uid, None)
    if key == "reset":
        await unset_fields(uid, "target_chat", "rename", "footer", "replace",
                           "delete_words", "thumb", "caption_above", "autodelete")
        return await tx(uid, "reset_done")
    field = {"remove_chat": "target_chat", "remove_footer": "footer", "rmthumb": "thumb"}[key]
    await unset_fields(uid, field)
    return await tx(uid, f"c_{key}")

async def toggle_above(uid):
    value = not (await get_user(uid))["caption_above"]
    await set_fields(uid, caption_above=value)
    return await tx(uid, "above_on" if value else "above_off")

def argument(m):
    parts = (m.text or m.caption or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) == 2 else ""

def premium_markup(label):
    return Markup([[Button(label, callback_data="menu:premium")]])

@bot.on_message(filters.command(PROMPT_KEYS) & private)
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
    name = m.command[0].lower()
    key = "replace" if name == "remove_replace" else "delete_words"
    doc = await get_user(uid)
    if not value:
        return await m.reply_text(await tx(uid, "rules_head", rules=rules_list(doc, key) or "-", cmd=name))
    left = [r for r in doc[key] if (r[0] if key == "replace" else r) != value]
    if len(left) == len(doc[key]):
        return await m.reply_text(await tx(uid, "rule_missing"))
    await set_fields(uid, **{key: left})
    await m.reply_text(await tx(uid, "rule_removed"))

@bot.on_message(filters.command("autodelete") & private)
async def autodelete_cmd(_, m):
    uid, value = m.from_user.id, argument(m).lower()
    if not await is_premium(uid):
        return await m.reply_text(await tx(uid, "premium_only"),
                                  reply_markup=premium_markup(await tx(uid, "btn_premium")))
    if value == "off":
        await set_fields(uid, autodelete=0)
        return await m.reply_text(await tx(uid, "autodel_off"))
    if not value.isdigit() or not 1 <= int(value) <= 10080:
        now = (await get_user(uid)).get("autodelete", 0)
        return await m.reply_text(await tx(uid, "autodel_usage", now=now or "off"))
    await set_fields(uid, autodelete=int(value))
    await m.reply_text(await tx(uid, "autodel_set", n=value))

async def save_setting(m, key, value=None):
    """Save one setting. Returns the answer text."""
    uid = m.from_user.id
    text = (m.text or "").strip() if value is None else value
    if key == "setthumb":
        if not m.photo:
            return await tx(uid, "need_photo")
        with tempfile.TemporaryDirectory() as tmp:
            raw = await m.download(file_name=os.path.join(tmp, "raw.jpg"))
            small = await ffmpeg_jpg(raw, os.path.join(tmp, "thumb.jpg"))
            if not small:
                return await tx(uid, "thumb_fail")
            with open(small, "rb") as f:
                await set_fields(uid, thumb=f.read())
        return await tx(uid, "thumb_saved")
    if not text:
        return await tx(uid, "need_text")
    if key == "set_chat":
        chat, _, topic = text.partition("/")
        if not chat.lstrip("-").isdigit() or (topic and not topic.isdigit()):
            return await tx(uid, "bad_id")
        paid = await is_premium(uid)
        sender = bot
        if paid:
            sender = await login.get_custom_bot(uid) or bot
        try:
            if not await can_manage(sender, int(chat), uid):
                return await tx(uid, "not_admin")
            where = {"reply_to_message_id": int(topic)} if topic else {}
            await sender.send_message(int(chat), "Test: files will arrive here.", **where)
        except Exception as e:
            return await tx(uid, "chat_fail", e=e)
        current = [c for c in (await get_user(uid))["target_chat"].split(",") if c] if paid else []
        if text not in current:
            current.append(text)
        if len(current) > MAX_CHATS:
            return await tx(uid, "chat_max", n=MAX_CHATS)
        await set_fields(uid, target_chat=",".join(current))
        return await tx(uid, "chat_saved", n=len(current))
    if key == "set_replace":
        old, sep, new = text.partition("|")
        old, new = old.strip(), new.strip()
        if not sep or not old:
            return await tx(uid, "bad_format", fmt="OLD | NEW")
        pairs = [p for p in (await get_user(uid))["replace"] if p[0] != old]
        await set_fields(uid, replace=(pairs + [[old, new]])[-30:])
    elif key == "set_delete":
        words = [w for w in (await get_user(uid))["delete_words"] if w != text]
        await set_fields(uid, delete_words=(words + [text])[-30:])
    elif key == "set_footer":
        await set_fields(uid, footer=text[:500])
    else:
        await set_fields(uid, rename=text[:60])
    return await tx(uid, "saved")
