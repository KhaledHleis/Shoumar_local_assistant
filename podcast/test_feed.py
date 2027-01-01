"""Checks the feed server on a temporary folder: python3 test_feed.py"""
import http.client, json, os, pathlib, subprocess, tempfile, threading, xml.etree.ElementTree as ET
tmp = tempfile.mkdtemp()
os.environ.update(SHOUMAR_DATA=tmp + "/vault", PODCAST_MEDIA=tmp + "/media", PODCAST_HOST="example.test", PODCAST_PORT="0")
import feed, http.server

mp3 = pathlib.Path(tmp, "a.mp3")
subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=3", str(mp3)], check=True)
e = feed.add_episode("science", mp3, "Tom & Jerry's <test>", "See https://example.org/a?b=1&c=2.\n\nBye ]]> <b>")
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), feed.Handler)
srv.token = feed.token()
os.environ["PODCAST_HOST"] = "example.test"
threading.Thread(target=srv.serve_forever, daemon=True).start()


def get(path, method="GET", **headers):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
    c.request(method, path, headers={k.replace("_", "-"): v for k, v in headers.items()})
    r = c.getresponse()
    return r.status, r.read(), r.headers


t, data = "/" + srv.token, mp3.read_bytes()
ep = f"{t}/science/{e['file']}"
status, body, _ = get(t + "/science/feed.xml")
item = ET.fromstring(body).find("channel/item")
assert status == 200 and item.find("title").text == "Tom & Jerry's <test>"
assert 'href="https://example.org/a?b=1&amp;c=2"' in item.find("description").text
assert int(item.find("enclosure").get("length")) == len(data)
assert item.find("enclosure").get("url").endswith(e["file"])
assert get(ep)[:2] == (200, data)
s, b, h = get(ep, Range="bytes=100-199")
assert (s, b, h["Content-Range"]) == (206, data[100:200], f"bytes 100-199/{len(data)}")
assert get(ep, Range="bytes=-50")[:2] == (206, data[-50:])
assert get(ep, Range="bytes=100-")[:2] == (206, data[100:])
assert get(ep, Range=f"bytes={len(data)}-")[0] == 416
s, b, h = get(ep, "HEAD")
assert (s, b, h["Content-Length"]) == (200, b"", str(len(data)))
assert item.find("{https://podcastindex.org/namespace/1.0}transcript") is None
js = ep.removesuffix(".mp3") + ".json"
assert get(js)[0] == 404
feed.save_transcript("science", e["file"], [{"start": 0, "end": 1.5, "host": "Ann", "text": "Été & co"}])
tr = ET.fromstring(get(t + "/science/feed.xml")[1]).find("channel/item/{https://podcastindex.org/namespace/1.0}transcript")
assert tr.get("type") == "application/json" and tr.get("url").endswith(js)
s, b, h = get(js)
assert s == 200 and json.loads(b)["segments"] == [{"speaker": "Ann", "startTime": 0, "endTime": 1.5, "body": "Été & co"}]
for bad in ("/", "/science/feed.xml", "/wrong/science/feed.xml", t, t + "/", t + "/nope/feed.xml",
            t + "/science/episodes.json", t + "/science/..%2fsecret", t + "/../secret", t + "/..%2f/secret",
            t + "/science/cover.png", f"/{srv.token}x/science/feed.xml", "//science/feed.xml", "/%ff/science/feed.xml"):
    assert get(bad)[0] == 404, bad
assert (feed.MEDIA / "secret").stat().st_mode & 0o777 == 0o600
import datetime
later = datetime.datetime.now(feed.TZ) + datetime.timedelta(minutes=5)
n = feed.add_episode("science", mp3, e["title"], "corrected", now=later)
assert len(feed.episodes("science")) == 1 and n["id"] == e["id"] and n["published"] == e["published"]
assert n["file"] != e["file"] and not (feed.MEDIA / "science" / e["file"]).exists() and not (feed.MEDIA / "science" / js.split("/")[-1]).exists()

# Right after a boot Tailscale gives no name: no feed is better than one with broken addresses
del os.environ["PODCAST_HOST"]
import types
real, name = feed.subprocess.run, ""
def run(cmd, **kw):
    return types.SimpleNamespace(stdout=json.dumps({"Self": {"DNSName": name}})) if cmd[0] == "tailscale" else real(cmd, **kw)
feed.subprocess.run = run
assert get(t + "/science/feed.xml")[0] == 503
name = "laptop.net.ts.net."
assert b'"https://laptop.net.ts.net/' in get(t + "/science/feed.xml")[1]
name = ""
assert b'"https://laptop.net.ts.net/' in get(t + "/science/feed.xml")[1]  # the last known name
print("all feed checks passed")
