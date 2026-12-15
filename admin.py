import asyncio
import calendar
import csv
import gzip
import io
import logging
import secrets
import time

from bson import json_util
from pyrogram import filters
from pyrogram.enums import ParseMode

import db
import premium
from config import OWNER_ID, PLANS
from core import Button, Markup, bot, private, slots, sponsor_list, states, stop_batch, tasks
from lang import tx
from saver import retry

log = logging.getLogger("admin")
refresh_menu = None  # set by main.py
background = set()   # keeps broadcast tasks alive
last_alert = {}

async def alert(key, text, cooldown=1800):
    """Message every owner, but not more than once per `cooldown` seconds for the same key."""
    if time.time() - last_alert.get(key, 0) < cooldown:
        return
    last_alert[key] = time.time()
    for owner in OWNER_ID:
        try:
            await bot.send_message(owner, text, parse_mode=ParseMode.DISABLED)
        except Exception as e:
            log.warning("Alert failed: %s", e)

ADMIN_HELP = """⚙️ Admin Panel

📊 Stats & users
/stats - Users, premium, earnings
/userinfo id - Details of one user
/ban id - Block a user
/unban id - Unblock a user

💎 Premium & payments
/give id days [premium] - Give premium manually (use for UPI)
/revoke id - Remove a user's premium
/refund user_id charge_id - Refund a Stars payment
/resetlimit id - Reset today's free limit
/offer PERCENT HOURS - Discount on all plans (/offer off to end)

📣 Messages
/broadcast text - Send to all users (or reply to any message with /broadcast)
/reply user_id text - Answer a support message

📢 Force-subscribe (many channels)
/sponsors - List channels, their type and bot status
/addsponsor @channel - Add a public channel (users must join)
/addsponsor -100123... request - Join-request channel, requests stay pending
/addsponsor -100123... auto - Join-request channel, bot approves automatically
/delsponsor @channel|id|all - Remove a channel
/addsponsor off - Remove all channels
/requests [export] - Stored join requests
/approverequests [channel_id] [n] - Approve stored requests later

🔧 System
/backup - Send a database backup now
/restore - Reply to a backup file to restore it
/maintenance on [text] - Pause the bot for users (/maintenance off)
/menu - Refresh the command menu

🆕 More admin commands
/gift CODE DAYS [USES] - Create a Premium coupon (code auto = random)
/gifts - List coupons · /delgift CODE - Delete one
/schedule YYYY-MM-DD HH:MM text - Schedule a broadcast (IST)
/schedules - List · /unschedule id - Cancel
/setwhatsnew text - Edit the /whatsnew page"""

# button rows: (label, command)
BUTTONS = [
    [("📊 Stats", "stats"), ("👤 User Info", "userinfo")],
    [("🚫 Ban", "ban"), ("✅ Unban", "unban")],
    [("➕ Give", "give"), ("➖ Revoke", "revoke")],
    [("↩️ Refund", "refund"), ("🔄 Reset Limit", "resetlimit")],
    [("📣 Broadcast", "broadcast"), ("💬 Reply", "reply")],
    [("📢 Sponsors", "sponsors"), ("➕ Add Sponsor", "addsponsor")],
    [("➖ Del Sponsor", "delsponsor"), ("📥 Requests", "requests")],
    [("✔️ Approve Requests", "approverequests"), ("🎁 New Gift", "gift")],
    [("🎟 Gifts", "gifts"), ("🗑 Del Gift", "delgift")],
    [("⏰ Schedule", "schedule"), ("📅 Schedules", "schedules")],
    [("❌ Unschedule", "unschedule"), ("🆕 What's New", "setwhatsnew")],
    [("💾 Backup", "backup"), ("♻️ Restore", "restore")],
    [("🔥 Offer", "offer"), ("🛠 Maintenance", "maintenance")],
    [("🔃 Refresh Menu", "menu")],
    [("📋 All Admin Commands", "help")],
]
# commands that need input when pressed as a button
PROMPTS = {
    "userinfo": "User ID bhejo.", "ban": "User ID bhejo.", "unban": "User ID bhejo.",
    "give": "Bhejo: ID DAYS", "revoke": "User ID bhejo.", "resetlimit": "User ID bhejo.",
    "refund": "Bhejo: USER_ID CHARGE_ID", "reply": "Bhejo: USER_ID message",
    "broadcast": "Jo message sabko bhejna hai wo bhejo.",
    "addsponsor": "Bhejo: @channel, ya -100... request, ya -100... auto",
    "delsponsor": "Bhejo: @channel, ID ya all", "gift": "Bhejo: CODE DAYS USES (CODE ki jagah auto bhi chalega)",
    "delgift": "Coupon code bhejo.", "schedule": "Bhejo: YYYY-MM-DD HH:MM message (IST)",
    "unschedule": "Schedule ID bhejo.", "setwhatsnew": "Naya What's New text bhejo.",
    "restore": "Backup file bhejo.",
    "offer": "Bhejo: PERCENT HOURS (jaise 20 48) ya off",
    "maintenance": "Bhejo: on [message] ya off",
}
NAMES = [c for row in BUTTONS for _, c in row if c != "help"]

