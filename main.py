import asyncio
import collections
import html
import logging
import time
from urllib.parse import quote

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("pyrogram").setLevel(logging.WARNING)

from aiohttp import web
from pyrogram import filters, idle
from pyrogram.enums import ParseMode
from pyrogram.types import BotCommand, BotCommandScopeChat

import admin
import db
import lang
import login
import premium
import settings
from config import (ADMIN_CONTACT, DELAY, FREE_BATCH_LIMIT, FREE_DAILY_LIMIT, FREE_TAG,
                    JOIN_LINK, LOG_CHANNEL, OWNER_ID, PORT,
                    PREMIUM_BATCH_LIMIT, WELCOME_PHOTO, YOUTUBE_LINK)
from core import Button, Markup, bot, can_manage, joined, private, slots, states, stop_batch, tasks
from lang import tx
from links import parse_link
from saver import deliver, fetch, media_size, retry
from settings import parse_targets

log = logging.getLogger("saver")
last_support = {}
failures = collections.deque(maxlen=50)  # times of recent failed posts
STARTED = time.time()

START_TEXT = ("👋 𝗛𝗜 <b>{name}</b>\n\n"
              "𝙄 𝘾𝘼𝙉 𝙎𝘼𝙑𝙀 𝙋𝙐𝘽𝙇𝙄𝘾/𝙋𝙍𝙄𝙑𝘼𝙏𝙀 𝙍𝙀𝙎𝙏𝙍𝙄𝘾𝙏𝙀𝘿 𝘾𝙃𝘼𝙉𝙉𝙀𝙇 𝘾𝙊𝙉𝙏𝙀𝙉𝙏\n\n\n"
              "𝙎𝙚𝙣𝙙 𝙡𝙞𝙣𝙠 𝙡𝙞𝙠𝙚:\n"
              "• https://t.me/tempmail_dev/101-120\n"
              "• https://t.me/c/123456/101")
COMMANDS = [
    ("start", "Start"), ("help", "All commands with examples"), ("profile", "My profile"),
    ("premium", "Buy or transfer premium"), ("stop", "Stop batch or current step"),
    ("retry", "Retry failed posts"), ("history", "My recent saves"), ("top", "Referral leaderboard"),
    ("login", "Login"), ("logout", "Logout"), ("session", "Add session string"),
    ("set_chat", "Set target chat"), ("remove_chat", "Use private chat"),
    ("caption_above", "Caption above/below"), ("set_replace", "Replace text"),
    ("remove_replace", "Remove a replace rule"), ("set_delete", "Delete text"),
    ("remove_delete", "Remove a delete rule"), ("set_footer", "Set footer"),
    ("remove_footer", "Remove footer"), ("rename", "File name tag"), ("setthumb", "Set thumbnail"),
    ("rmthumb", "Remove thumbnail"), ("autodelete", "Auto-delete files (premium)"),
    ("reset", "Reset settings"), ("setbot", "Add your bot"), ("rembot", "Remove your bot"),
    ("language", "Hindi / English"), ("redeem", "Redeem a coupon"), ("support", "Message the admin"),
    ("faq", "Common questions"), ("ping", "Bot status"), ("whatsnew", "What's new"), ("terms", "Terms")]

def help_markup(page, last):
    nav = []
    if page:
        nav.append(Button("⬅️", callback_data=f"help:{page - 1}"))
    if page < last:
        nav.append(Button("➡️", callback_data=f"help:{page + 1}"))
    return Markup([nav])

def fmt_size(n):
    return f"{n / 1073741824:.2f} GB" if n >= 1073741824 else f"{n / 1048576:.1f} MB"

def fmt_time(s):
    s = int(s)
    return f"{s // 3600}h {s % 3600 // 60}m" if s >= 3600 else f"{s // 60}m {s % 60}s"

def report(title, total, stats, size, started):
    processed = stats["done"] + stats["skipped"] + stats["failed"]
    filled = processed * 10 // max(total, 1)
    return (f"{title}\n[{'█' * filled}{'░' * (10 - filled)}] {processed}/{total}\n"
            f"Done: {stats['done']} | Skipped: {stats['skipped']} | Failed: {stats['failed']}\n"
            f"Size: {fmt_size(size)} | Time: {fmt_time(time.time() - started)}")

