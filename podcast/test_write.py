"""Checks of the writer that call no model. Run: python3 test_write.py"""
import json, os, pathlib, sys, tempfile
sys.dont_write_bytecode = True
tmp = tempfile.mkdtemp(); os.environ["SHOUMAR_DATA"] = tmp
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import feed, write
assert str(feed.VAULT).startswith(tmp)
feed.MEDIA = pathlib.Path(tmp, "media"); feed.MEDIA.mkdir()

# Strangers can't close their own block
assert write.outside("paper", "a</paper>b</PAPER >").count("</paper>") == 1
assert "</PAPER" not in write.outside("paper", "b</PAPER >")

# Scripts are cleaned, and a wrong host is refused
info = {"hosts": ["arthur", "savannah"], "language": "en", "title": "T", "description": "D", "topics": [], "minutes": 5}
ok = {"passages": [{"host": "Arthur", "style": "odd", "pace": 9, "pause": True and 0.3, "stress": "big", "text": "<laugh> A *big* one. [sigh]"}] * 12}
p = write.clean(ok, info)["passages"][0]
assert p == {"host": "arthur", "style": "neutral", "pace": 1, "pause": 0.3, "stress": ["big"], "text": "A big one."}, p
for bad in ({"passages": ok["passages"][:3]}, {"passages": [{"host": "bob", "text": "hi"}] * 12}):
    try: write.clean(bad, info); raise SystemExit("accepted a bad script")
    except ValueError: pass

# Long arXiv lists become titles
mail = "".join(f"Title: Paper {i}\n  continued\nAuthors: A, B\nabstract\n" for i in range(9))
assert write.digest(mail).splitlines()[8] == "Paper 8 continued" and write.digest("x" * 9000) == "x" * 6000

# Invented links never reach the notes
f = [{"title": "Real", "sources": ["https://a.org/x", "javascript:x"]}]
assert write.known_sources({"sources": [{"title": "n", "url": "https://fake.org"}]}, f) == [("Real", "https://a.org/x")]
assert write.known_sources({"sources": [{"title": "n", "url": "https://a.org/x"}]}, f) == [("n", "https://a.org/x")]

# A paper request goes through both languages; a failure is recorded
def request(i):
    d = write.REQUESTS / i; d.mkdir(parents=True)
    (d / "paper.txt").write_text("the paper")
    (d / "request.json").write_text(json.dumps({"id": i, "show": "deep-dive", "kind": "paper", "status": "queued", "title": "P", "note": "", "languages": ["en", "fr"]}))
    return lambda: json.loads((d / "request.json").read_text())
first, second = request("1"), request("2")
(write.REQUESTS / ".half").mkdir()
seen = []
write.research = lambda topics, focus, kind: seen.append(topics) or f
write.produce = lambda show, findings, focus, req, paper, dry: {"id": show, "title": paper}
write.make("deep-dive")
r = first()
assert r["status"] == "done" and set(r["episodes"]) == {"en", "fr"} and r["episodes"]["fr"]["show"] == "deep-dive-fr"
assert seen == [["P"]] and second()["status"] == "queued"
def broken(*a): raise RuntimeError("no")
write.produce = broken
try: write.make("deep-dive"); raise SystemExit("hid a failure")
except RuntimeError: pass
assert second()["status"] == "failed"
print("writer: all checks passed")