def ist(ts):
    return premium.ist(ts)

async def send(uid, text):
    await bot.send_message(uid, text, parse_mode=ParseMode.DISABLED)

def spawn(coro):
    task = asyncio.create_task(coro)
    background.add(task)
    task.add_done_callback(background.discard)

# ---- broadcast ----
async def broadcast(report_to, text=None, source=None):
    """Send text, or copy the message source=(chat_id, message_id), to every user."""
    sent = failed = 0
    for uid in await db.all_user_ids():
        try:
            if source:
                await retry(bot.copy_message, uid, source[0], source[1])
            else:
                await retry(bot.send_message, uid, text)
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.1)
    await send(report_to, f"Broadcast done.\nSent: {sent} | Failed: {failed}")

async def scheduler():
    while True:
        try:
            job = await db.schedules.find_one_and_delete({"at": {"$lte": time.time()}})
            if job:
                await broadcast(job["owner"], job["text"])
                continue
        except Exception:
            log.exception("Scheduler failed")
        await asyncio.sleep(30)

# ---- backup ----
async def make_backup():
    data = {name: await col.find({}).to_list(None) for name, col in db.BACKUP.items()}
    file = io.BytesIO(gzip.compress(json_util.dumps(data).encode()))
    file.name = f"backup_{time.strftime('%Y%m%d_%H%M')}.json.gz"
    return file

async def restore(msg):
    doc = getattr(msg, "document", None)
    if not doc or not str(doc.file_name).endswith(".json.gz"):
        return "Backup file (.json.gz) par reply karo ya use bhejo."
    if (doc.file_size or 0) > 20 * 1024 * 1024:
        return "File 20 MB se badi hai."
    raw = await msg.download(in_memory=True)
    data = json_util.loads(gzip.decompress(bytes(raw.getbuffer())).decode())
    count = 0
    for name, rows in data.items():
        if name in db.BACKUP:
            for row in rows:
                if name == "users":  # match by Telegram ID so users are never duplicated
                    key = {"user_id": row["user_id"]}
                    row.pop("_id", None)
                else:
                    key = {"_id": row["_id"]}
                await db.BACKUP[name].replace_one(key, row, upsert=True)
                count += 1
    return f"Restore ho gaya: {count} records."

# ---- sponsors ----
async def add_sponsor(args):
    if args == ["off"]:
        await db.sponsors.delete_many({})
        return "Saare channels hata diye."
    if not args:
        return PROMPTS["addsponsor"]
    ref, mode = args[0], (args[1].lower() if len(args) > 1 else "public")
    if mode not in ("public", "request", "auto"):
        return "Type request ya auto hona chahiye."
    try:
        chat = await bot.get_chat(int(ref) if ref.lstrip("-").isdigit() else ref)
        me = await bot.get_chat_member(chat.id, "me")
        if not str(me.status).endswith(("OWNER", "ADMINISTRATOR")):
            return "Pehle bot ko us channel me admin banao."
        if mode == "public":
            if not chat.username:
                return "Private channel ke liye type do: request ya auto."
            link = f"https://t.me/{chat.username}"
        else:
            invite = await bot.create_chat_invite_link(chat.id, creates_join_request=True)
            link = invite.invite_link
    except Exception as e:
        return f"Add nahi hua (bot ko admin banao, invite permission do): {e}"
    await db.sponsors.update_one({"_id": chat.id}, {"$set": {
        "title": chat.title, "username": chat.username or "", "mode": mode, "link": link}}, upsert=True)
    return f"Added: {chat.title} ({mode})"

async def list_sponsors():
    lines = []
    for s in await sponsor_list():
        try:
            me = await bot.get_chat_member(s["_id"], "me")
            ok = "✅ admin" if str(me.status).endswith(("OWNER", "ADMINISTRATOR")) else "❌ not admin"
        except Exception:
            ok = "❌ no access"
        lines.append(f"{s.get('title', s['_id'])} | {s['_id']} | {s['mode']} | {ok}")
    return "\n".join(lines) or "Koi channel add nahi hai."

