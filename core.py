import asyncio
import heapq

from pyrogram import Client, filters
from pyrogram.errors import UserNotParticipant
from pyrogram.types import InlineKeyboardButton as Button, InlineKeyboardMarkup as Markup

import db
from lang import tx
from config import API_ID, API_HASH, BOT_TOKEN, FORCE_SUB, JOIN_LINK, MAX_CONCURRENT, OWNER_ID

bot = Client("saver_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN, in_memory=True)
states = {}  # uid -> (kind, extra): what the next message from this user means
tasks = {}   # uid -> running asyncio.Task

private = filters.private & filters.create(lambda _, __, m: bool(m.from_user))

class Slots:
    """Concurrency limit where premium (priority 0) goes before free (priority 1)."""
    def __init__(self, n):
        self.free, self.waiting, self.count = n, [], 0

    def queued(self):
        return sum(1 for e in self.waiting if not e[2].done())

    async def acquire(self, priority, on_wait=None):
        if self.free > 0 and not self.queued():
            self.free -= 1
            return
        fut = asyncio.get_event_loop().create_future()
        self.count += 1
        entry = (priority, self.count, fut)
        heapq.heappush(self.waiting, entry)
        if on_wait:
            rank = 1 + sum(1 for e in self.waiting if e < entry and not e[2].done())
            try:
                await on_wait(rank)
            except Exception:
                pass
        try:
            await fut
        except asyncio.CancelledError:
            if fut.done() and not fut.cancelled():
                self.release()  # the slot was already handed to us
            else:
                fut.cancel()
            raise

    def release(self):
        while self.waiting:
            fut = heapq.heappop(self.waiting)[2]
            if not fut.done():
                fut.set_result(None)
                return
        self.free += 1

    def hold(self, priority, on_wait=None):
        return _Hold(self, priority, on_wait)

class _Hold:
    def __init__(self, slots, priority, on_wait):
        self.slots, self.priority, self.on_wait = slots, priority, on_wait
    async def __aenter__(self):
        await self.slots.acquire(self.priority, self.on_wait)
    async def __aexit__(self, *exc):
        self.slots.release()

slots = Slots(MAX_CONCURRENT)

async def stop_batch(uid):
    """Stop a running batch for good (it will not resume after a restart)."""
    await db.drop_job(uid)
    task = tasks.get(uid)
    if task:
        task.cancel()
    return bool(task)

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
    await m.reply_text(await tx(uid, "join_first"),
                       reply_markup=Markup(buttons) if buttons else None)
    return False

async def can_manage(client, chat, uid):
    member = await client.get_chat_member(chat, uid)
    return str(member.status).endswith(("OWNER", "ADMINISTRATOR"))
