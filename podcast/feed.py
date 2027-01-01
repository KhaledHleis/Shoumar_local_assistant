"""Podcast shows, episodes and the private feed server. See podcast/README.md.

python3 feed.py serve                                   run the feed server (systemd does this)
python3 feed.py add <show> <mp3> <title> <notes file> [segments.json]   publish an episode
python3 feed.py links                                   print the feed addresses
"""
import datetime, email.utils, hashlib, hmac, html, http.server, json, os, pathlib, re, secrets
import shutil, subprocess, sys, tempfile, urllib.parse
from xml.sax.saxutils import escape, quoteattr
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
VAULT = pathlib.Path(os.path.expanduser(os.environ.get("SHOUMAR_DATA", ROOT / "vault"))) / "podcast"
MEDIA = pathlib.Path(os.path.expanduser(os.environ.get("PODCAST_MEDIA", ROOT / "podcast_media")))
PORT = int(os.environ.get("PODCAST_PORT", "8088"))
TZ = ZoneInfo("Europe/Paris")

# Copied to vault/podcast/shows.json on first use; that copy is the one in force.
DEFAULT_SHOWS = {
    "science": {"title": "Signal & Noise", "language": "en",
        "description": "Technical news in AI, audio and speech, embedded systems and signal processing.",
        "topics": ["technical AI news", "audio processing", "speech processing",
                   "embedded systems", "interesting signal processing concepts"],
        "hosts": ["arthur", "savannah"], "minutes": 12},
    "french": {"title": "Le français, doucement", "language": "fr",
        "description": "Apprendre le français, à un rythme lent, pour un niveau intermédiaire.",
        "topics": ["everyday life in France", "French culture and habits", "useful expressions"],
        "hosts": ["paul", "claire"], "minutes": 8},
    "deep-dive-en": {"title": "Deep Dive", "language": "en",
        "description": "One paper or concept, explained slowly and in depth.",
        "topics": [], "hosts": ["arthur", "savannah"], "minutes": 22},
    "deep-dive-fr": {"title": "Plongée", "language": "fr",
        "description": "Un article ou un concept, expliqué lentement et en détail.",
        "topics": [], "hosts": ["hugo", "claire"], "minutes": 22},
}


def write_atomic(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def shows():
    path = VAULT / "shows.json"
    if not path.exists():
        write_atomic(path, json.dumps(DEFAULT_SHOWS, indent=2, ensure_ascii=False).encode())
    return json.loads(path.read_text(encoding="utf-8"))


def token():
    """The secret part of every address. Delete the file and restart the server to change it."""
    path = MEDIA / "secret"
    if not path.exists():
        write_atomic(path, secrets.token_urlsafe(32).encode(), 0o600)
    return path.read_text().strip()


def public_host():
    """This machine's Tailscale name, which is also its Funnel address. Right after a boot Tailscale
    has no name yet, so the last known one is kept in a file. Raises LookupError rather than return
    nothing: a feed without a host would send the podcast app to addresses that don't exist."""
    if os.environ.get("PODCAST_HOST"):
        return os.environ["PODCAST_HOST"]
    saved = MEDIA / "host"
    last = saved.read_text().strip() if saved.exists() else ""
    try:
        out = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=10).stdout
        name = (json.loads(out)["Self"]["DNSName"] or "").rstrip(".")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        name = ""
    if "." in name and name != last:
        write_atomic(saved, name.encode())
    name = name if "." in name else last
    if not name:
        raise LookupError("Tailscale has no name for this machine yet")
    return name


def episodes(show):
    path = MEDIA / show / "episodes.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save_transcript(show, name, segments):
    """segments: [{"start", "end", "host", "text"}], as voice.render returns them."""
    data = {"version": "1.0.0", "segments": [{"speaker": s["host"], "startTime": s["start"], "endTime": s["end"],
                                              "body": s["text"]} for s in segments if s["text"].strip()]}
    write_atomic(MEDIA / show / (name.removesuffix(".mp3") + ".json"), json.dumps(data, ensure_ascii=False).encode())


def add_episode(show, mp3, title, notes, segments=None, now=None):
    """Copy an mp3 into a show and list it. Returns the episode's entry. An episode of the same show and
    title is replaced: it keeps its id and date, so the app sees a correction and not a second episode."""
    if show not in shows():
        raise ValueError(f"no show called {show}")
    now = now or datetime.datetime.now(TZ)
    seconds = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                    "csv=p=0", str(mp3)], capture_output=True, text=True, check=True).stdout)
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50] or "episode"
    name = f"{now:%Y%m%d-%H%M%S}-{slug}.mp3"
    (MEDIA / show).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(mp3, MEDIA / show / (name + ".part"))
    os.replace(MEDIA / show / (name + ".part"), MEDIA / show / name)
    entry = {"id": hashlib.sha256(f"{show}/{name}".encode()).hexdigest()[:20], "file": name, "title": title,
             "notes": notes, "published": now.isoformat(), "seconds": round(seconds),
             "bytes": (MEDIA / show / name).stat().st_size}
    if segments:
        save_transcript(show, name, segments)
    before = episodes(show)
    old = next((e for e in before if e["title"] == title), None)
    if old:
        entry.update(id=old["id"], published=old["published"], replaced=True)
    after = [entry if e is old else e for e in before] if old else [entry] + before
    write_atomic(MEDIA / show / "episodes.json", json.dumps(after, indent=2, ensure_ascii=False).encode())
    if old and old["file"] != name:
        for stale in (old["file"], old["file"].removesuffix(".mp3") + ".json"):
            (MEDIA / show / stale).unlink(missing_ok=True)
    return entry


