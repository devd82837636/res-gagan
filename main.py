import asyncio
import html
import logging
import time

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("pyrogram").setLevel(logging.WARNING)

from aiohttp import web
from pyrogram import filters, idle
from pyrogram.enums import ParseMode
from pyrogram.types import BotCommand, BotCommandScopeChat

import admin
import db
import login
import premium
import settings
from config import (ADMIN_CONTACT, DELAY, FREE_BATCH_LIMIT, FREE_DAILY_LIMIT, FREE_TAG,
                    JOIN_LINK, LOG_CHANNEL, MAX_CONCURRENT, OWNER_ID, PORT,
                    PREMIUM_BATCH_LIMIT, WELCOME_PHOTO, YOUTUBE_LINK)
from core import Button, Markup, bot, can_manage, joined, private, states, tasks
from links import parse_link
from urllib.parse import quote
from saver import deliver, fetch, retry

log = logging.getLogger("saver")
slots = asyncio.Semaphore(MAX_CONCURRENT)
last_support = {}

USAGE = ("Sahi link bhejo, jaise:\n"
         "Public: https://t.me/ChannelName/101\n"
         "Private: https://t.me/c/123456/101 (pehle /login)\n"
         "Range: https://t.me/ChannelName/101-110")
START_TEXT = ("👋 𝗛𝗜 <b>{name}</b>\n\n"
              "𝙄 𝘾𝘼𝙉 𝙎𝘼𝙑𝙀 𝙋𝙐𝘽𝙇𝙄𝘾/𝙋𝙍𝙄𝙑𝘼𝙏𝙀 𝙍𝙀𝙎𝙏𝙍𝙄𝘾𝙏𝙀𝘿 𝘾𝙃𝘼𝙉𝙉𝙀𝙇 𝘾𝙊𝙉𝙏𝙀𝙉𝙏\n\n\n"
              "𝙎𝙚𝙣𝙙 𝙡𝙞𝙣𝙠 𝙡𝙞𝙠𝙚:\n"
              "• https://t.me/tempmail_dev/101-120\n"
              "• https://t.me/c/123456/101")
PAGES = [
    "**📥 Saving (1/4)**\n\n"
    "**Single post:** link bhejo\n`https://t.me/ChannelName/101`\n\n"
    "**Range:** ek saath kai posts\n`https://t.me/ChannelName/101-120`\n\n"
    "**Private channel:** pehle /login, aap channel me joined ho\n`https://t.me/c/123456/101`\n\n"
    "**/stop** - chal raha batch ya step rokta hai\nExample: `/stop`\n\n"
    "**/login** - phone aur OTP se login\nExample: `/login`, phir `+919876543210`\n\n"
    "**/session** - apni Pyrogram V2 session string add karo\nExample: `/session`, phir string paste karo\n\n"
    "**/logout** - login hata do\nExample: `/logout`",
    "**✏️ Caption (2/4)**\n\n"
    "**/caption_above** - caption media ke upar/neeche\nExample: `/caption_above`\n\n"
    "**/set_replace** - caption me shabd badlo\nExample: `/set_replace @oldchannel | @mychannel`\n\n"
    "**/remove_replace** - replace rule hatao\nExample: `/remove_replace @oldchannel`\n\n"
    "**/set_delete** - caption se text hatao\nExample: `/set_delete Join Now`\n\n"
    "**/remove_delete** - delete rule hatao\nExample: `/remove_delete Join Now`\n\n"
    "**/set_footer** - har caption ke end me text\nExample: `/set_footer Shared by @mychannel`\n\n"
    "**/remove_footer** - footer hatao\nExample: `/remove_footer`",
    "**📁 Files (3/4)**\n\n"
    "**/set_chat** - files group/channel me bhejo (aap aur bot admin hon)\nExample: `/set_chat -1001234567890`\n\n"
    "**/remove_chat** - wapas private chat me\nExample: `/remove_chat`\n\n"
    "**/rename** - file name me tag\nExample: `/rename @mychannel`\n\n"
    "**/setthumb** - apna thumbnail\nExample: `/setthumb`, phir photo bhejo\n\n"
    "**/rmthumb** - thumbnail hatao\nExample: `/rmthumb`\n\n"
    "**/reset** - sab settings saaf\nExample: `/reset`\n\n"
    "**/setbot** - apne bot se files pao (premium)\nExample: `/setbot 123456:ABC-token`\n\n"
    "**/rembot** - apna bot hatao\nExample: `/rembot`",
    "**👤 Account (4/4)**\n\n"
    "**/start** - bot shuru karo\nExample: `/start`\n\n"
    "**/help** - ye help\nExample: `/help`\n\n"
    "**/profile** - ID, plan, referrals, aaj ki limit\nExample: `/profile`\n\n"
    "**/premium** - plans, payment aur transfer\nExample: `/premium`, phir `30 Days` dabao\n\n"
    "**/terms** - niyam\nExample: `/terms`\n\n"
    "**/redeem** - gift coupon se premium\nExample: `/redeem ABC123`\n\n"
    "**/support** - admin ko message\nExample: `/support payment ke baad premium nahi mila`\n\n"
    "**/whatsnew** - naye updates\nExample: `/whatsnew`\n\n"
    "**Referral:** /profile me apna link lo. Har naye user par 1 din premium free.",
]
COMMANDS = [
    ("start", "Start"), ("help", "All commands with examples"), ("profile", "My profile"),
    ("premium", "Buy or transfer premium"), ("stop", "Stop batch or current step"),
    ("login", "Login"), ("logout", "Logout"), ("session", "Add session string"),
    ("set_chat", "Set target chat"), ("remove_chat", "Use private chat"),
    ("caption_above", "Caption above/below"), ("set_replace", "Replace text"),
    ("remove_replace", "Remove a replace rule"), ("set_delete", "Delete text"),
    ("remove_delete", "Remove a delete rule"), ("set_footer", "Set footer"),
    ("remove_footer", "Remove footer"), ("rename", "File name tag"), ("setthumb", "Set thumbnail"),
    ("rmthumb", "Remove thumbnail"), ("reset", "Reset settings"), ("setbot", "Add your bot"),
    ("rembot", "Remove your bot"), ("redeem", "Redeem a coupon"),
    ("support", "Message the admin"), ("whatsnew", "What's new"), ("terms", "Terms")]

