from pyrogram import Client
from pyrogram.errors import PasswordHashInvalid, SessionPasswordNeeded

from config import API_ID, API_HASH
from db import save_secret, load_secret, unset_fields

pending = {}  # uid -> {"step", "client", "phone", "hash"}
clients = {}  # uid -> connected user client
bots = {}     # uid -> connected custom bot

def _client(name, **kw):
    return Client(name, api_id=API_ID, api_hash=API_HASH, in_memory=True, **kw)

async def get_client(uid):
    if uid in clients:
        return clients[uid]
    session = await load_secret(uid, "session")
    if not session:
        return None
    client = _client(f"user_{uid}", session_string=session, no_updates=True)
    await client.start()
    clients[uid] = client
    return client

async def get_custom_bot(uid):
    if uid in bots:
        return bots[uid]
    token = await load_secret(uid, "bot_token")
    if not token:
        return None
    client = _client(f"bot_{uid}", bot_token=token, no_updates=True)
    await client.start()
    bots[uid] = client
    return client

async def _stop(store, uid):
    client = store.pop(uid, None)
    if client:
        try:
            await client.stop()
        except Exception:
            pass

async def set_bot(uid, token):
    client = _client(f"bot_{uid}", bot_token=token, no_updates=True)
    await client.start()  # raises if the token is wrong
    await _stop(bots, uid)
    bots[uid] = client
    await save_secret(uid, "bot_token", token)
    return (await client.get_me()).username

async def remove_bot(uid):
    await _stop(bots, uid)
    await unset_fields(uid, "bot_token")

async def add_session(uid, session):
    client = _client(f"check_{uid}", session_string=session, no_updates=True)
    await client.start()
    try:
        if (await client.get_me()).is_bot:
            raise ValueError("Ye bot ka session hai, user ka chahiye")
    finally:
        await client.stop()
    await save_secret(uid, "session", session)
    await _stop(clients, uid)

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
            client = _client(f"login_{uid}")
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
        await save_secret(uid, "session", await client.export_session_string())
        await abort(uid)
        await _stop(clients, uid)
        return "Login ho gaya. Ab private link bhejo."
    except Exception as e:
        await abort(uid)
        return f"Login fail: {e}\n/login se dobara try karo."

async def logout(uid):
    await abort(uid)
    try:
        client = await get_client(uid)
        if client:
            clients.pop(uid, None)
            await client.log_out()
    finally:
        await unset_fields(uid, "session")