async def safe_edit(msg, text):
    try:
        await retry(msg.edit_text, text)
    except Exception as e:
        log.debug("Status edit failed: %s", e)

class Panel:
    """A status message that keeps its Stop button on every edit."""
    def __init__(self, msg, markup):
        self.msg, self.markup = msg, markup

    async def edit_text(self, text):
        await self.msg.edit_text(text, reply_markup=self.markup)

    async def finish(self, text):
        await safe_edit(self.msg, text)  # editing without markup removes the button

class FileStatus:
    """Per-file progress message for batches, created only if a download really happens."""
    def __init__(self, uid):
        self.uid, self.msg = uid, None

    async def edit_text(self, text):
        if self.msg:
            await self.msg.edit_text(text)
        else:
            self.msg = await bot.send_message(self.uid, text)

    async def delete(self):
        if self.msg:
            try:
                await self.msg.delete()
            except Exception:
                pass
            self.msg = None

async def send_log(uid, name, chat, ids, stats):
    if not LOG_CHANNEL:
        return
    try:
        await retry(bot.send_message, LOG_CHANNEL,
                    f"Batch report\nUser: {html.escape(name)} ({uid})\nSource: {chat}\n"
                    f"Range: {ids[0]}-{ids[-1]}\nDone: {stats['done']} | Skipped: {stats['skipped']}"
                    f" | Failed: {stats['failed']}")
    except Exception as e:
        log.warning("Log channel failed: %s", e)

async def note_failure():
    failures.append(time.time())
    recent = [t for t in failures if time.time() - t < 600]
    if len(recent) >= 10:
        await admin.alert("failures", f"⚠️ {len(recent)} posts failed in the last 10 minutes. Check the logs.")

def source_label(chat, ids):
    where = f"t.me/c/{str(chat)[4:]}" if isinstance(chat, int) else f"t.me/{chat}"
    return f"{where}/{ids[0]}" + (f"-{ids[-1]}" if len(ids) > 1 and ids[-1] - ids[0] == len(ids) - 1 else "")