def help_markup(page):
    nav = []
    if page:
        nav.append(Button("Back", callback_data=f"help:{page - 1}"))
    if page < len(PAGES) - 1:
        nav.append(Button("Next", callback_data=f"help:{page + 1}"))
    return Markup([nav])

class FileStatus:
    """Per-file progress message, created only if a download really happens."""
    def __init__(self, m):
        self.m, self.msg = m, None

    async def edit_text(self, text):
        if self.msg:
            await self.msg.edit_text(text)
        else:
            self.msg = await self.m.reply_text(text)

    async def delete(self):
        if self.msg:
            try:
                await self.msg.delete()
            except Exception:
                pass
            self.msg = None

def report(title, total, stats):
    done, skipped, failed = stats["done"], stats["skipped"], stats["failed"]
    processed = done + skipped + failed
    filled = processed * 10 // total
    return (f"{title}\n[{'█' * filled}{'░' * (10 - filled)}] {processed}/{total}\n"
            f"Done: {done} | Skipped: {skipped} | Failed: {failed}")

async def safe_edit(msg, text):
    try:
        await retry(msg.edit_text, text)
    except Exception as e:
        log.warning("Status edit failed: %s", e)

async def send_log(m, chat, first, last, stats):
    if not LOG_CHANNEL:
        return
    name = html.escape(m.from_user.first_name or "")
    try:
        await retry(bot.send_message, LOG_CHANNEL,
                    f"Batch report\nUser: {name} ({m.from_user.id})\nSource: {chat}\n"
                    f"Range: {first}-{last}\nDone: {stats['done']} | Skipped: {stats['skipped']}"
                    f" | Failed: {stats['failed']}")
    except Exception as e:
        log.warning("Log channel failed: %s", e)