async def requests_report(uid, args):
    rows = await db.join_requests.find({"status": "pending"}).to_list(None)
    if args[:1] == ["export"]:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["channel_id", "user_id", "name", "time_ist"])
        for r in rows:
            name = r.get("name", "")
            if name.startswith(("=", "+", "-", "@")):
                name = "'" + name  # stop spreadsheet formula injection
            writer.writerow([r["chat_id"], r["user_id"], name, ist(r["at"])])
        file = io.BytesIO(out.getvalue().encode())
        file.name = "join_requests.csv"
        await bot.send_document(uid, file)
        return None
    counts = {}
    for r in rows:
        counts[r["chat_id"]] = counts.get(r["chat_id"], 0) + 1
    return "\n".join(f"{c}: {n} pending" for c, n in counts.items()) or "Koi pending request nahi."

async def approve_requests(uid, args):
    query, limit = {"status": "pending"}, None
    for a in args:
        if a.startswith("-") and a[1:].isdigit():
            query["chat_id"] = int(a)
        elif a.isdigit():
            limit = int(a)
    rows = (await db.join_requests.find(query).to_list(None))[:limit]
    async def work():
        ok = 0
        for r in rows:
            try:
                await retry(bot.approve_chat_join_request, r["chat_id"], r["user_id"])
                ok += 1
                status = "approved"
            except Exception as e:
                log.warning("Approve failed: %s", e)
                status = "failed"
            await db.join_requests.update_one({"_id": r["_id"]}, {"$set": {"status": status}})
        await send(uid, f"Approved {ok}/{len(rows)} requests.")
    spawn(work())
    return f"{len(rows)} requests approve ho rahi hain..."

# ---- payments ----
async def stats():
    docs = await db.users.find({}).to_list(None)
    now = time.time()
    pays = await db.payments.find({"status": "approved"}).to_list(None)
    stars = inr = 0
    for p in pays:
        if str(p["_id"]).startswith("star:"):
            stars += p.get("stars", 0)
        else:
            inr += p.get("inr", 0)
    return (f"📊 Stats\nUsers: {len(docs)}\n"
            f"Premium: {sum(d.get('premium_until', 0) > now for d in docs)}\n"
            f"Banned: {sum(bool(d.get('banned')) for d in docs)}\n"
            f"Active batches: {len(tasks)}\n"
            f"Waiting in queue: {slots.queued()}\n\n💰 Earnings\nStars: {stars} ⭐\nUPI: ₹{inr}")

async def refund(args):
    if len(args) != 2 or not args[0].isdigit():
        return "Format: USER_ID CHARGE_ID"
    uid, charge = int(args[0]), args[1]
    record = await db.payments.find_one({"_id": f"star:{charge}"})
    if not record or record["uid"] != uid:
        return "Is user ka aisa Stars payment nahi mila."
    if record["status"] == "refunded":
        return "Pehle hi refund ho chuka hai."
    try:
        if hasattr(bot, "refund_star_payment"):
            await bot.refund_star_payment(uid, charge)
        else:
            from pyrogram.raw.functions.payments import RefundStarsCharge
            await bot.invoke(RefundStarsCharge(user_id=await bot.resolve_peer(uid), charge_id=charge))
    except Exception as e:
        return f"Refund fail: {e}"
    await db.payments.update_one({"_id": f"star:{charge}"}, {"$set": {"status": "refunded"}})
    days = record.get("days") or PLANS.get(record.get("plan"), ("", 0))[1]
    until = (await db.get_user(uid))["premium_until"]
    if until:
        await db.set_fields(uid, premium_until=until - days * 86400)
    return f"Refund ho gaya. {days} din premium hata diya."