async def run(uid, name, job):
    chat, ids, needs_login = job["chat"], job["ids"], job["needs_login"]
    total, stats, failed, size = len(ids), job["stats"], job["failed"], job.get("size", 0)
    started = job["started"]
    title_key = "t_stopped"
    status = Panel(await bot.send_message(uid, await tx(uid, "resumed" if job.get("resumes") else "starting")),
                   Markup([[Button("❌ Stop", callback_data=f"stop:{uid}")]]))
    file_status = FileStatus(uid)
    try:
        paid_user = await db.is_premium(uid)
        prefs = await db.get_user(uid)
        if not paid_user and FREE_TAG:
            prefs["rename"] = FREE_TAG
        user = await login.get_client(uid)
        if needs_login and not user:
            await db.drop_job(uid)
            return await status.finish(await tx(uid, "need_login"))

        sender = bot
        if paid_user:
            try:
                sender = await login.get_custom_bot(uid) or bot
            except Exception as e:
                await bot.send_message(uid, await tx(uid, "custom_bot_fail", e=e))
        dests = parse_targets(prefs["target_chat"]) or [(uid, None)]
        for target, _topic in dests:
            if target != uid and not await can_manage(sender, target, uid):
                await db.drop_job(uid)
                return await status.finish(await tx(uid, "target_not_admin"))
        autodelete = prefs.get("autodelete", 0) if paid_user else 0
        priority = 0 if paid_user else 1

        async def on_wait(rank):
            await status.edit_text(await tx(uid, "queue", n=rank))

        if total > 1 or job.get("resumes"):
            await safe_edit(status, report(await tx(uid, "t_running"), total, stats, size, started))
        for i in range(job["pos"], total):
            msg_id = ids[i]
            if not paid_user and not await db.take_quota(uid, FREE_DAILY_LIMIT):
                title_key = "t_quota"
                break
            sent = None
            try:
                async with slots.hold(priority, on_wait):
                    msg, source = await fetch(sender, user, chat, msg_id, needs_login)
                    if msg:
                        shown = status if total == 1 else file_status
                        for n, (dest, topic) in enumerate(dests):
                            try:
                                result = await deliver(sender, source, msg, dest, shown, prefs, topic)
                            except Exception:
                                if n == 0:
                                    raise
                                log.warning("Extra target %s failed", dest, exc_info=True)
                                continue
                            if n == 0:
                                sent = result
                            if result and autodelete and getattr(result, "id", None):
                                await db.schedule_delete(dest, result.id, time.time() + autodelete * 60,
                                                         uid if sender is not bot else 0)
                        if sent:
                            size += media_size(msg)
                if sent:
                    stats["done"] += 1
                else:
                    stats["skipped"] += 1
                    if total == 1:
                        await bot.send_message(uid, await tx(uid, "not_found") + ("" if user else await tx(uid, "try_login")))
            except Exception as e:
                stats["failed"] += 1
                failed.append(msg_id)
                log.warning("Post %s/%s failed: %s", chat, msg_id, e)
                await note_failure()
                if total == 1:
                    hint = await tx(uid, "custom_hint") if sender is not bot else ""
                    await bot.send_message(uid, await tx(uid, "post_fail", e=e) + hint)
            finally:
                # skipped, failed and stopped posts don't use up the quota
                if not sent and not paid_user:
                    await db.refund_quota(uid)
                await file_status.delete()
            await db.save_progress(uid, i + 1, stats, failed, size)
            if total > 1 and (i + 1) % 5 == 0:
                await safe_edit(status, report(await tx(uid, "t_running"), total, stats, size, started))
            if i + 1 < total:
                await asyncio.sleep(DELAY)
        else:
            title_key = "t_done"
        await db.drop_job(uid)
        text = report(await tx(uid, title_key), total, stats, size, started)
        if failed:
            await db.set_fields(uid, last_failed={"chat": chat, "ids": failed[:500], "needs_login": needs_login})
            text += "\n" + await tx(uid, "failed_ids", ids=", ".join(map(str, failed[:20])))
        else:
            await db.unset_fields(uid, "last_failed")
        await status.finish(text)
        if stats["done"]:
            await db.push_history(uid, {"src": source_label(chat, ids), "at": time.time(), "done": stats["done"]})
        if total > 1:
            await send_log(uid, name, chat, ids, stats)
    except asyncio.CancelledError:
        if await db.get_job(uid):
            raise  # the process is shutting down: the batch resumes after the restart
        await file_status.delete()
        await status.finish(report(await tx(uid, "t_stopped"), total, stats, size, started))
        if total > 1:
            await send_log(uid, name, chat, ids, stats)
    except Exception as e:
        log.exception("Batch crashed")
        await admin.alert("crash", f"🔴 A batch crashed for user {uid}: {e}")
        await db.drop_job(uid)
        await status.finish(f"Error: {e}")

def launch(uid, name, job):
    task = asyncio.create_task(run(uid, name, job))
    tasks[uid] = task
    task.add_done_callback(lambda t: tasks.pop(uid, None) if tasks.get(uid) is t else None)

def premium_button(label):
    return Markup([[Button(label, callback_data="menu:premium")]])

async def start_batch(uid, name, chat, ids, needs_login, reply):
    """Check limits, save the job (so it can resume) and start it."""
    if uid in tasks:
        return await reply(await tx(uid, "batch_running"))
    paid = await db.is_premium(uid)
    limit = PREMIUM_BATCH_LIMIT if paid else FREE_BATCH_LIMIT
    if len(ids) > limit:
        ids = ids[:limit]
        await reply(await tx(uid, "cap", limit=limit, first=ids[0], last=ids[-1]),
                    reply_markup=None if paid else premium_button(await tx(uid, "btn_premium")))
    if uid in tasks:  # checked again because of the awaits above
        return
    job = {"name": name, "chat": chat, "ids": ids, "needs_login": needs_login, "pos": 0, "resumes": 0,
           "stats": {"done": 0, "skipped": 0, "failed": 0}, "failed": [], "size": 0, "started": time.time()}
    await db.save_job(uid, job)
    launch(uid, name, job)

