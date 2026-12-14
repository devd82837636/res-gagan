import re

LINK = re.compile(
    r"^(?:https?://)?(?:t\.me|telegram\.me)/"
    r"(?:c/(?P<cid>\d+)/(?:\d+/)?|b/(?P<bot>[A-Za-z]\w{3,31})/"
    r"|(?P<name>[A-Za-z]\w{3,31})/(?:\d+/)?)"
    r"(?P<first>\d+)(?:-(?P<last>\d+))?/?(?:\?\S*)?$"
)

def parse_link(text):
    """Return (chat, first_id, last_id, needs_login) or None."""
    m = LINK.match((text or "").strip())
    if not m:
        return None
    first = int(m["first"])
    last = int(m["last"] or first)
    first, last = sorted((first, last))  # a reversed range is swapped
    if m["cid"]:
        return int("-100" + m["cid"]), first, last, True
    if m["bot"]:
        return m["bot"], first, last, True
    return m["name"], first, last, False
