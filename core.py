from pyrogram import Client, filters
from pyrogram.errors import UserNotParticipant
from pyrogram.types import InlineKeyboardButton as Button, InlineKeyboardMarkup as Markup

import db
from config import API_ID, API_HASH, BOT_TOKEN, FORCE_SUB, JOIN_LINK, OWNER_ID

bot = Client("saver_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN, in_memory=True)
states = {}  # uid -> (kind, extra): what the next message from this user means
tasks = {}   # uid -> running asyncio.Task

private = filters.private & filters.create(lambda _, __, m: bool(m.from_user))

async def sponsor_list():
    """Channels from /addsponsor, plus the FORCE_SUB env channel if set."""
    rows = await db.sponsors.find({}).to_list(None)
    if FORCE_SUB and not any(FORCE_SUB in (s["_id"], "@" + s["username"]) for s in rows):
        rows.append({"_id": FORCE_SUB, "mode": "public", "link": JOIN_LINK, "username": "", "title": "Channel"})
    return rows

async def is_in(sponsor, uid):
    try:
        member = await bot.get_chat_member(sponsor["_id"], uid)
        if not str(member.status).endswith(("BANNED", "LEFT")):
            return True
    except UserNotParticipant:
        pass
    except Exception as e:
        # a broken channel must not lock everyone out; /sponsors shows its status
        print(f"Force-sub check failed for {sponsor['_id']}: {e}")
        return True
    if sponsor["mode"] == "request":
        return bool(await db.join_requests.find_one({"_id": f"{sponsor['_id']}:{uid}"}))
    return False

async def joined(m):
    """Force-subscribe check. Replies and returns False when not allowed."""
    uid = m.from_user.id
    if uid in OWNER_ID:
        return True
    buttons = []
    missing = False
    for sponsor in await sponsor_list():
        if await is_in(sponsor, uid):
            continue
        missing = True
        link = sponsor.get("link")
        if not link:
            try:
                link = await bot.export_chat_invite_link(sponsor["_id"])
            except Exception as e:
                print(f"Invite link failed: {e}")
        if link:
            buttons.append([Button(f"Join {sponsor.get('title') or 'Channel'}", url=link)])
    if not missing:
        return True
    await m.reply_text("Bot use karne ke liye pehle channel join karo, phir dobara bhejo.",
                       reply_markup=Markup(buttons) if buttons else None)
    return False

async def can_manage(client, chat, uid):
    member = await client.get_chat_member(chat, uid)
    return str(member.status).endswith(("OWNER", "ADMINISTRATOR"))