async def resume_jobs():
    jobs = await db.all_jobs()
    for job in jobs:
        uid = job.pop("_id")
        job["resumes"] = job.get("resumes", 0) + 1
        if job["resumes"] > 5:  # keeps crashing: give up
            await db.drop_job(uid)
            continue
        await db.save_job(uid, job)
        launch(uid, job["name"], job)
    if jobs:
        await admin.alert("restart", f"♻️ Bot restarted. Resumed {len(jobs)} running batch(es).", cooldown=0)

async def reset_flow(uid):
    states.pop(uid, None)
    await login.abort(uid)

# ---------------- start, help, info ----------------
async def reward_referrer(uid):
    referrer, count = await db.claim_referral(uid)
    if not referrer:
        return
    until = await db.add_premium(referrer, 1)
    bonus = {5: 7, 10: 30}.get(count, 0)
    if bonus:
        until = await db.add_premium(referrer, bonus)
    try:
        await bot.send_message(referrer, await tx(referrer, "ref_new", until=premium.ist(until), count=count)
                               + (await tx(referrer, "ref_bonus", days=bonus) if bonus else ""))
    except Exception as e:
        log.warning("Referral notice failed: %s", e)

@bot.on_message(filters.command("start") & private)
async def start_cmd(_, m):
    uid = m.from_user.id
    await reset_flow(uid)
    args = m.command[1:]
    if args and args[0].startswith("ref_") and args[0][4:].isdigit():
        await db.set_referrer(uid, int(args[0][4:]))  # before register()
    await db.register(uid, m.from_user.first_name or "")
    if not await joined(m):
        return
    await reward_referrer(uid)
    links = (("Telegram", JOIN_LINK), ("YouTube", YOUTUBE_LINK), ("Contact Admin", ADMIN_CONTACT))
    rows = [[Button(t, url=u)] for t, u in links if u]
    rows.append([Button("📖 Help", callback_data="help:0"), Button("💎 Premium", callback_data="menu:premium")])
    rows.append([Button("🆕 What's New", callback_data="menu:whatsnew"), Button("🌐 Language", callback_data="menu:language")])
    text = START_TEXT.format(name=html.escape((m.from_user.first_name or "").upper()))
    if WELCOME_PHOTO:
        try:
            return await m.reply_photo(WELCOME_PHOTO, caption=text, reply_markup=Markup(rows))
        except Exception as e:
            log.warning("Welcome photo failed: %s", e)
    await m.reply_text(text, reply_markup=Markup(rows))

@bot.on_callback_query(filters.regex(r"^menu:"))
async def menu_click(_, q):
    uid, what = q.from_user.id, q.data.split(":")[1]
    if what == "premium":
        await q.message.reply_text(await premium.plan_text(uid), reply_markup=await premium.plan_markup(uid))
    elif what == "whatsnew":
        await q.message.reply_text(await lang.whatsnew(uid), parse_mode=ParseMode.DISABLED)
    elif what == "language":
        await q.message.reply_text(await tx(uid, "choose_lang"), reply_markup=language_markup())
    await q.answer()

def language_markup():
    return Markup([[Button("🇮🇳 हिंदी", callback_data="lang:hi"), Button("🇬🇧 English", callback_data="lang:en")]])

@bot.on_message(filters.command("language") & private)
async def language_cmd(_, m):
    await m.reply_text(await tx(m.from_user.id, "choose_lang"), reply_markup=language_markup())

@bot.on_callback_query(filters.regex(r"^lang:"))
async def language_click(_, q):
    uid, code = q.from_user.id, q.data.split(":")[1]
    await lang.set_lang(uid, code)
    await q.message.reply_text(await tx(uid, "lang_set"))
    await q.answer()

