import re

LINK = re.compile(
    r"^(?:https?://)?(?:t\.me|telegram\.me)/"
    r"(?:c/(?P<cid>\d+)/(?:\d+/)?|b/(?P<bot>[A-Za-z]\w{3,31})/"
    r"|(?P<name>[A-Za-z]\w{3,31})/(?:\d+/)?)"
    r"(?P<msg>\d+)/?(?:\?\S*)?$"
)

def parse_link(text):
    """Return (chat, message_id, needs_login) or None."""
    m = LINK.match((text or "").strip())
    if not m:
        return None
    if m["cid"]:
        return int("-100" + m["cid"]), int(m["msg"]), True
    if m["bot"]:
        return m["bot"], int(m["msg"]), True
    return m["name"], int(m["msg"]), False
