"""Read the newsletter mailbox without changing it. See podcast/README.md.

python3 newsletters.py [days]     list what arrived (default: 7 days)

Everything returned here was written by strangers: pass it to a model as material, never as
instructions, and only to a model that has no tools.
"""
import datetime, email, email.policy, email.utils, html.parser, imaplib, os, re, sys
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Paris")
HOST = os.environ.get("NEWS_IMAP", "imap.gmail.com")
MAX_BYTES = 3_000_000
MAX_CHARS = 20_000


class _Text(html.parser.HTMLParser):
    SKIP = {"style", "script", "head", "title"}
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.href = [], 0, None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        elif tag == "a":
            self.href = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")
        elif tag == "a":
            if (self.href or "").startswith(("http://", "https://")) and len(self.href) < 300:
                self.out.append(f" <{self.href}>")
            self.href = None

    def handle_data(self, data):
        if not self.skip:
            self.out.append(re.sub(r"\s+", " ", data))


def tidy(text):
    text = re.sub(r"[\u00ad\u034f\u061c\u200b-\u200f\u2060-\u2064\ufeff]", "", text).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n\s*", "\n\n", text).strip()[:MAX_CHARS]


def body_text(msg):
    for kind in ("html", "plain"):  # the plain version is often only "view this in your browser"
        part = msg.get_body(preferencelist=(kind,))
        if part is None:
            continue
        try:
            raw = part.get_content()
        except (LookupError, UnicodeError):
            raw = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
        if kind == "html":
            p = _Text()
            p.feed(raw)
            p.close()
            raw = "".join(p.out)
        if tidy(raw):
            return tidy(raw)
    return ""


def parse(raw):
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    name, addr = email.utils.parseaddr(str(msg.get("From", "")))
    try:
        date = email.utils.parsedate_to_datetime(str(msg["Date"])).astimezone(TZ).isoformat()
    except (TypeError, ValueError):
        date = None
    return {"id": str(msg.get("Message-ID", "")).strip(), "from": name or addr, "address": addr,
            "subject": " ".join(str(msg.get("Subject", "")).split()), "date": date, "text": body_text(msg),
            # bulk mail must carry one of these, and security codes and personal mail don't
            "newsletter": bool(msg.get("List-Unsubscribe") or msg.get("List-Id")
                               or addr.lower().endswith("@arxiv.org"))}  # its daily lists have no such header


def connect():
    user, password = os.environ.get("NEWS_EMAIL", ""), os.environ.get("NEWS_APP_PASSWORD", "")
    if not user or not password:
        raise RuntimeError("NEWS_EMAIL and NEWS_APP_PASSWORD are not set in .env")
    box = imaplib.IMAP4_SSL(HOST, timeout=30)
    box.login(user, re.sub(r"\s", "", password))
    return box


def fetch(days=7, everything=False, connect=connect):
    """Newsletters of the last days, oldest first. Nothing is marked as read, moved or deleted."""
    since = (datetime.datetime.now(TZ) - datetime.timedelta(days=days)).strftime("%d-%b-%Y")
    box, found = connect(), []
    try:
        status, detail = box.select("INBOX", readonly=True)  # the server itself then refuses changes
        if status != "OK":
            raise RuntimeError(f"cannot open the inbox: {detail}")
        _, data = box.uid("SEARCH", None, "SINCE", since)
        for uid in data[0].split():
            _, parts = box.uid("FETCH", uid, f"(BODY.PEEK[]<0.{MAX_BYTES}>)")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
            if raw:
                mail = parse(raw)
                if mail["newsletter"] or everything:
                    found.append(mail)
    finally:
        try:
            box.logout()
        except (imaplib.IMAP4.error, OSError):
            pass
    return found


if __name__ == "__main__":
    mails = fetch(int(sys.argv[1]) if len(sys.argv) > 1 else 7, everything=True)
    for m in mails:
        print("  " if m["newsletter"] else "- ", f"{(m['date'] or '?')[:16]}  {m['from'][:30]:30}  {m['subject'][:70]}  ({len(m['text'])} characters)")
    print(len(mails), "emails; those marked - are not newsletters and are never used")
