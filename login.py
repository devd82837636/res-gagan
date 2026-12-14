from pyrogram import Client
from pyrogram.errors import PasswordHashInvalid, SessionPasswordNeeded

from config import API_ID, API_HASH
from db import save_session, load_session, delete_session

pending = {}  # uid -> {"step", "client", "phone", "hash"}
clients = {}  # uid -> connected user client

async def get_client(uid):
    if uid in clients:
        return clients[uid]
    session = await load_session(uid)
    if not session:
        return None
    client = Client(f"user_{uid}", api_id=API_ID, api_hash=API_HASH,
                    session_string=session, in_memory=True, no_updates=True)
    await client.start()
    clients[uid] = client
    return client

async def abort(uid):
    state = pending.pop(uid, None)
    if state and state.get("client"):
        try:
            await state["client"].disconnect()
        except Exception:
            pass

async def start(uid):
    await abort(uid)
    pending[uid] = {"step": "phone"}

async def handle(uid, text):
    """Advance the login flow and return the reply text."""
    state = pending[uid]
    try:
        if state["step"] == "phone":
            phone = text.replace(" ", "")
            if not phone.startswith("+"):
                return "Number country code ke saath bhejo, jaise +91..."
            client = Client(f"login_{uid}", api_id=API_ID, api_hash=API_HASH, in_memory=True)
            state["client"] = client
            await client.connect()
            sent = await client.send_code(phone)
            state.update(step="code", phone=phone, hash=sent.phone_code_hash)
            return "OTP space ke saath bhejo, jaise: 1 2 3 4 5"
        client = state["client"]
        if state["step"] == "code":
            try:
                await client.sign_in(state["phone"], state["hash"], text.replace(" ", ""))
            except SessionPasswordNeeded:
                state["step"] = "password"
                return "2-step password bhejo."
        else:
            try:
                await client.check_password(text)
            except PasswordHashInvalid:
                return "Galat password, dobara bhejo ya /cancel."
        await save_session(uid, await client.export_session_string())
        await abort(uid)
        await drop_client(uid)
        return "Login ho gaya. Ab private link bhejo."
    except Exception as e:
        await abort(uid)
        return f"Login fail: {e}\n/login se dobara try karo."

async def drop_client(uid):
    client = clients.pop(uid, None)
    if client:
        try:
            await client.stop()
        except Exception:
            pass

async def logout(uid):
    await abort(uid)
    try:
        client = await get_client(uid)
        if client:
            clients.pop(uid, None)
            await client.log_out()
    finally:
        await delete_session(uid)
