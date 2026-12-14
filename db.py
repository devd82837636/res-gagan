import base64
import hashlib

from cryptography.fernet import Fernet
from motor.motor_asyncio import AsyncIOMotorClient

from config import MONGO_DB, DB_NAME, MASTER_KEY

users = AsyncIOMotorClient(MONGO_DB)[DB_NAME]["users"]
_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(MASTER_KEY.encode()).digest()))

async def save_session(uid, session):
    token = _fernet.encrypt(session.encode()).decode()
    await users.update_one({"user_id": uid}, {"$set": {"session": token}}, upsert=True)

async def load_session(uid):
    doc = await users.find_one({"user_id": uid})
    if not doc or not doc.get("session"):
        return None
    return _fernet.decrypt(doc["session"].encode()).decode()

async def delete_session(uid):
    await users.update_one({"user_id": uid}, {"$unset": {"session": ""}})
