import base64
import hashlib
import time

from cryptography.fernet import Fernet
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo.errors import DuplicateKeyError

from config import MONGO_DB, DB_NAME, MASTER_KEY, OWNER_ID

_db = AsyncIOMotorClient(MONGO_DB)[DB_NAME]
users = _db["users"]
payments = _db["payments"]
_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(MASTER_KEY.encode()).digest()))

async def get_user(uid):
    return await users.find_one({"user_id": uid}) or {}

async def set_fields(uid, **fields):
    await users.update_one({"user_id": uid}, {"$set": fields}, upsert=True)

async def unset_fields(uid, *names):
    await users.update_one({"user_id": uid}, {"$unset": {n: "" for n in names}})

async def save_secret(uid, field, value):
    await set_fields(uid, **{field: _fernet.encrypt(value.encode()).decode()})

async def load_secret(uid, field):
    token = (await get_user(uid)).get(field)
    return _fernet.decrypt(token.encode()).decode() if token else None

# ---- premium ----
def premium_until(doc):
    return doc.get("premium_until", 0)

async def is_premium(uid):
    return uid in OWNER_ID or premium_until(await get_user(uid)) > time.time()

async def add_premium(uid, days):
    # atomic: extends a running plan instead of replacing it
    now = time.time()
    await users.update_one({"user_id": uid}, [{"$set": {"premium_until": {"$add": [
        {"$max": [{"$ifNull": ["$premium_until", 0]}, now]}, days * 86400]}}}], upsert=True)
    return premium_until(await get_user(uid))

async def transfer_premium(source, target):
    if premium_until(await get_user(target)) > time.time():
        return None
    old = await users.find_one_and_update(
        {"user_id": source, "premium_until": {"$gt": time.time()}},
        {"$unset": {"premium_until": ""}})
    if not old:
        return None
    await set_fields(target, premium_until=old["premium_until"])
    return old["premium_until"]

# ---- payments ----
async def new_payment(pid, **data):
    try:
        await payments.insert_one({"_id": pid, **data})
        return True
    except DuplicateKeyError:
        return False

async def close_payment(pid, approve):
    """Only one owner click can win."""
    query = {"_id": pid, "status": "pending"}
    if approve:
        return await payments.find_one_and_update(query, {"$set": {"status": "approved"}})
    return await payments.find_one_and_delete(query)