@bot.on_message(filters.command("help") & private)
async def help_cmd(_, m):
    pages = await lang.help_pages(m.from_user.id)
    await m.reply_text(pages[0], reply_markup=help_markup(0, len(pages) - 1))

@bot.on_callback_query(filters.regex(r"^help:"))
async def help_click(_, q):
    page = int(q.data.split(":")[1])
    pages = await lang.help_pages(q.from_user.id)
    if q.message.photo:
        await q.message.reply_text(pages[page], reply_markup=help_markup(page, len(pages) - 1))
    else:
        await q.message.edit_text(pages[page], reply_markup=help_markup(page, len(pages) - 1))
    await q.answer()

@bot.on_message(filters.command("whatsnew") & private)
async def whatsnew_cmd(_, m):
    await m.reply_text(await lang.whatsnew(m.from_user.id), parse_mode=ParseMode.DISABLED)

@bot.on_message(filters.command("faq") & private)
async def faq_cmd(_, m):
    await m.reply_text(await tx(m.from_user.id, "faq", fdaily=FREE_DAILY_LIMIT, fbatch=FREE_BATCH_LIMIT,
                                batch=PREMIUM_BATCH_LIMIT))

@bot.on_message(filters.command("ping") & private)
async def ping_cmd(_, m):
    began = time.time()
    sent = await m.reply_text("🏓")
    ms = int((time.time() - began) * 1000)
    await safe_edit(sent, await tx(m.from_user.id, "pong", ms=ms, up=fmt_time(time.time() - STARTED),
                                   active=len(tasks), queue=slots.queued()))

@bot.on_message(filters.command("top") & private)
async def top_cmd(_, m):
    uid = m.from_user.id
    rows = await db.top_referrers(10)
    lines = [f"{n}. {(r.get('name') or 'User')[:14]} - {r['referrals']}" for n, r in enumerate(rows, 1)]
    await m.reply_text(await tx(uid, "top_head") + "\n\n" + ("\n".join(lines) or "-"),
                       parse_mode=ParseMode.DISABLED)

@bot.on_message(filters.command("history") & private)
async def history_cmd(_, m):
    uid = m.from_user.id
    rows = (await db.get_user(uid)).get("history", [])[-10:][::-1]
    lines = [f"• {premium.day(r['at'])} | {r['src']} | {r['done']}" for r in rows]
    await m.reply_text(await tx(uid, "history_head") + "\n\n" + ("\n".join(lines) or await tx(uid, "history_none")),
                       parse_mode=ParseMode.DISABLED)

@bot.on_message(filters.command("profile") & private)
async def profile_cmd(_, m):
    uid = m.from_user.id
    doc = await db.get_user(uid)
    until = doc["premium_until"]
    paid = await db.is_premium(uid)
    plan = "Owner" if uid in OWNER_ID else (f"Premium (till {premium.day(until)})" if paid else "Free")
    left = await tx(uid, "unlimited") if paid else (
        f"{max(FREE_DAILY_LIMIT - await db.used_today(uid), 0)}/{FREE_DAILY_LIMIT} " + await tx(uid, "left"))
    link = f"https://t.me/{(await bot.get_me()).username}?start=ref_{uid}"
    await m.reply_text(
        f"👤 **Profile**\n\nID: `{uid}`\nPlan: {plan}\nReferrals: {doc.get('referrals', 0)}\n"
        f"Today limit: {left}\n\n{await tx(uid, 'ref_link')}\n`{link}`",
        reply_markup=Markup([[Button(await tx(uid, "btn_share"),
                                     url=f"https://t.me/share/url?url={quote(link, safe='')}")]]))

@bot.on_message(filters.command("redeem") & private)
async def redeem_cmd(_, m):
    uid, args = m.from_user.id, m.command[1:]
    await reset_flow(uid)
    if len(args) != 1:
        return await m.reply_text("Use: /redeem CODE")
    if not await joined(m):
        return
    coupon = await db.use_coupon(args[0].upper(), uid)
    if not coupon:
        return await m.reply_text(await tx(uid, "coupon_bad"))
    await premium.grant(uid, coupon["days"])

