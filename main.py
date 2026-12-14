import asyncio

from aiohttp import web
from pyrogram import filters, idle
from pyrogram.types import BotCommand, BotCommandScopeChat

import login
import premium
import settings
from config import (ADMIN_CONTACT, FREE_BATCH_LIMIT, FREE_TAG, JOIN_LINK, OWNER_ID,
                    PORT, PREMIUM_BATCH_LIMIT, WELCOME_PHOTO)
from core import Button, Markup, bot, can_manage, joined, private, states, tasks
from db import get_user, is_premium
from links import parse_link
from saver import deliver, fetch

slots = asyncio.Semaphore(2)  # protects the 512 MB free instance

PAGES = [
    "Saving:\nPost ka link bhejo - single save\n/batch <link> <count> - kai posts\n"
    "/login - private channel ke liye\n/session - session string add karo\n/logout\n/cancel",
    "Customize:\n/settings - menu\n/setchat - file kahan bhejni hai\n/rename - file name tag\n"
    "/caption - custom caption\n/replace - words badlo\n/remove - words hatao\n"
    "/setthumb, /rmthumb - thumbnail\n/reset - sab settings hatao\n"
    "/setbot <token>, /rembot - apna bot (premium)",
    "Account:\n/status\n/plan\n/pay\n/transfer <user_id>\n/terms",
]
COMMANDS = [("start", "Start"), ("help", "Help"), ("batch", "Bulk save"),
            ("login", "Login"), ("logout", "Logout"), ("session", "Add session string"),
            ("settings", "Settings menu"), ("setchat", "Set destination chat"),
            ("rename", "File name tag"), ("caption", "Custom caption"),
            ("replace", "Replace words"), ("remove", "Remove words"),
            ("setthumb", "Set thumbnail"), ("rmthumb", "Remove thumbnail"),
            ("reset", "Reset settings"), ("setbot", "Add your bot (premium)"),
            ("rembot", "Remove your bot"), ("status", "My account"), ("plan", "Premium plans"),
            ("pay", "Buy premium"), ("transfer", "Transfer premium"), ("terms", "Terms"),
            ("cancel", "Cancel")]

def help_markup(page):
    nav = []
    if page:
        nav.append(Button("Back", callback_data=f"help:{page - 1}"))
    if page < len(PAGES) - 1:
        nav.append(Button("Next", callback_data=f"help:{page + 1}"))
    return Markup([nav])

async def run(m, link, count):
    uid = m.from_user.id
    chat, first, needs_login = link
    status = await m.reply_text("Queue me hai...")
    done = 0
    try:
        async with slots:
            paid_user = await is_premium(uid)
            prefs = await get_user(uid)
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
                    await m.reply_text(f"Aapka custom bot start nahi hua, main bot se bhej raha hoon: {e}")
            dest, topic = uid, None
            if prefs.get("chat_id"):
                target, _, thread = prefs["chat_id"].partition("/")
                if not await can_manage(sender, int(target), uid):
                    await status.edit_text("Set kiye chat ke aap admin nahi ho. /settings check karo.")
                    return
                dest, topic = int(target), int(thread) if thread else None

            for i in range(count):
                try:
                    msg, source = await fetch(sender, user, chat, first + i, needs_login)
                    if msg and await deliver(sender, source, msg, dest, status, prefs, topic):
                        done += 1
                    elif count == 1:
                        await m.reply_text("Message nahi mila." + ("" if user else " /login try karo."))
                except Exception as e:
                    hint = " (apne custom bot me /start bhejo)" if sender is not bot else ""
                    await m.reply_text(f"Message {first + i} fail: {e}{hint}")
                if i + 1 < count:
                    await asyncio.sleep(5)
        await status.edit_text(f"Done: {done}/{count}")
    except asyncio.CancelledError:
        await status.edit_text(f"Cancel ho gaya. Saved: {done}/{count}")
    except Exception as e:
        await status.edit_text(f"Error: {e}")