# ---- dispatcher ----
async def run(uid, name, arg, msg=None):
    """Run one admin command for owner `uid`. Returns reply text or None."""
    args = arg.split()
    one_id = len(args) == 1 and args[0].isdigit()
    target = int(args[0]) if args and args[0].isdigit() else 0

    if name in ("userinfo", "ban", "unban", "revoke", "resetlimit") and not one_id:
        return "Format: USER_ID"
    if name == "stats":
        return await stats()
    if name == "userinfo":
        if not await db.users.find_one({"user_id": target}):
            return "User nahi mila."
        d = await db.get_user(target)
        plan = f"Premium till {ist(d['premium_until'])}" if d["premium_until"] > time.time() else "Free"
        return (f"ID: {target}\nName: {d['name']}\nPlan: {plan}\nBanned: {bool(d.get('banned'))}\n"
                f"Used today: {await db.used_today(target)}\nReferrals: {d.get('referrals', 0)}\n"
                f"Login: {bool(d.get('session'))} | Custom bot: {bool(d.get('bot_token'))}")
    if name in ("ban", "unban"):
        if target in OWNER_ID:
            return "Owner ko ban nahi kar sakte."
        await db.set_fields(target, banned=name == "ban")
        if name == "ban":
            await stop_batch(target)
        return f"{target} {name} ho gaya."
    if name == "give":
        if len(args) < 2 or not (args[0].isdigit() and args[1].isdigit()):
            return "Format: ID DAYS"
        until = await premium.grant(target, int(args[1]))
        return f"Premium de diya. Valid till {ist(until)}"
    if name == "revoke":
        await db.unset_fields(target, "premium_until")
        return "Premium hata diya."
    if name == "resetlimit":
        await db.reset_quota(target)
        return "Daily limit reset ho gayi."
    if name == "refund":
        return await refund(args)
    if name == "broadcast":
        reply = getattr(msg, "reply_to_message", None)
        if arg:
            spawn(broadcast(uid, arg))
        elif reply:
            spawn(broadcast(uid, source=(reply.chat.id, reply.id)))
        else:
            return "Use: /broadcast text, ya kisi message par reply karo."
        return "Broadcast shuru..."
    if name == "reply":
        parts = arg.split(maxsplit=1)
        if len(parts) != 2 or not parts[0].isdigit():
            return "Format: USER_ID message"
        try:
            await send(int(parts[0]), f"💬 Support reply:\n\n{parts[1]}")
        except Exception as e:
            return f"Nahi gaya: {e}"
        return "Reply bhej diya."
    if name == "sponsors":
        return await list_sponsors()
    if name == "addsponsor":
        return await add_sponsor(args)
    if name == "delsponsor":
        if args == ["all"]:
            return await add_sponsor(["off"])
        for s in await db.sponsors.find({}).to_list(None):
            if args and args[0].lstrip("@").lower() in (str(s["_id"]), s["username"].lower()):
                await db.sponsors.delete_many({"_id": s["_id"]})
                return f"Removed: {s['title']}"
        return "Channel nahi mila."
    if name == "requests":
        return await requests_report(uid, args)
    if name == "approverequests":
        return await approve_requests(uid, args)
    if name == "backup":
        await bot.send_document(uid, await make_backup(),
                                caption="Database backup. Isme user data hai, kisi ko mat bhejna.")
        return None
    if name == "restore":
        replied = getattr(msg, "reply_to_message", None)
        return await restore(msg if getattr(msg, "document", None) else replied)
    if name == "gift":
        if len(args) not in (2, 3) or not all(a.isdigit() and int(a) > 0 for a in args[1:]):
            return "Format: CODE DAYS USES"
        code = secrets.token_hex(4).upper() if args[0].lower() == "auto" else args[0].upper()
        uses = int(args[2]) if len(args) == 3 else 1
        if not await db.new_coupon(code, int(args[1]), uses):
            return "Ye code pehle se hai."
        return f"Coupon: {code}\n{args[1]} din, {uses} use\nUser bhejega: /redeem {code}"
    if name == "gifts":
        rows = await db.coupons.find({}).to_list(None)
        return "\n".join(f"{c['_id']}: {c['days']} din, {c['left']} use bache" for c in rows) or "Koi coupon nahi."
    if name == "delgift":
        await db.coupons.delete_many({"_id": arg.strip().upper()})
        return "Coupon delete ho gaya."
    if name == "schedule":
        parts = arg.split(maxsplit=2)
        try:
            at = calendar.timegm(time.strptime(f"{parts[0]} {parts[1]}", "%Y-%m-%d %H:%M")) - 19800
            text = parts[2]
        except (ValueError, IndexError):
            return "Format: YYYY-MM-DD HH:MM message"
        if at <= time.time():
            return "Time future ka hona chahiye."
        sid = secrets.token_hex(3)
        await db.schedules.insert_one({"_id": sid, "at": at, "text": text, "owner": uid})
        return f"Scheduled. ID: {sid}\n{ist(at)}"
    if name == "schedules":
        rows = await db.schedules.find({}).to_list(None)
        return "\n".join(f"{s['_id']} | {ist(s['at'])} | {s['text'][:30]}" for s in rows) or "Kuch scheduled nahi."
    if name == "unschedule":
        await db.schedules.delete_many({"_id": arg.strip()})
        return "Cancel ho gaya."
    if name == "setwhatsnew":
        if not arg:
            return PROMPTS[name]
        await db.set_setting("whatsnew_hi", arg)
        await db.set_setting("whatsnew_en", arg)
        return "What's New update ho gaya."
    if name == "offer":
        if args == ["off"]:
            await db.set_setting("offer", None)
            return "Offer band ho gaya."
        if len(args) != 2 or not all(a.isdigit() for a in args) or not 1 <= int(args[0]) <= 90 or not 1 <= int(args[1]) <= 720:
            return "Format: PERCENT(1-90) HOURS(1-720), jaise: /offer 20 48"
        await db.set_setting("offer", {"percent": int(args[0]), "until": time.time() + int(args[1]) * 3600})
        return f"{args[0]}% off chalu, {args[1]} ghante ke liye. Users ko /broadcast se bata sakte ho."
    if name == "maintenance":
        if args[:1] == ["off"]:
            await db.set_setting("maintenance", "")
            return "Maintenance band. Bot chalu."
        if args[:1] == ["on"]:
            await db.set_setting("maintenance", arg[2:].strip() or "default")
            return "Maintenance chalu. Sirf owner bot use kar sakta hai."
        return "Format: on [message] ya off"
    if name == "menu":
        await refresh_menu()
        return "Command menu refresh ho gaya."
    return ADMIN_HELP

