import asyncio

from aiohttp import web
from pyrogram import Client, filters, idle

import login
from config import API_ID, API_HASH, BOT_TOKEN, OWNER_ID, ALLOW_PUBLIC, BATCH_LIMIT, PORT
from links import parse_link
from saver import deliver, fetch

bot = Client("saver_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN, in_memory=True)
tasks = {}  # uid -> running asyncio.Task
slots = asyncio.Semaphore(2)  # protects the 512 MB free instance

HELP = ("Post ka link bhejo (single save).\n"
        "/batch <link> <count> - ek saath kai posts\n"
        "/login - private channels ke liye\n"
        "/logout, /cancel")

def allowed(_, __, m):
    return bool(m.from_user) and (ALLOW_PUBLIC or m.from_user.id in OWNER_ID)

access = filters.private & filters.create(allowed)

async def run(m, link, count):
    uid = m.from_user.id
    chat, first, private = link
    status = await m.reply_text("Queue me hai...")
    done = 0
    try:
        async with slots:
            user = await login.get_client(uid)
            if private and not user:
                await status.edit_text("Private link ke liye pehle /login karo.")
                return
            for i in range(count):
                try:
                    msg, source = await fetch(bot, user, chat, first + i, private)
                    if msg and await deliver(bot, source, msg, m.chat.id, status):
                        done += 1
                    elif count == 1:
                        await m.reply_text("Message nahi mila." + ("" if user else " /login try karo."))
                except Exception as e:
                    await m.reply_text(f"Message {first + i} fail: {e}")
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

@bot.on_message(filters.command(["start", "help"]) & access)
async def help_cmd(_, m):
    await m.reply_text(HELP)

@bot.on_message(filters.command("login") & access)
async def login_cmd(_, m):
    await login.start(m.from_user.id)
    await m.reply_text("Phone number bhejo (+91...). /cancel se rok sakte ho.")

@bot.on_message(filters.command("logout") & access)
async def logout_cmd(_, m):
    uid = m.from_user.id
    if uid in tasks:
        tasks[uid].cancel()
    try:
        await login.logout(uid)
        await m.reply_text("Logout ho gaya.")
    except Exception as e:
        await m.reply_text(f"Session DB se hata diya, par Telegram error: {e}")

@bot.on_message(filters.command("cancel") & access)
async def cancel_cmd(_, m):
    uid = m.from_user.id
    await login.abort(uid)
    if uid in tasks:
        tasks[uid].cancel()
    await m.reply_text("Cancelled.")

@bot.on_message(filters.command("batch") & access)
async def batch_cmd(_, m):
    parts = m.command[1:]
    link = parse_link(parts[0]) if len(parts) == 2 else None
    if not link or not parts[1].isdigit() or not 1 <= int(parts[1]) <= BATCH_LIMIT:
        await m.reply_text(f"Use: /batch <link> <count 1-{BATCH_LIMIT}>")
    elif not launch(m, link, int(parts[1])):
        await m.reply_text("Ek task chal raha hai. /cancel karo.")

@bot.on_message(filters.text & access & ~filters.command(
    ["start", "help", "login", "logout", "cancel", "batch"]))
async def text_msg(_, m):
    uid = m.from_user.id
    if uid in login.pending:
        text = m.text.strip()
        try:
            await m.delete()  # keep OTP/password out of chat history
        except Exception:
            pass
        await m.reply_text(await login.handle(uid, text))
        return
    link = parse_link(m.text)
    if not link:
        await m.reply_text("Sahi post link bhejo. /help")
    elif not launch(m, link, 1):
        await m.reply_text("Ek task chal raha hai. /cancel karo.")

async def health(_):
    return web.Response(text="OK")

async def main():
    server = web.Application()
    server.router.add_get("/", health)
    runner = web.AppRunner(server)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    await bot.start()
    print("Bot started")
    await idle()
    await bot.stop()
    await runner.cleanup()

if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(main())
