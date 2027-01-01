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
assert p == {"host": "arthur", "style": "neutral", "pace": 1, "pause": 0.3, "stress": ["big"], "text": "A big one.", "section": "Opening"}, p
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
write.produce = lambda show, findings, focus, req, paper, dry, **k: {"id": show, "title": paper}
write.make("deep-dive")
r = first()
assert r["status"] == "done" and set(r["episodes"]) == {"en", "fr"} and r["episodes"]["fr"]["show"] == "deep-dive-fr"
assert seen == [["P"]] and second()["status"] == "queued"
def broken(*a, **k): raise RuntimeError("no")
write.produce = broken
try: write.make("deep-dive"); raise SystemExit("hid a failure")
except RuntimeError: pass
assert second()["status"] == "failed"

# The schedule: a slot is due from its lead time on, never before the schedule was set
import datetime
def at(text): return datetime.datetime.fromisoformat(text).replace(tzinfo=feed.TZ)
plan = {"days": ["mon", "fri"], "time": "07:30", "since": at("2027-01-01T12:00").isoformat()}
assert write.slot(plan, at("2027-01-01T13:00")) is None  # Friday's slot was before "since"
assert write.slot(plan, at("2027-01-04T06:00")) is None
assert write.slot(plan, at("2027-01-04T06:20")) == at("2027-01-04T07:30")
assert write.slot(plan, at("2027-01-04T20:00")) == at("2027-01-04T07:30")  # the laptop was off
assert write.slot(plan, at("2027-01-05T09:00")) is None  # too late
midnight = {**plan, "time": "00:30"}
assert write.slot(midnight, at("2027-01-03T23:40")) == at("2027-01-04T00:30")

# The timer
import shutil
shutil.rmtree(write.REQUESTS)
chat = podcast = write.podcast_chat.Podcast(tmp, str(feed.MEDIA))
feed.shows()
ran = []
def fake(show, dry=False):
    ran.append((show, [r["title"] for r in write.waiting(show)][:1]))
    for r in write.waiting(show)[:1]:
        write.mark(r, status="done")
    return [{"title": "T"}]
real, write.make = write.make, fake
chat.suggest("science", "Codecs")
write.due(); write.due()
assert ran == [("science", ["Codecs"])], ran  # no schedule: made at once, and once only
chat.update_show({"show": "science", "days": ["Monday", "fri"], "time": "7:30"})
plans = podcast.schedule(); plans["science"]["since"] = at("2027-01-01T12:00").isoformat()
feed.write_atomic(feed.VAULT / "schedule.json", json.dumps(plans).encode())
chat.suggest("science", "Waits"); ran.clear()
write.due(at("2027-01-03T10:00")); assert ran == []
write.due(at("2027-01-04T06:30")); write.due(at("2027-01-04T06:40"))
assert ran == [("science", ["Waits"])], ran
ran.clear(); chat.suggest("science", "Later"); chat.suggest("science", "Now", now=True)
write.due(at("2027-01-05T10:00")); assert ran == [("science", ["Now"])], ran

# Failures: a second try for a scheduled episode, then Shoumar is told; an interrupted one is taken up again
def breaks(show, dry=False):
    for r in write.waiting(show)[:1]:
        write.mark(r, status="failed")
    raise RuntimeError("no network")
write.make = breaks
write.due(at("2027-01-08T06:30"))
assert chat.news() == [] and [r["title"] for r in write.waiting("science")] == ["Later"]
write.due(at("2027-01-08T06:40")); assert chat.news() == []  # too soon for another try
runs = json.loads((feed.MEDIA / "runs.json").read_text()); runs["science"]["began"] = at("2027-01-01T00:00").isoformat()
feed.write_atomic(feed.MEDIA / "runs.json", json.dumps(runs).encode())
write.due(at("2027-01-08T07:30"))
assert [i["failed"] for _, i in chat.news()] == ["Later"] and write.waiting("science") == []
r = chat.suggest("french", "Le pain"); write.mark(r, status="writing"); ran.clear(); write.make = fake
write.due(at("2027-01-09T10:00")); assert ran == [("french", ["Le pain"])]
print("writer: all checks passed")
