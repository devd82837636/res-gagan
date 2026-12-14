import asyncio
import os
import re
import tempfile
import time

from pyrogram.errors import FloodWait

MAX_SIZE = 2000 * 1024 * 1024  # bot upload limit
MEDIA = ("video", "document", "audio", "photo", "voice", "video_note", "animation", "sticker")

def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", os.path.basename(name or "")).strip(" .")
    stem, ext = os.path.splitext(name)
    return stem[:80] + ext[:10]

async def retry(func, *args, **kwargs):
    while True:
        try:
            return await func(*args, **kwargs)
        except FloodWait as e:
            await asyncio.sleep(e.value + 1)

async def _try_get(client, chat, msg_id):
    try:
        msg = await retry(client.get_messages, chat, msg_id)
    except Exception as e:
        print(f"get_messages failed: {type(e).__name__}: {e}")
        return None
    return None if not msg or msg.empty else msg

async def fetch(bot, user, chat, msg_id, private):
    """Return (message, client_that_can_download_it)."""
    if not private:
        msg = await _try_get(bot, chat, msg_id)
        if msg:
            return msg, bot
    if user:
        msg = await _try_get(user, chat, msg_id)
        if not msg and private:
            async for _ in user.get_dialogs():  # fill the peer cache
                pass
            msg = await _try_get(user, chat, msg_id)
        if msg:
            return msg, user
    return None, None

def progress_reporter(status, label):
    last = [0.0]
    async def report(done, total):
        if time.time() - last[0] < 5 or not total:
            return
        last[0] = time.time()
        try:
            await status.edit_text(f"{label}: {done * 100 / total:.0f}%")
        except Exception:
            pass
    return report

async def deliver(bot, source, msg, dest, status):
    """Send msg to dest. Returns True on success."""
    if msg.text:
        await retry(bot.send_message, dest, msg.text, entities=msg.entities)
        return True

    kind = next((k for k in MEDIA if getattr(msg, k, None)), None)
    if not kind:
        return False
    media = getattr(msg, kind)
    caption = {}
    if msg.caption and kind not in ("sticker", "video_note"):
        caption = {"caption": msg.caption, "caption_entities": msg.caption_entities}
    send = getattr(bot, f"send_{kind}")

    # Fast path: file_id is only valid for the client that fetched it.
    if source is bot:
        try:
            await retry(send, dest, media.file_id, **caption)
            return True
        except Exception as e:
            print(f"Direct send failed, downloading instead: {e}")

    if (getattr(media, "file_size", 0) or 0) > MAX_SIZE:
        raise ValueError("File 2 GB se badi hai")

    with tempfile.TemporaryDirectory() as tmp:
        default_ext = {"video": ".mp4", "animation": ".mp4", "video_note": ".mp4",
                       "photo": ".jpg", "audio": ".mp3", "voice": ".ogg",
                       "sticker": ".webp"}.get(kind, "")
        name = safe_name(getattr(media, "file_name", None)) or f"file_{msg.id}{default_ext}"
        path = await retry(source.download_media, msg, file_name=os.path.join(tmp, name),
                           progress=progress_reporter(status, "Downloading"))
        if not path:
            return False

        extra = dict(caption)
        for field in ("duration", "width", "height", "performer", "title"):
            if kind in ("video", "audio", "voice", "animation") and getattr(media, field, None):
                extra[field] = getattr(media, field)
        if kind == "video_note":
            extra = {"duration": media.duration or 0, "length": media.length or 1}
        if kind == "video":
            extra["supports_streaming"] = True
        thumbs = getattr(media, "thumbs", None)
        if thumbs and kind in ("video", "document", "audio", "animation"):
            try:
                extra["thumb"] = await source.download_media(
                    thumbs[-1].file_id, file_name=os.path.join(tmp, "thumb.jpg"))
            except Exception:
                pass
        if kind != "sticker":
            extra["progress"] = progress_reporter(status, "Uploading")
        await retry(send, dest, path, **extra)
    return True
