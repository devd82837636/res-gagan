import asyncio
import html
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("pyrogram").setLevel(logging.WARNING)

from aiohttp import web
from pyrogram import filters, idle
from pyrogram.types import BotCommand, BotCommandScopeChat

import db
import login
import premium
import settings
from config import (ADMIN_CONTACT, DELAY, FREE_BATCH_LIMIT, FREE_DAILY_LIMIT, FREE_TAG,
                    JOIN_LINK, LOG_CHANNEL, MAX_CONCURRENT, OWNER_ID, PORT,
                    PREMIUM_BATCH_LIMIT, WELCOME_PHOTO, YOUTUBE_LINK)
from core import Button, Markup, bot, can_manage, joined, private, states, tasks
from links import parse_link
from saver import deliver, fetch, retry

log = logging.getLogger("saver")
slots = asyncio.Semaphore(MAX_CONCURRENT)

USAGE = ("Sahi link bhejo, jaise:\n"
         "Public: https://t.me/ChannelName/101\n"
         "Private: https://t.me/c/123456/101 (pehle /login)\n"
         "Range: https://t.me/ChannelName/101-110")
PAGES = [
    "Saving:\nLink ya range bhejo\n/batch <link> <count> - bhi chalta hai\n/stop - batch roko\n"
    "/login - private channel ke liye\n/session, /logout, /cancel",
    "Caption:\n/caption_above - upar/neeche\n/set_replace OLD | NEW\n/remove_replace OLD\n"
    "/set_delete TEXT\n/remove_delete TEXT\n/set_footer TEXT\n/remove_footer",
    "Files:\n/set_chat CHAT_ID, /remove_chat\n/rename - file name tag\n/setthumb, /rmthumb\n"
    "/settings - menu\n/reset\n/setbot, /rembot (premium)",
    "Account:\n/premium\n/plan\n/pay\n/transfer <user_id>\n/terms",
]
COMMANDS = [
    ("start", "Start"), ("help", "Commands"), ("batch", "Bulk save"), ("stop", "Stop batch"),
    ("login", "Login"), ("logout", "Logout"), ("session", "Add session string"),
    ("settings", "Settings menu"), ("set_chat", "Set target chat"), ("remove_chat", "Use private chat"),
    ("caption_above", "Caption above/below"), ("set_replace", "Replace text"),
    ("remove_replace", "Remove a replace rule"), ("set_delete", "Delete text"),
    ("remove_delete", "Remove a delete rule"), ("set_footer", "Set footer"),
    ("remove_footer", "Remove footer"), ("rename", "File name tag"), ("setthumb", "Set thumbnail"),
    ("rmthumb", "Remove thumbnail"), ("reset", "Reset settings"), ("setbot", "Add your bot"),
    ("rembot", "Remove your bot"), ("premium", "My plan"), ("plan", "Premium plans"),
    ("pay", "Buy premium"), ("transfer", "Transfer premium"), ("terms", "Terms"),
    ("cancel", "Cancel")]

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

@bot.on_message(filters.command("start") & private)
async def start_cmd(_, m):
    await reset_flow(m.from_user.id)
    await db.register(m.from_user.id, m.from_user.first_name or "")
    if not await joined(m):
        return
    links = (("Telegram", JOIN_LINK), ("YouTube", YOUTUBE_LINK), ("Contact Admin", ADMIN_CONTACT))
    rows = [[Button(t, url=u)] for t, u in links if u]
    rows.append([Button("Help", callback_data="help:0")])
    text = (f"Namaste {html.escape(m.from_user.first_name or '')}!\n\nMain restricted posts save "
            "kar sakta hoon. Link ya range bhejo; private ke liye /login karo.")
    if WELCOME_PHOTO:
        try:
            return await m.reply_photo(WELCOME_PHOTO, caption=text, reply_markup=Markup(rows))
        except Exception as e:
            log.warning("Welcome photo failed: %s", e)
    await m.reply_text(text, reply_markup=Markup(rows))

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

ADMIN_PROMPTS = {"add": "Bhejo: <user_id> <days>", "rem": "Bhejo: <user_id>",
                 "reset_limit": "Bhejo: <user_id>"}