def notes_html(text):
    """Plain text to HTML: blank lines split paragraphs, web addresses become links."""
    parts = []
    for p in re.split(r"\n\s*\n", text.strip()):
        p = re.sub(r"https?://[^\s<>\"']*[^\s<>\"'.,;:)]",
                   lambda m: f'<a href="{m[0]}">{m[0]}</a>', html.escape(p, quote=False))
        parts.append("<p>" + p.replace("\n", "<br/>") + "</p>")
    return "".join(parts)


def feed_xml(show, base):
    s = shows()[show]
    items = []
    for e in episodes(show):
        date = email.utils.format_datetime(datetime.datetime.fromisoformat(e["published"]))
        notes = notes_html(e["notes"]).replace("]]>", "]]&gt;")
        link = f"{base}/{show}/{urllib.parse.quote(e['file'])}"
        transcript = ""
        if (MEDIA / show / e["file"]).with_suffix(".json").exists():
            transcript = (f'<podcast:transcript url={quoteattr(link.removesuffix(".mp3") + ".json")} '
                          f'type="application/json" language="{s["language"]}"/>')
        items.append(f"""<item><title>{escape(e["title"])}</title><guid isPermaLink="false">{e["id"]}</guid>
<pubDate>{date}</pubDate><description><![CDATA[{notes}]]></description>
<itunes:duration>{e["seconds"]}</itunes:duration>
{transcript}<enclosure url={quoteattr(link)} length="{e["bytes"]}" type="audio/mpeg"/></item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
 xmlns:podcast="https://podcastindex.org/namespace/1.0"><channel>
<title>{escape(s["title"])}</title><link>{escape(base)}/{show}/feed.xml</link>
<description>{escape(s["description"])}</description><language>{s["language"]}</language>
<itunes:author>Shoumar</itunes:author><itunes:block>Yes</itunes:block><itunes:explicit>false</itunes:explicit>
<itunes:image href={quoteattr(f"{base}/{show}/cover.png")}/>
<image><url>{escape(base)}/{show}/cover.png</url><title>{escape(s["title"])}</title><link>{escape(base)}/{show}/feed.xml</link></image>
{"".join(items)}
</channel></rss>""".encode()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version, timeout = "feed", "", 60

    def log_message(self, fmt, *args):  # the secret must not reach the logs
        print((fmt % args).replace(self.server.token, "<secret>"), flush=True)

    def answer(self, status, body=b"", kind="text/plain", headers=()):
        self.send_response(status)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))),
                     ("X-Robots-Tag", "noindex"), ("X-Content-Type-Options", "nosniff"), *headers):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        parts = urllib.parse.unquote(self.path.split("?")[0]).split("/")
        if len(parts) != 4 or not hmac.compare_digest(parts[1].encode(), self.server.token.encode()):
            return self.answer(404)
        show, name = parts[2], parts[3]
        if show not in shows():
            return self.answer(404)
        if name == "feed.xml":
            try:
                base = f"https://{public_host()}/{self.server.token}"
            except LookupError:
                return self.answer(503, b"not ready yet", "text/plain")
            return self.answer(200, feed_xml(show, base), "application/rss+xml; charset=utf-8")
        # only files that are listed, so no path from the request ever reaches the disk unchecked
        if name == "cover.png":
            return self.send_file(MEDIA / show / name, "image/png")
        if name in {e["file"] for e in episodes(show)}:
            return self.send_file(MEDIA / show / name, "audio/mpeg")
        if name.endswith(".json") and name.removesuffix(".json") + ".mp3" in {e["file"] for e in episodes(show)}:
            return self.send_file(MEDIA / show / name, "application/json")
        self.answer(404)

    do_HEAD = do_GET

    def send_file(self, path, kind):
        try:
            f = open(path, "rb")
        except FileNotFoundError:
            return self.answer(404)
        with f:
            size = os.fstat(f.fileno()).st_size
            first, last, status = 0, size - 1, 200
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
            if m and (m[1] or m[2]):
                if m[1]:
                    first, last = int(m[1]), min(int(m[2] or last), last)
                else:
                    first = max(0, size - int(m[2]))
                if first > last:
                    return self.answer(416, headers=[("Content-Range", f"bytes */{size}")])
                status = 206
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(last - first + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("X-Robots-Tag", "noindex")
            if status == 206:
                self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            f.seek(first)
            left = last - first + 1
            try:
                while left:
                    chunk = f.read(min(left, 256 * 1024))
                    if not chunk:
                        self.close_connection = True
                        return
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):  # the player skipped or stopped
                self.close_connection = True


def serve():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    server.token = token()
    print(f"feed server on 127.0.0.1:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "serve":
        serve()
    elif cmd == "links":
        for s, info in shows().items():
            print(f"{info['title']}: https://{public_host()}/{token()}/{s}/feed.xml")
    elif cmd == "add" and len(sys.argv) in (6, 7):
        parts = json.loads(pathlib.Path(sys.argv[6]).read_text("utf-8")) if len(sys.argv) == 7 else None
        print(add_episode(*sys.argv[2:5], pathlib.Path(sys.argv[5]).read_text("utf-8"), parts))
    else:
        sys.exit(__doc__)