async def run(m, link):
    uid = m.from_user.id
    chat, first, last, needs_login = link
    total = last - first + 1
    stats = {"done": 0, "skipped": 0, "failed": 0}
    title = "Stopped"
    status = await m.reply_text("Shuru ho raha hai...")
    file_status = FileStatus(m)
    try:
        paid_user = await db.is_premium(uid)
        prefs = await db.get_user(uid)
        if not paid_user and FREE_TAG:
            prefs["rename"] = FREE_TAG
        user = await login.get_client(uid)
        if needs_login and not user:
            await status.edit_text("Is link ke liye pehle /login karo.")
            return

        sender = bot
        if paid_user:
            try:
                sender = await login.get_custom_bot(uid) or bot
            except Exception as e:
                await m.reply_text(f"Custom bot start nahi hua, main bot se bhej raha hoon: {e}")
        dest, topic = uid, None
        if prefs["target_chat"]:
            target, _, thread = prefs["target_chat"].partition("/")
            if not await can_manage(sender, int(target), uid):
                await status.edit_text("Target chat ke aap admin nahi ho. /remove_chat ya /set_chat karo.")
                return
            dest, topic = int(target), int(thread) if thread else None

        if total > 1:
            await safe_edit(status, report("Batch chal raha hai", total, stats))
        for i, msg_id in enumerate(range(first, last + 1)):
            if not paid_user and not await db.take_quota(uid, FREE_DAILY_LIMIT):
                title = "Stopped (aaj ka free quota khatam, /premium dekho)"
                break
            ok = False
            try:
                async with slots:
                    msg, source = await fetch(sender, user, chat, msg_id, needs_login)
                    ok = bool(msg) and await deliver(
                        sender, source, msg, dest, status if total == 1 else file_status, prefs, topic)
                stats["done" if ok else "skipped"] += 1
                if not ok and total == 1:
                    await m.reply_text("Message nahi mila." + ("" if user else " /login try karo."))
            except Exception as e:
                stats["failed"] += 1
                log.warning("Post %s/%s failed: %s", chat, msg_id, e)
                if total == 1:
                    hint = " (apne custom bot me /start bhejo)" if sender is not bot else ""
                    await m.reply_text(f"Fail: {e}{hint}")
            finally:
                # skipped, failed and stopped posts don't use up the quota
                if not ok and not paid_user:
                    await db.refund_quota(uid)
                await file_status.delete()
            if total > 1 and (i + 1) % 5 == 0:
                await safe_edit(status, report("Batch chal raha hai", total, stats))
            if i + 1 < total:
                await asyncio.sleep(DELAY)
        else:
            title = "Completed"
        await safe_edit(status, report(title, total, stats))
        if total > 1:
            await send_log(m, chat, first, last, stats)
    except asyncio.CancelledError:
        await file_status.delete()
        await safe_edit(status, report("Stopped", total, stats))
        if total > 1:
            await send_log(m, chat, first, last, stats)
    except Exception as e:
        log.exception("Batch crashed")
        await safe_edit(status, f"Error: {e}")

async def start_batch(m, link):
    uid = m.from_user.id
    chat, first, last, needs_login = link
    limit = PREMIUM_BATCH_LIMIT if await db.is_premium(uid) else FREE_BATCH_LIMIT
    if uid in tasks:
        return await m.reply_text("Ek batch pehle se chal raha hai. /stop karo.")
    if last - first + 1 > limit:
        last = first + limit - 1
        await m.reply_text(f"Aapke plan ki batch limit {limit} hai, {first}-{last} save karunga.")
    if uid in tasks:  # checked again because of the awaits above
        return
    tasks[uid] = asyncio.create_task(run(m, (chat, first, last, needs_login)))
    tasks[uid].add_done_callback(lambda _: tasks.pop(uid, None))

async def reset_flow(uid):
    states.pop(uid, None)
    await login.abort(uid)

async def reward_referrer(uid):
    referrer = await db.claim_referral(uid)
    if not referrer:
        return
    until = await db.add_premium(referrer, 1)
    try:
        await bot.send_message(referrer, "🎉 Naya referral! 1 din premium mila. "
                                         f"Valid till {premium.ist(until)}")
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
    rows.append([Button("Help", callback_data="help:0"), Button("💎 Premium", callback_data="menu:premium")])
    text = START_TEXT.format(name=html.escape((m.from_user.first_name or "").upper()))
    if WELCOME_PHOTO:
        try:
            return await m.reply_photo(WELCOME_PHOTO, caption=text, reply_markup=Markup(rows))
        except Exception as e:
            log.warning("Welcome photo failed: %s", e)
    await m.reply_text(text, reply_markup=Markup(rows))

@bot.on_callback_query(filters.regex(r"^menu:premium"))
async def premium_button(_, q):
    await q.message.reply_text(premium.plan_text(), reply_markup=premium.plan_markup())
    await q.answer()