async def admin_action(action, args):
    if action == "add":
        return await premium.admin_add(args)
    if action == "rem":
        return await premium.admin_rem(args)
    if action == "reset_limit":
        if len(args) != 1 or not args[0].isdigit():
            return "Format: <user_id>"
        await db.reset_quota(int(args[0]))
        return "Daily quota reset ho gaya."
    if action == "stats":
        return f"Total users: {await db.total_users()}\nActive batches: {len(tasks)}"
    if action == "menu":
        await register_commands()
        return "Command menu refresh ho gaya."
    return "Use: /admin add | rem | reset_limit | stats | menu"

# /add, /rem, /reset_limit, /stats also work directly; only /admin shows in the menu
@bot.on_message(filters.command(["admin", "add", "rem", "reset_limit", "stats"]) & private)
async def admin_cmd(_, m):
    uid = m.from_user.id
    if uid not in OWNER_ID:
        return
    await reset_flow(uid)
    name, args = m.command[0].lower(), m.command[1:]
    if name != "admin":
        return await m.reply_text(await admin_action(name, args))
    if args:
        return await m.reply_text(await admin_action(args[0].lower(), args[1:]))
    rows = [[("Add Premium", "add"), ("Remove Premium", "rem")],
            [("Reset Limit", "reset_limit"), ("Stats", "stats")],
            [("Refresh Menu", "menu")]]
    await m.reply_text("Admin panel:", reply_markup=Markup(
        [[Button(t, callback_data=f"adm:{k}") for t, k in row] for row in rows]))

@bot.on_callback_query(filters.regex(r"^adm:"))
async def admin_click(_, q):
    uid, action = q.from_user.id, q.data.split(":")[1]
    if uid not in OWNER_ID:
        return await q.answer("Sirf owner ke liye.", show_alert=True)
    await reset_flow(uid)
    if action in ADMIN_PROMPTS:
        states[uid] = ("admin", action)
        await q.message.reply_text(ADMIN_PROMPTS[action] + "\n/cancel se rok sakte ho.")
    else:
        await q.message.reply_text(await admin_action(action, []))
    await q.answer()

@bot.on_message(filters.command("login") & private)
async def login_cmd(_, m):
    await reset_flow(m.from_user.id)
    if not await joined(m):
        return
    await login.start(m.from_user.id)
    await m.reply_text("Phone number bhejo (+91...). /cancel se rok sakte ho.")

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
        return await m.reply_text("Custom bot sirf premium ke liye hai. /plan dekho.")
    if len(args) != 1:
        return await m.reply_text("Use: /setbot <bot_token>")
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

@bot.on_message(filters.command("stop") & private)
async def stop_cmd(_, m):
    task = tasks.get(m.from_user.id)
    if task:
        task.cancel()
    await m.reply_text("Batch rok raha hoon." if task else "Koi batch nahi chal raha.")

@bot.on_message(filters.command("cancel") & private)
async def cancel_cmd(_, m):
    uid = m.from_user.id
    await reset_flow(uid)
    if uid in tasks:
        tasks[uid].cancel()
    await m.reply_text("Cancelled.")

@bot.on_message(filters.command("batch") & private)
async def batch_cmd(_, m):
    parts = m.command[1:]
    await reset_flow(m.from_user.id)
    if not await joined(m):
        return
    link = parse_link(parts[0]) if parts else None
    if link and len(parts) == 2 and parts[1].isdigit() and int(parts[1]) > 0:
        chat, first, _last, needs_login = link
        link = (chat, first, first + int(parts[1]) - 1, needs_login)
    elif len(parts) != 1:
        link = None
    if not link:
        return await m.reply_text(USAGE)
    await start_batch(m, link)

@bot.on_message((filters.text | filters.photo) & private & ~filters.regex(r"^/"))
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
            states.pop(uid)
            reply = await admin_action(extra, text.split()) if uid in OWNER_ID else "Not allowed."
        elif kind == "utr":
            reply = await premium.submit_utr(m, extra)
            if not reply.startswith("UTR 12"):
                states.pop(uid, None)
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
    log.info("Bot started")
    await idle()
    await bot.stop()
    await runner.cleanup()

if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(main())
