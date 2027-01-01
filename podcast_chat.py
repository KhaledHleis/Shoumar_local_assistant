"""Shoumar's side of the podcasts: requests, schedule, show settings, opinions and news.
The writer (podcast/write.py) is a separate program; the two only share files in <vault>/podcast/.
"""
import datetime, json, os, re, uuid
import papers

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
PROGRAMS = {"science": ["science"], "french": ["french"], "deep-dive": ["deep-dive-en", "deep-dive-fr"]}


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(path + ".tmp", path)


def program(name):
    name = str(name).strip().lower()
    if name not in PROGRAMS:
        raise ValueError(f"no such show: {name} (science, french or deep-dive)")
    return name


class Podcast:
    def __init__(self, vault, media):
        self.dir, self.media = os.path.join(vault, "podcast"), media
        self.requests, self.news_dir = os.path.join(self.dir, "requests"), os.path.join(self.dir, "news")

    # ---------- Requests ----------
    def suggest(self, show, topic, note="", now=False):
        show, topic = program(show), papers.one_line(str(topic), 200)
        if not topic:
            raise ValueError("an episode needs a subject")
        when = datetime.datetime.now(papers.TZ)
        req = {"id": f"{when:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}", "show": show, "kind": "topic",
               "languages": papers.LANGUAGES if show == "deep-dive" else ["fr" if show == "french" else "en"],
               "status": "queued", "title": topic, "note": str(note or "").strip(),
               "created": when.isoformat(timespec="seconds"), "now": now is True}
        hidden = os.path.join(self.requests, "." + req["id"])  # renamed once complete
        write_json(os.path.join(hidden, "request.json"), req)
        os.rename(hidden, os.path.join(self.requests, req["id"]))
        return req

    def change(self, rid, note=None, now=None, minutes=None):
        req = papers.find_waiting(self.requests, rid)
        if note is not None:
            req["note"] = str(note).strip()
        if now is not None:
            req["now"] = now is True
        if minutes is not None:
            req["minutes"] = self.minutes(minutes)
        papers.save_request(self.requests, req)
        return req

    def when(self, req):
        """When a waiting request is made, in words."""
        plan = self.schedule().get(req["show"])
        return "being made next" if req.get("now") or not plan else f"for the next {self.days_text(plan)} episode"

    # ---------- Shows ----------
    def schedule(self):
        """{program: {"days": [...], "time": "HH:MM", "since": iso}}. A show that isn't in it has no
        automatic episodes, and its requests are made as soon as possible."""
        return read_json(os.path.join(self.dir, "schedule.json"), {})

    def days_text(self, plan):
        days = [d for d in DAYS if d in plan["days"]]
        return "daily" if len(days) == 7 else ", ".join(d.capitalize() for d in days)

    @staticmethod
    def minutes(value):
        value = int(value)
        if not 3 <= value <= 40:
            raise ValueError("an episode can last from 3 to 40 minutes")
        return value

    def update_show(self, a):
        """Change a show's days, time, topics, length or pace. Returns what changed, in words."""
        show, done = program(a["show"]), []
        plans, path = self.schedule(), os.path.join(self.dir, "shows.json")
        shows = read_json(path, {})
        plan = dict(plans.get(show, {"time": "07:30"}))
        if "days" in a:
            given = a["days"] if isinstance(a["days"], list) else [a["days"]]
            days = [str(d).strip().lower()[:3] for d in given]
            if any(d not in DAYS + ["dai"] for d in days):
                raise ValueError(f"I don't know these days: {a['days']}")
            plan["days"] = DAYS if "dai" in days else [d for d in DAYS if d in days]
        if a.get("time"):
            plan["time"] = datetime.datetime.strptime(str(a["time"]), "%H:%M").strftime("%H:%M")
            if not plan.get("days"):
                raise ValueError("a time needs days too")
        each = []
        for name in PROGRAMS[show]:
            if name not in shows:
                raise ValueError("the podcast isn't set up")
            each.append(shows[name])
        if a.get("minutes"):
            value = self.minutes(a["minutes"])
            for s in each:
                s["minutes"] = value
            done.append(f"{value} minutes")
        if a.get("pace") is not None:
            value = max(-1.0, min(1.0, float(a["pace"])))
            for s in each:
                s["pace"] = value
            done.append(f"pace {value:+.1f}" if value else "normal pace")
        for s in each:
            s["topics"] = [t for t in s.get("topics", []) if not any(
                str(x).strip().lower() in t.lower() for x in a.get("remove_topics") or [] if str(x).strip())]
            have = [t.lower() for t in s["topics"]]
            s["topics"] += [t for t in (papers.one_line(str(x), 100) for x in a.get("add_topics") or [])
                            if t and t.lower() not in have]
        if a.get("remove_topics") or a.get("add_topics"):
            done.append("topics: " + (", ".join(each[0]["topics"]) or "(none)"))
        if "days" in a or a.get("time"):
            plans.pop(show, None)
            if plan["days"]:
                plan["since"] = datetime.datetime.now(papers.TZ).isoformat(timespec="seconds")
                plans[show] = plan
            write_json(os.path.join(self.dir, "schedule.json"), plans)
            done.insert(0, f"{self.days_text(plan)}, ready by {plan['time']}" if plan["days"]
                        else "no automatic episodes")
        write_json(path, shows)
        if not done:
            raise ValueError("nothing to change")
        return show, "; ".join(done)

    # ---------- Opinions ----------
    def episodes(self, limit=6):
        """The latest episodes of all shows, newest first."""
        found = []
        for name in [n for names in PROGRAMS.values() for n in names]:
            for e in read_json(os.path.join(self.media, name, "episodes.json"), []):
                found.append({**e, "show": name})
        return sorted(found, key=lambda e: e["published"], reverse=True)[:limit]

    def opinion(self, text, episode=""):
        """Add what the listener thinks to the writer's memory. Without an episode: a general wish."""
        text, about = " ".join(str(text).split()), "podcasts in general"
        if not text:
            raise ValueError("no opinion given")
        if episode:
            e = next((e for e in self.episodes(200) if e["id"] == str(episode).strip()), None)
            if e is None:
                raise ValueError(f"no such episode: {episode}")
            about = f"{e['show']} \"{e['title']}\""
        path = os.path.join(self.dir, "memory.md")
        os.makedirs(self.dir, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:  # one short write, so the writer can append too
            f.write(f"- {datetime.datetime.now(papers.TZ):%Y-%m-%d} OPINION on {about}: {text}\n")
        return about

    # ---------- News from the writer ----------
    def news(self):
        """[(path, item)] the writer left for Shoumar to tell, oldest first."""
        names = sorted(os.listdir(self.news_dir)) if os.path.isdir(self.news_dir) else []
        found = [(os.path.join(self.news_dir, n), read_json(os.path.join(self.news_dir, n), None))
                 for n in names if n.endswith(".json")]
        return [(p, i) for p, i in found if isinstance(i, dict)]

    @staticmethod
    def news_text(item):
        if item.get("failed"):
            return f"⚠️ I couldn't make this episode: {item['failed']}\n{item.get('why', '')}".strip()
        return f"🎙 New episode: {item['title']}\n{item['show_title']}, {item['minutes']} min\n\n{item['summary']}"

    # ---------- For the model's prompt ----------
    def overview(self):
        shows, plans, lines = read_json(os.path.join(self.dir, "shows.json"), {}), self.schedule(), []
        for name, parts in PROGRAMS.items():
            s = shows.get(parts[0], {})
            plan = plans.get(name)
            lines.append(f"{name} | {' and '.join(shows.get(p, {}).get('title', p) for p in parts)} | "
                         + (f"{self.days_text(plan)} by {plan['time']}" if plan else "only when he asks for an episode")
                         + f" | {s.get('minutes', '?')} min, pace {s.get('pace', 0)} | topics: "
                         + (", ".join(s.get("topics", [])) or "(none)"))
        return "\n".join(lines)