@bot.on_message(filters.command("profile") & private)
async def profile_cmd(_, m):
    uid = m.from_user.id
    doc = await db.get_user(uid)
    until = doc["premium_until"]
    paid = await db.is_premium(uid)
    if uid in OWNER_ID:
        plan = "Owner"
    else:
        plan = f"Premium (till {premium.day(until)})" if paid else "Free"
    left = "Unlimited" if paid else (
        f"{max(FREE_DAILY_LIMIT - await db.used_today(uid), 0)}/{FREE_DAILY_LIMIT} left")
    username = (await bot.get_me()).username
    link = f"https://t.me/{username}?start=ref_{uid}"
    await m.reply_text(
        f"👤 **Profile**\n\nID: `{uid}`\nPlan: {plan}\nReferrals: {doc.get('referrals', 0)}\n"
        f"Today limit: {left}\n\nReferral link:\n`{link}`",
        reply_markup=Markup([[Button("Share & earn 1 day premium",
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
        return await m.reply_text("Code galat hai, khatam ho gaya ya aap use kar chuke ho.")
    await premium.grant(uid, coupon["days"])

@bot.on_message(filters.command("support") & private)
async def support_cmd(_, m):
    uid = m.from_user.id
    await reset_flow(uid)
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) != 2:
        return await m.reply_text("Use: /support aapka message")
    if time.time() - last_support.get(uid, 0) < 60:
        return await m.reply_text("1 minute baad dobara bhejo.")
    last_support[uid] = time.time()
    await premium.notify_owners(f"🆘 Support from {uid}:\n\n{parts[1][:3000]}\n\nJawab: /reply {uid} text",
                                parse_mode=ParseMode.DISABLED)
    await m.reply_text("Message admin ko bhej diya.")

@bot.on_message(filters.command("whatsnew") & private)
async def whatsnew_cmd(_, m):
    await m.reply_text(await db.get_setting("whatsnew", "Abhi koi naya update nahi."),
                       parse_mode=ParseMode.DISABLED)

@bot.on_message(filters.command("help") & private)
async def help_cmd(_, m):
    await m.reply_text(PAGES[0], reply_markup=help_markup(0))

@bot.on_callback_query(filters.regex(r"^help:"))
async def help_click(_, q):
    page = int(q.data.split(":")[1])
    if q.message.photo:
        await q.message.reply_text(PAGES[page], reply_markup=help_markup(page))
    else:
        await q.message.edit_text(PAGES[page], reply_markup=help_markup(page))
    await q.answer()

@bot.on_message(filters.command("login") & private)
async def login_cmd(_, m):
    await reset_flow(m.from_user.id)
    if not await joined(m):
        return
    await login.start(m.from_user.id)
    await m.reply_text("Phone number bhejo (+91...). /stop se rok sakte ho.")

@bot.on_message(filters.command("session") & private)
async def session_cmd(_, m):
    await reset_flow(m.from_user.id)
    if not await joined(m):
        return
    states[m.from_user.id] = ("session", None)
    await m.reply_text("Pyrogram V2 session string bhejo. Ye aapke account ka poora access deta hai, "
                       "sirf apna hi daalo.")

@bot.on_message(filters.command("logout") & private)
async def logout_cmd(_, m):
    uid = m.from_user.id
    if uid in tasks:
        tasks[uid].cancel()
    try:
        await login.logout(uid)
        await m.reply_text("Logout ho gaya.")
    except Exception as e:
        await m.reply_text(f"Session DB se hata diya, par Telegram error: {e}")

@bot.on_message(filters.command("setbot") & private)
async def setbot_cmd(_, m):
    uid, args = m.from_user.id, m.command[1:]
    if not await db.is_premium(uid):
        return await m.reply_text("Custom bot sirf premium ke liye hai. /premium dekho.")
    if len(args) != 1:
        return await m.reply_text("Use: /setbot BOT_TOKEN")
    try:
        await m.delete()
    except Exception:
        pass
    try:
        username = await login.set_bot(uid, args[0])
        await m.reply_text(f"@{username} set ho gaya. Us bot me /start zaroor bhejo.")
    except Exception as e:
        await m.reply_text(f"Token kaam nahi kiya: {e}")

@bot.on_message(filters.command("rembot") & private)
async def rembot_cmd(_, m):
    await login.remove_bot(m.from_user.id)
    await m.reply_text("Custom bot hata diya.")

@bot.on_message(filters.command(["stop", "cancel"]) & private)
async def stop_cmd(_, m):
    uid = m.from_user.id
    busy = uid in states or uid in login.pending
    await reset_flow(uid)
    task = tasks.get(uid)
    if task:
        task.cancel()
    await m.reply_text("Rok diya." if task or busy else "Kuch chal nahi raha.")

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
                return await m.reply_text("Session add ho gaya.")
            except Exception as e:
                return await m.reply_text(f"Session kaam nahi kiya: {e}")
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
        return await m.reply_text(USAGE)
    if not await joined(m):
        return
    await start_batch(m, link)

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
    except Exception as e:
        log.warning("Command menu failed: %s", e)
    admin.refresh_menu = register_commands
    scheduler = asyncio.create_task(admin.scheduler())
    log.info("Bot started")
    await idle()
    scheduler.cancel()
    await bot.stop()
    await runner.cleanup()

if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(main())