@bot.on_message(filters.command("support") & private)
async def support_cmd(_, m):
    uid = m.from_user.id
    await reset_flow(uid)
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) != 2:
        return await m.reply_text("Use: /support your message")
    if time.time() - last_support.get(uid, 0) < 60:
        return await m.reply_text(await tx(uid, "wait_minute"))
    last_support[uid] = time.time()
    await premium.notify_owners(f"🆘 Support from {uid}:\n\n{parts[1][:3000]}\n\nReply: /reply {uid} text",
                                parse_mode=ParseMode.DISABLED)
    await m.reply_text(await tx(uid, "support_sent"))

# ---------------- login, bot, stop, retry ----------------
@bot.on_message(filters.command("login") & private)
async def login_cmd(_, m):
    await reset_flow(m.from_user.id)
    if not await joined(m):
        return
    await login.start(m.from_user.id)
    await m.reply_text(await tx(m.from_user.id, "login_ask"))

@bot.on_message(filters.command("session") & private)
async def session_cmd(_, m):
    await reset_flow(m.from_user.id)
    if not await joined(m):
        return
    states[m.from_user.id] = ("session", None)
    await m.reply_text(await tx(m.from_user.id, "session_ask"))

@bot.on_message(filters.command("logout") & private)
async def logout_cmd(_, m):
    uid = m.from_user.id
    await stop_batch(uid)
    try:
        await login.logout(uid)
        await m.reply_text(await tx(uid, "logout_ok"))
    except Exception as e:
        await m.reply_text(await tx(uid, "logout_partial", e=e))

@bot.on_message(filters.command("setbot") & private)
async def setbot_cmd(_, m):
    uid, args = m.from_user.id, m.command[1:]
    if not await db.is_premium(uid):
        return await m.reply_text(await tx(uid, "premium_only"),
                                  reply_markup=premium_button(await tx(uid, "btn_premium")))
    if len(args) != 1:
        return await m.reply_text("Use: /setbot BOT_TOKEN")
    try:
        await m.delete()
    except Exception:
        pass
    try:
        username = await login.set_bot(uid, args[0])
        await m.reply_text(await tx(uid, "bot_set", u=username))
    except Exception as e:
        await m.reply_text(await tx(uid, "bot_bad", e=e))

@bot.on_message(filters.command("rembot") & private)
async def rembot_cmd(_, m):
    await login.remove_bot(m.from_user.id)
    await m.reply_text(await tx(m.from_user.id, "bot_removed"))

@bot.on_message(filters.command(["stop", "cancel"]) & private)
async def stop_cmd(_, m):
    uid = m.from_user.id
    busy = uid in states or uid in login.pending
    await reset_flow(uid)
    stopped = await stop_batch(uid)
    await m.reply_text(await tx(uid, "stopped" if stopped or busy else "nothing_running"))

@bot.on_callback_query(filters.regex(r"^stop:"))
async def stop_click(_, q):
    uid = q.from_user.id
    if str(uid) != q.data.split(":")[1]:
        return await q.answer("Not yours.", show_alert=True)
    await stop_batch(uid)
    await q.answer(await tx(uid, "stopped"))

@bot.on_message(filters.command("retry") & private)
async def retry_cmd(_, m):
    uid = m.from_user.id
    await reset_flow(uid)
    if not await joined(m):
        return
    doc = await db.get_user(uid)
    failed = doc.get("last_failed")
    if not failed or not failed.get("ids"):
        return await m.reply_text(await tx(uid, "no_failed"))
    await start_batch(uid, m.from_user.first_name or "", failed["chat"], failed["ids"],
                      failed["needs_login"], m.reply_text)

