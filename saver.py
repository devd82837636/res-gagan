import asyncio
import html
import inspect
import os
import re
import tempfile
import time

from pyrogram.enums import ParseMode
from pyrogram.errors import FloodWait

MAX_SIZE = 2000 * 1024 * 1024  # bot upload limit
MEDIA = ("video", "document", "audio", "photo", "voice", "video_note", "animation", "sticker")
EXT = {"video": ".mp4", "animation": ".mp4", "video_note": ".mp4", "photo": ".jpg",
       "audio": ".mp3", "voice": ".ogg", "sticker": ".webp"}

def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", os.path.basename(name or "")).strip(" .")
    stem, ext = os.path.splitext(name)
    return stem[:80] + ext[:10]

def apply_rules(text, prefs):
    """Delete words first, then replace, then clean trailing spaces."""
    for word in prefs.get("delete_words", []):
        text = text.replace(word, "")
    for old, new in prefs.get("replace", []):
        text = text.replace(old, new)
    return re.sub(r"[ \t]+(?=\n|$)", "", text).strip()

def apply_rules_html(text, prefs):
    """Run the rules on visible text only, so HTML tags stay intact."""
    parts = re.split(r"(<[^<>]+>)", text)
    for i in range(0, len(parts), 2):
        plain = html.unescape(parts[i])
        for word in prefs.get("delete_words", []):
            plain = plain.replace(word, "")
        for old, new in prefs.get("replace", []):
            plain = plain.replace(old, new)
        parts[i] = html.escape(plain, quote=False)
    return re.sub(r"[ \t]+(?=\n|$)", "", "".join(parts)).strip()

def cut_html(text, limit=1024):
    """Trim to `limit` visible UTF-16 units and close any open tags."""
    out, opened, used = [], [], 0
    for token in re.findall(r"<[^<>]+>|&#?\w+;|.", text, re.S):
        if len(token) > 1 and token.startswith("<"):
            tag = re.match(r"</?([\w-]+)", token)
            if tag and token.startswith("</"):
                if opened and opened[-1] == tag[1]:
                    opened.pop()
            elif tag:
                opened.append(tag[1])
        else:
            used += len(html.unescape(token).encode("utf-16-le")) // 2
            if used > limit:
                break
        out.append(token)
    return "".join(out) + "".join(f"</{t}>" for t in reversed(opened))

def new_name(name, prefs):
    stem, ext = os.path.splitext(name)
    stem = apply_rules(stem, prefs)
    if prefs.get("rename"):
        stem = f"{stem} {prefs['rename']}"
    return safe_name(stem + ext) or name

def build_caption(msg, prefs):
    original = str(getattr(msg.caption, "html", msg.caption) or "")
    text = apply_rules_html(original, prefs) if original else ""
    text = "\n\n".join(t for t in (text, prefs.get("footer", "")) if t)
    return {"caption": cut_html(text), "parse_mode": ParseMode.HTML} if text else {}

def above_kwarg(send):
    """The parameter name differs between pyrogram forks and versions."""
    params = inspect.signature(send).parameters
    for name in ("show_caption_above_media", "invert_media"):
        if name in params:
            return {name: True}
    return {}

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
        if not msg and private and not getattr(user, "_scanned", False):
            user._scanned = True
            async for _ in user.get_dialogs():  # fill the peer cache
                pass
            msg = await _try_get(user, chat, msg_id)
        if msg:
            return msg, user
    return None, None

def media_size(msg):
    for kind in MEDIA:
        media = getattr(msg, kind, None)
        if media:
            return getattr(media, "file_size", 0) or 0
    return 0

