from pyrogram import Client, filters
from pyrogram.errors import UserNotParticipant
from pyrogram.types import InlineKeyboardButton as Button, InlineKeyboardMarkup as Markup

from config import API_ID, API_HASH, BOT_TOKEN, FORCE_SUB, JOIN_LINK, OWNER_ID

bot = Client("saver_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN, in_memory=True)
states = {}  # uid -> (kind, extra): what the next message from this user means
tasks = {}   # uid -> running asyncio.Task

private = filters.private & filters.create(lambda _, __, m: bool(m.from_user))

async def joined(m):
    """Force-subscribe check. Replies and returns False when not allowed."""
    uid = m.from_user.id
    if not FORCE_SUB or uid in OWNER_ID:
        return True
    try:
        member = await bot.get_chat_member(FORCE_SUB, uid)
        if not str(member.status).endswith(("BANNED", "LEFT")):
            return True
        if str(member.status).endswith("BANNED"):
            await m.reply_text("Aap banned ho.")
            return False
    except UserNotParticipant:
        pass
    except Exception as e:
        print(f"Force-sub check failed: {e}")
        await m.reply_text("Channel check nahi ho paya. Admin se baat karo.")
        return False
    link = JOIN_LINK
    if not link:
        try:
            link = await bot.export_chat_invite_link(FORCE_SUB)
        except Exception as e:
            print(f"Invite link failed: {e}")
    await m.reply_text("Bot use karne ke liye pehle channel join karo, phir dobara bhejo.",
                       reply_markup=Markup([[Button("Join", url=link)]]) if link else None)
    return False

async def can_manage(client, chat, uid):
    member = await client.get_chat_member(chat, uid)
    return str(member.status).endswith(("OWNER", "ADMINISTRATOR"))