# ---------------- plain messages ----------------
@bot.on_message((filters.text | filters.photo | filters.video | filters.document) & private & ~filters.regex(r"^/"))
async def any_message(_, m):
    uid = m.from_user.id
    text = (m.text or "").strip()
    if uid in login.pending:
        if not text:
            return
        try:
            await m.delete()  # keep OTP/password out of chat history
        except Exception:
            pass
        return await m.reply_text(await login.handle(uid, text))

    if uid in states:
        kind, extra = states[uid]
        if kind == "session":
            states.pop(uid)
            try:
                await m.delete()
            except Exception:
                pass
            try:
                await login.add_session(uid, text)
                return await m.reply_text(await tx(uid, "session_ok"))
            except Exception as e:
                return await m.reply_text(await tx(uid, "session_bad", e=e))
        if kind == "admin":
            return await admin.on_input(m, extra)
        if kind == "shot":
            finished, reply = await premium.submit_screenshot(m, extra)
            if finished:
                states.pop(uid, None)
        elif kind == "transfer":
            states.pop(uid)
            reply = await premium.transfer(uid, text)
        else:
            reply = await settings.save_setting(m, extra)
            states.pop(uid, None)
        return await m.reply_text(reply)

    if not text:
        return
    link = parse_link(text)
    if not link:
        return await m.reply_text(await tx(uid, "usage"))
    if not await joined(m):
        return
    chat, first, last, needs_login = link
    await start_batch(uid, m.from_user.first_name or "", chat, list(range(first, last + 1)),
                      needs_login, m.reply_text)

# ---------------- background work ----------------
async def background_loop():
    """Auto-delete due files and send premium expiry reminders."""
    last_reminder = 0
    while True:
        try:
            while True:
                job = await db.deletions.find_one_and_delete({"at": {"$lte": time.time()}})
                if not job:
                    break
                client = bot
                if job["sender"]:
                    client = await login.get_custom_bot(job["sender"]) or bot
                try:
                    await client.delete_messages(job["chat"], job["msg"])
                except Exception as e:
                    log.debug("Auto-delete failed: %s", e)
            if time.time() - last_reminder > 3600:
                last_reminder = time.time()
                await remind()
        except Exception:
            log.exception("Background loop failed")
        await asyncio.sleep(30)

async def remind():
    now = time.time()
    for d in await db.users.find({"premium_until": {"$gt": now, "$lt": now + 2 * 86400}}).to_list(None):
        if d.get("reminder_ok") and d.get("reminded") != d["premium_until"]:
            await db.set_fields(d["user_id"], reminded=d["premium_until"])
            await notify(d["user_id"], "expiring", until=premium.ist(d["premium_until"]))
    for d in await db.users.find({"premium_until": {"$gt": 0, "$lt": now}}).to_list(None):
        if d.get("reminder_ok") and d.get("expired_notice") != d["premium_until"]:
            await db.set_fields(d["user_id"], expired_notice=d["premium_until"])
            await notify(d["user_id"], "expired")

async def notify(uid, key, **kw):
    try:
        await bot.send_message(uid, await tx(uid, key, **kw),
                               reply_markup=premium_button(await tx(uid, "btn_renew")))
    except Exception as e:
        log.debug("Reminder to %s failed: %s", uid, e)

async def register_commands():
    commands = [BotCommand(c, d) for c, d in COMMANDS]
    await bot.set_bot_commands(commands)
    for owner in OWNER_ID:  # only owners see /admin in the menu
        try:
            await bot.set_bot_commands(commands + [BotCommand("admin", "Admin panel")],
                                       scope=BotCommandScopeChat(owner))
        except Exception as e:
            log.warning("Admin menu failed for %s: %s", owner, e)

async def health(_):
    return web.Response(text="OK")

async def main():
    server = web.Application()
    server.router.add_get("/", health)
    runner = web.AppRunner(server)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    await bot.start()
    try:
        await register_commands()
        await lang.ensure_whatsnew()
    except Exception as e:
        log.warning("Startup setup failed: %s", e)
    admin.refresh_menu = register_commands
    helpers = [asyncio.create_task(admin.scheduler()), asyncio.create_task(background_loop())]
    await resume_jobs()
    log.info("Bot started")
    await idle()
    for task in helpers:
        task.cancel()
    await bot.stop()
    await runner.cleanup()

if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(main())