def launch(m, link, count):
    uid = m.from_user.id
    if uid in tasks:
        return False
    tasks[uid] = asyncio.create_task(run(m, link, count))
    tasks[uid].add_done_callback(lambda _: tasks.pop(uid, None))
    return True

async def reset_flow(uid):
    states.pop(uid, None)
    await login.abort(uid)

@bot.on_message(filters.command("start") & private)
async def start_cmd(_, m):
    await reset_flow(m.from_user.id)
    if not await joined(m):
        return
    rows = [[Button(t, url=u)] for t, u in (("Join Channel", JOIN_LINK), ("Contact Admin", ADMIN_CONTACT)) if u]
    rows.append([Button("Help", callback_data="help:0")])
    text = (f"Namaste {m.from_user.first_name}!\n\nMain restricted posts save kar sakta hoon. "
            "Public post ka link seedha bhejo; private ke liye /login karo.")
    if WELCOME_PHOTO:
        try:
            return await m.reply_photo(WELCOME_PHOTO, caption=text, reply_markup=Markup(rows))
        except Exception as e:
            print(f"Welcome photo failed: {e}")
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

ADMIN_PROMPTS = {"add": "Bhejo: <user_id> <days>", "rem": "Bhejo: <user_id>"}

async def admin_action(action, args):
    if action == "add":
        return await premium.admin_add(args)
    if action == "rem":
        return await premium.admin_rem(args)
    if action == "menu":
        await register_commands()
        return "Command menu refresh ho gaya."
    return "Use: /admin add <id> <days> | /admin rem <id> | /admin menu"

@bot.on_message(filters.command("admin") & private)
async def admin_cmd(_, m):
    uid = m.from_user.id
    if uid not in OWNER_ID:
        return
    await reset_flow(uid)
    args = m.command[1:]
    if args:
        return await m.reply_text(await admin_action(args[0].lower(), args[1:]))
    await m.reply_text("Admin panel:", reply_markup=Markup([
        [Button("Add Premium", callback_data="adm:add"), Button("Remove Premium", callback_data="adm:rem")],
        [Button("Refresh Menu", callback_data="adm:menu")]]))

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
    if not await is_premium(uid):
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

@bot.on_message(filters.command("cancel") & private)
async def cancel_cmd(_, m):
    uid = m.from_user.id
    await reset_flow(uid)
    if uid in tasks:
        tasks[uid].cancel()
    await m.reply_text("Cancelled.")

@bot.on_message(filters.command("batch") & private)
async def batch_cmd(_, m):
    uid, parts = m.from_user.id, m.command[1:]
    await reset_flow(uid)
    if not await joined(m):
        return
    limit = PREMIUM_BATCH_LIMIT if await is_premium(uid) else FREE_BATCH_LIMIT
    link = parse_link(parts[0]) if len(parts) == 2 else None
    if not link or not parts[1].isdigit() or int(parts[1]) < 1:
        await m.reply_text(f"Use: /batch <link> <count>\nAapki limit: {limit}")
    elif int(parts[1]) > limit:
        await m.reply_text(f"Aapki limit {limit} hai. Zyada ke liye /plan")
    elif not launch(m, link, int(parts[1])):
        await m.reply_text("Ek task chal raha hai. /cancel karo.")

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
        return await m.reply_text("Sahi post link bhejo. /help")
    if not await joined(m):
        return
    if not launch(m, link, 1):
        await m.reply_text("Ek task chal raha hai. /cancel karo.")

async def register_commands():
    commands = [BotCommand(c, d) for c, d in COMMANDS]
    await bot.set_bot_commands(commands)
    for owner in OWNER_ID:  # only owners see /admin in the menu
        try:
            await bot.set_bot_commands(commands + [BotCommand("admin", "Admin panel")],
                                       scope=BotCommandScopeChat(owner))
        except Exception as e:
            print(f"Admin menu failed for {owner}: {e}")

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
        print(f"Command menu failed: {e}")
    print("Bot started")
    await idle()
    await bot.stop()
    await runner.cleanup()

if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(main())
