import base64
import hashlib
import time

from cryptography.fernet import Fernet
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from config import MONGO_DB, DB_NAME, MASTER_KEY, OWNER_ID

_db = AsyncIOMotorClient(MONGO_DB)[DB_NAME]
users = _db["users"]
payments = _db["payments"]
sponsors = _db["sponsors"]
join_requests = _db["join_requests"]
coupons = _db["coupons"]
schedules = _db["schedules"]
settings_col = _db["settings"]
batches = _db["batches"]
deletions = _db["deletions"]
BACKUP = {"users": users, "payments": payments, "sponsors": sponsors, "join_requests": join_requests,
          "coupons": coupons, "schedules": schedules, "settings": settings_col}
_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(MASTER_KEY.encode()).digest()))

DEFAULTS = {"name": "", "joined": 0, "target_chat": "", "caption_above": False, "replace": [],
            "delete_words": [], "footer": "", "premium_until": 0, "used_today": 0, "last_reset": ""}
RENAMED = {"chat_id": "target_chat", "remove": "delete_words", "caption": "footer"}

async def get_user(uid):
    doc = await users.find_one({"user_id": uid}) or {}
    old = [k for k in RENAMED if k in doc]
    if old:  # move settings saved by the previous version
        moved = {RENAMED[k]: doc.pop(k) for k in old}
        await set_fields(uid, **moved)
        await unset_fields(uid, *old)
        doc.update(moved)
    return {**DEFAULTS, **doc}

async def register(uid, name):
    await users.update_one({"user_id": uid}, {"$set": {"name": name}}, upsert=True)
    await users.update_one({"user_id": uid, "joined": {"$exists": False}},
                           {"$set": {"joined": time.time()}})

def today():
    return time.strftime("%Y-%m-%d", time.gmtime())  # UTC

async def used_today(uid):
    doc = await get_user(uid)
    return doc["used_today"] if doc["last_reset"] == today() else 0

async def take_quota(uid, limit):
    """Atomically reserve one post of today's free quota."""
    await users.update_one({"user_id": uid}, {"$set": {"user_id": uid}}, upsert=True)
    await users.update_one({"user_id": uid, "last_reset": {"$ne": today()}},
                           {"$set": {"last_reset": today(), "used_today": 0}})
    return bool(await users.find_one_and_update(
        {"user_id": uid, "used_today": {"$lt": limit}}, {"$inc": {"used_today": 1}}))

async def refund_quota(uid):
    await users.update_one({"user_id": uid, "used_today": {"$gt": 0}}, {"$inc": {"used_today": -1}})

async def reset_quota(uid):
    await set_fields(uid, used_today=0)

# ---- broadcast, settings, coupons ----
async def all_user_ids():
    return [d["user_id"] for d in await users.find({"banned": {"$ne": True}}).to_list(None)]

async def get_setting(key, default=""):
    doc = await settings_col.find_one({"_id": key})
    return doc["value"] if doc else default

async def set_setting(key, value):
    await settings_col.update_one({"_id": key}, {"$set": {"value": value}}, upsert=True)

async def new_coupon(code, days, uses):
    try:
        await coupons.insert_one({"_id": code, "days": days, "left": uses, "used_by": []})
        return True
    except DuplicateKeyError:
        return False

async def use_coupon(code, uid):
    """One use per user; returns the coupon or None."""
    return await coupons.find_one_and_update(
        {"_id": code, "left": {"$gt": 0}, "used_by": {"$ne": uid}},
        {"$inc": {"left": -1}, "$push": {"used_by": uid}})

# ---- running batches (so they can resume after a restart) ----
async def save_job(uid, job):
    await batches.replace_one({"_id": uid}, {"_id": uid, **job}, upsert=True)

async def save_progress(uid, pos, stats, failed, size):
    await batches.update_one({"_id": uid}, {"$set": {"pos": pos, "stats": stats, "failed": failed, "size": size}})

async def get_job(uid):
    return await batches.find_one({"_id": uid})

async def drop_job(uid):
    await batches.delete_many({"_id": uid})

async def all_jobs():
    return await batches.find({}).to_list(None)

# ---- history, offers, auto-delete ----
async def push_history(uid, entry):
    await users.update_one({"user_id": uid}, {"$push": {"history": {"$each": [entry], "$slice": -20}}}, upsert=True)

async def get_offer():
    """Current discount percent, 0 when there is no running offer."""
    offer = await get_setting("offer", None)
    return offer["percent"] if offer and offer["until"] > time.time() else 0

async def schedule_delete(chat, msg_id, at, sender):
    await deletions.replace_one({"_id": f"{chat}:{msg_id}"},
                                {"_id": f"{chat}:{msg_id}", "chat": chat, "msg": msg_id, "at": at, "sender": sender},
                                upsert=True)

async def top_referrers(limit=10):
    return await users.find({"referrals": {"$gt": 0}}).sort("referrals", -1).limit(limit).to_list(limit)

# ---- referrals ----
async def set_referrer(uid, referrer):
    """Only a brand new user can be referred, and never by themselves."""
    if uid == referrer or await users.find_one({"user_id": uid}):
        return
    if await users.find_one({"user_id": referrer}):
        await set_fields(uid, referred_by=referrer)

async def claim_referral(uid):
    """Return the referrer exactly once, when the new user gets in."""
    doc = await users.find_one_and_update(
        {"user_id": uid, "referred_by": {"$exists": True}, "ref_done": {"$exists": False}},
        {"$set": {"ref_done": True}})
    if not doc:
        return None, 0
    updated = await users.find_one_and_update(
        {"user_id": doc["referred_by"]}, {"$inc": {"referrals": 1}}, return_document=ReturnDocument.AFTER)
    return doc["referred_by"], (updated or {}).get("referrals", 1)

async def total_users():
    return await users.count_documents({})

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
