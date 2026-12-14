# Modified from devgaganin/Save-Restricted-Content-Bot-v3 (GPL-3.0)
import os
from dotenv import load_dotenv

load_dotenv()

def _need(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing env variable: {name}")
    return value

API_ID = int(_need("API_ID"))
API_HASH = _need("API_HASH")
BOT_TOKEN = _need("BOT_TOKEN")
MONGO_DB = _need("MONGO_DB")
MASTER_KEY = _need("MASTER_KEY")
OWNER_ID = [int(x) for x in _need("OWNER_ID").split()]
ALLOW_PUBLIC = os.getenv("ALLOW_PUBLIC", "0") == "1"
BATCH_LIMIT = int(os.getenv("BATCH_LIMIT", "100"))
DB_NAME = os.getenv("DB_NAME", "saver_bot")
PORT = int(os.getenv("PORT", "10000"))
