# Modified from devgaganin/Save-Restricted-Content-Bot-v3 (GPL-3.0)
import os
from dotenv import load_dotenv

load_dotenv()

def _need(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing env variable: {name}")
    return value

def _int(name, default):
    return int(os.getenv(name, "").strip() or default)

API_ID = int(_need("API_ID"))
API_HASH = _need("API_HASH")
BOT_TOKEN = _need("BOT_TOKEN")
MONGO_DB = os.getenv("MONGO_URI", "").strip() or _need("MONGO_DB")
MASTER_KEY = _need("MASTER_KEY")
OWNER_ID = [int(x) for x in _need("OWNER_ID").split()]
DB_NAME = os.getenv("DB_NAME", "saver_bot")
PORT = _int("PORT", 10000)

_force = os.getenv("FORCE_SUB", "").strip()
FORCE_SUB = int(_force) if _force.lstrip("-").isdigit() else _force
JOIN_LINK = os.getenv("JOIN_LINK", "").strip()
ADMIN_CONTACT = os.getenv("ADMIN_CONTACT", "").strip()
WELCOME_PHOTO = os.getenv("WELCOME_PHOTO", "").strip()

FREE_DAILY_LIMIT = _int("FREE_DAILY_LIMIT", 20)
FREE_BATCH_LIMIT = _int("FREE_BATCH_LIMIT", 10)
PREMIUM_BATCH_LIMIT = _int("PREMIUM_BATCH_LIMIT", 3000)
DELAY = _int("DELAY", 6)
MAX_CONCURRENT = max(_int("MAX_CONCURRENT", 2), 1)
LOG_CHANNEL = _int("LOG_CHANNEL", 0)
YOUTUBE_LINK = os.getenv("YOUTUBE_LINK", "").strip()
FREE_TAG = os.getenv("FREE_TAG", "").strip()  # forced rename tag for free users
UPI_ID = os.getenv("UPI_ID", "").strip()

# key: (label, days, stars, rupees)
PLANS = {
    "day": ("1 din", 1, _int("STARS_DAY", 10), _int("INR_DAY", 10)),
    "week": ("7 din", 7, _int("STARS_WEEK", 50), _int("INR_WEEK", 50)),
    "month": ("30 din", 30, _int("STARS_MONTH", 150), _int("INR_MONTH", 150)),
}