def progress_reporter(status, label):
    start, last = time.time(), [0.0]
    async def report(done, total):
        now = time.time()
        if not total or (now - last[0] < 5 and done < total):
            return
        last[0] = now
        speed = done / max(now - start, 1)
        eta = int((total - done) / speed) if speed else 0
        filled = int(done * 10 / total)
        try:
            await status.edit_text(
                f"{label}\n[{'■' * filled}{'□' * (10 - filled)}] {done * 100 / total:.0f}%\n"
                f"{done / 1048576:.1f} / {total / 1048576:.1f} MB\n"
                f"Speed: {speed / 1048576:.2f} MB/s | ETA: {eta // 60}m {eta % 60}s")
        except Exception:
            pass
    return report

async def ffmpeg_jpg(source, out, seek=0):
    """Make a <=320px JPEG (Telegram thumbnail limit). Returns path or None."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", "-ss", str(seek), "-i", source, "-frames:v", "1",
            "-vf", "scale=320:320:force_original_aspect_ratio=decrease", out,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        await asyncio.wait_for(proc.wait(), 60)
    except Exception as e:
        print(f"ffmpeg failed: {e}")
        return None
    return out if os.path.exists(out) else None

async def deliver(sender, source, msg, dest, status, prefs, reply_to=None):
    """Send msg to dest through `sender`. Returns the sent message, or None."""
    where = {"reply_to_message_id": reply_to} if reply_to else {}
    if msg.text:
        text = str(getattr(msg.text, "markdown", msg.text))
        changed = apply_rules(text, prefs)
        if changed == text.strip():
            return await retry(sender.send_message, dest, msg.text, entities=msg.entities, **where)
        return await retry(sender.send_message, dest, changed or ".", **where)

    kind = next((k for k in MEDIA if getattr(msg, k, None)), None)
    if not kind:
        return None
    media = getattr(msg, kind)
    caption = {} if kind in ("sticker", "video_note") else build_caption(msg, prefs)
    send = getattr(sender, f"send_{kind}")
    if caption and prefs.get("caption_above") and kind in ("photo", "video", "animation"):
        caption.update(above_kwarg(send))

    original = safe_name(getattr(media, "file_name", None))
    name = original or f"file_{msg.id}{EXT.get(kind, '')}"
    renameable = kind in ("video", "document", "audio", "animation")
    final = new_name(name, prefs) if renameable else name
    custom_thumb = prefs.get("thumb") if renameable else None

    # Fast path: file_id only works for the client that fetched it,
    # and it cannot change the file name or thumbnail.
    if source is sender and final == name and not custom_thumb:
        try:
            return await retry(send, dest, media.file_id, **caption, **where)
        except Exception as e:
            print(f"Direct send failed, downloading instead: {e}")

    if (getattr(media, "file_size", 0) or 0) > MAX_SIZE:
        raise ValueError("File 2 GB se badi hai")

    with tempfile.TemporaryDirectory() as tmp:
        path = await retry(source.download_media, msg, file_name=os.path.join(tmp, final),
                           progress=progress_reporter(status, "Downloading"))
        if not path:
            return None

        extra = {**caption, **where}
        for field in ("duration", "width", "height", "performer", "title"):
            if kind in ("video", "audio", "voice", "animation") and getattr(media, field, None):
                extra[field] = getattr(media, field)
        if kind == "video_note":
            extra.update(duration=media.duration or 0, length=media.length or 1)
        if kind == "video":
            extra["supports_streaming"] = True
        if renameable:
            thumb_path = os.path.join(tmp, "thumb.jpg")
            thumb = None
            if custom_thumb:
                with open(thumb_path, "wb") as f:
                    f.write(custom_thumb)
                thumb = thumb_path
            elif kind == "video":
                thumb = await ffmpeg_jpg(path, thumb_path, (getattr(media, "duration", 0) or 0) // 2)
            if not thumb and getattr(media, "thumbs", None):
                try:
                    thumb = await source.download_media(media.thumbs[-1].file_id, file_name=thumb_path)
                except Exception:
                    pass
            if thumb:
                extra["thumb"] = thumb
        if kind != "sticker":
            extra["progress"] = progress_reporter(status, "Uploading")
        return await retry(send, dest, path, **extra)