async def answer(uid, name, arg, msg=None):
    try:
        text = await run(uid, name, arg, msg)
    except Exception as e:
        log.exception("Admin command %s failed", name)
        text = f"Error: {e}"
    if text:
        await send(uid, text[:4000])

@bot.on_message(filters.command(["admin"] + NAMES) & private)
async def admin_cmd(_, m):
    uid = m.from_user.id
    if uid not in OWNER_ID:
        return
    states.pop(uid, None)
    name = m.command[0].lower()
    if name == "admin":
        return await m.reply_text("⚙️ Admin Panel", reply_markup=Markup(
            [[Button(t, callback_data=f"adm:{k}") for t, k in row] for row in BUTTONS]))
    parts = (m.text or m.caption or "").split(maxsplit=1)
    await answer(uid, name, parts[1].strip() if len(parts) == 2 else "", m)

@bot.on_callback_query(filters.regex(r"^adm:"))
async def admin_click(_, q):
    uid, name = q.from_user.id, q.data.split(":")[1]
    if uid not in OWNER_ID:
        return await q.answer("Sirf owner ke liye.", show_alert=True)
    await q.answer()
    states.pop(uid, None)
    if name in PROMPTS:
        states[uid] = ("admin", name)
        await send(uid, PROMPTS[name] + "\nSend /cancel to stop.")
    else:
        await answer(uid, name, "")

async def on_input(m, name):
    """The message that follows an admin button prompt."""
    uid = m.from_user.id
    states.pop(uid, None)
    if uid not in OWNER_ID:
        return
    if name == "broadcast":
        spawn(broadcast(uid, source=(m.chat.id, m.id)))
        return await send(uid, "Broadcast shuru...")
    await answer(uid, name, (m.text or "").strip(), m)

# ---- runs before every other handler ----
@bot.on_message(filters.private, group=-1)
async def ban_gate(_, m):
    if not m.from_user or m.from_user.id in OWNER_ID or getattr(m, "successful_payment", None):
        return
    uid = m.from_user.id
    if (await db.get_user(uid)).get("banned"):
        await m.reply_text(await tx(uid, "banned"))
        m.stop_propagation()
    pause = await db.get_setting("maintenance", "")
    if pause:
        await m.reply_text(await tx(uid, "maintenance") if pause == "default" else pause)
        m.stop_propagation()

@bot.on_callback_query(group=-1)
async def ban_gate_click(_, q):
    uid = q.from_user.id
    if uid in OWNER_ID:
        return
    if (await db.get_user(uid)).get("banned") or await db.get_setting("maintenance", ""):
        await q.answer(await tx(uid, "banned_short"), show_alert=True)
        q.stop_propagation()

@bot.on_chat_join_request()
async def join_request(_, r):
    sponsor = await db.sponsors.find_one({"_id": r.chat.id})
    if not sponsor:
        return
    uid = r.from_user.id
    status = "pending"
    if sponsor["mode"] == "auto":
        try:
            await bot.approve_chat_join_request(r.chat.id, uid)
            status = "approved"
        except Exception as e:
            log.warning("Auto approve failed: %s", e)
    await db.join_requests.update_one({"_id": f"{r.chat.id}:{uid}"}, {"$set": {
        "chat_id": r.chat.id, "user_id": uid, "name": r.from_user.first_name or "",
        "at": time.time(), "status": status}}, upsert=True)
