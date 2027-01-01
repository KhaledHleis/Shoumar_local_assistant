"""Shoumar's side of the podcasts. No network, no model, nothing touches the real bot or vault."""
import types, contextlib, datetime, io, json, os, tempfile, unittest
from unittest import mock
import papers
from test_papers import PDF, load_bot, make_pdf

SHOWS = {"science": {"title": "News", "topics": ["AI"], "minutes": 12},
         "french": {"title": "Doucement", "topics": [], "minutes": 8},
         "deep-dive-en": {"title": "Deep", "topics": []}, "deep-dive-fr": {"title": "Plongée", "topics": []}}
EPISODE = {"id": "abc", "title": "Tokens", "published": "2027-01-01T10:00:00+01:00"}


class Chat(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with contextlib.redirect_stdout(io.StringIO()):
            self.bot = load_bot(tmp.name)
        self.p = self.bot.podcast
        self.write(os.path.join(self.p.dir, "shows.json"), SHOWS)
        self.write(os.path.join(self.p.media, "science", "episodes.json"), [EPISODE])
        self.sent = []
        self.bot.call = lambda method, **k: self.sent.append(k["text"])

    def write(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(data, f)

    def at(self, hour):
        real = datetime.datetime

        class Clock(real):
            @classmethod
            def now(cls, tz=None):
                return real.now(tz).replace(hour=hour, minute=0)
        return mock.patch.object(self.bot.datetime, "datetime", Clock)

    def test_suggest_then_change(self):
        self.assertIn("being made next", self.bot.suggest_episode({"show": "french", "topic": "Le pain", "note": "easy"}))
        req = papers.waiting(self.bot.REQUESTS_DIR)[0]
        self.assertEqual((req["kind"], req["languages"], req["note"]), ("topic", ["fr"], "easy"))
        self.bot.update_show({"show": "french", "days": ["sun"], "time": "8:00"})
        self.assertIn("next Sun episode", self.bot.episode_listing())
        self.assertIn("10 min", self.bot.update_episode({"id": req["id"], "now": True, "minutes": 10}))
        self.assertIn("easy", self.bot.episode_listing())
        self.assertIn("Le pain", self.bot.episode_overview())
        self.bot.cancel_episode({"id": req["id"]})
        for bad in ({"show": "sport", "topic": "x"}, {"show": "french", "topic": " "}):
            self.assertRaises(ValueError, self.bot.suggest_episode, bad)

    def test_show_settings(self):
        self.assertIn("daily, ready by 07:30", self.bot.update_show({"show": "science", "days": ["daily"]}))
        self.bot.update_show({"show": "science", "time": "18:00", "add_topics": ["Robots", "ai"], "remove_topics": []})
        self.assertIn("daily by 18:00", self.p.overview())
        self.assertIn("AI, Robots", self.p.overview())
        self.bot.update_show({"show": "science", "remove_topics": ["robot"], "pace": -3})
        self.assertIn("pace -1.0 | topics: AI", self.p.overview())
        self.bot.update_show({"show": "deep-dive", "minutes": 10})
        with open(os.path.join(self.p.dir, "shows.json")) as f:
            self.assertEqual(json.load(f)["deep-dive-fr"]["minutes"], 10)
        self.assertIn("no automatic", self.bot.update_show({"show": "science", "days": []}))
        for bad in ({}, {"time": "25:00"}, {"days": ["someday"]}, {"minutes": 500}, {"time": "08:00"}):
            self.assertRaises(ValueError, self.bot.update_show, {"show": "science", **bad})

    def test_opinion(self):
        self.bot.episode_feedback({"id": "abc", "text": "too\nfast"})
        self.bot.episode_feedback({"text": "more maths"})
        with open(os.path.join(self.p.dir, "memory.md")) as f:
            lines = f.read().splitlines()
        self.assertTrue(lines[0].endswith('OPINION on science "Tokens": too fast') and "in general: more maths" in lines[1])
        self.assertRaises(ValueError, self.bot.episode_feedback, {"id": "nope", "text": "x"})

    def test_news(self):
        item = {"id": "abc", "show": "science", "show_title": "News", "title": "Tokens", "minutes": 11, "summary": "S."}
        for n in "ab":
            self.write(os.path.join(self.p.news_dir, n + ".json"), {**item, "title": "Tokens " + n})
        self.write(os.path.join(self.p.news_dir, "c.json"), {"failed": "Bread"})
        self.write(os.path.join(self.p.news_dir, "d.json"), {"odd": 1})
        with self.at(23):
            self.bot.run_podcast_news()
        self.assertEqual(self.sent, [])
        with self.at(9), contextlib.redirect_stdout(io.StringIO()):
            self.bot.run_podcast_news()
            self.bot.run_podcast_news()
        self.assertEqual(len(self.sent), 3)
        self.assertIn("News, 11 min", self.sent[0])
        pending = self.bot.load_checkins()["pending"]
        self.assertEqual(len(pending), 1)  # one question for both
        self.assertIn("Tokens a", pending[0]["why"])
        self.assertIn("Tokens b", pending[0]["why"])
        self.assertIn("T18:30", pending[0]["at"])

    def test_blocked_paper(self):
        url = "https://journal.example/doi/10.1234/abc.5"
        self.bot.history[:] = [["Khaled", url]]
        blocked = papers.PaperError("no", blocked=True, title="A Paper About Microphones")
        with mock.patch.object(papers, "fetch", side_effect=blocked):
            self.assertIn("send it to me", self.bot.request_episode({"url": url, "note": "the maths"}))
            self.bot.request_episode({"url": url})
        self.assertEqual(papers.waiting(self.bot.REQUESTS_DIR), [])  # the writer must not start
        self.assertEqual(len(papers.need_pdf(self.bot.REQUESTS_DIR)), 1)
        self.assertIn("waiting for you", self.bot.episode_listing())
        with mock.patch.object(papers, "fetch", side_effect=papers.PaperError("bad link")):
            self.assertRaises(ValueError, self.bot.request_episode, {"url": url})
        other = make_pdf("Completely Different Subject")
        self.assertIsNone(self.p.give_pdf(other, "x.pdf"))
        req = self.p.give_pdf(PDF, "a.pdf", "start with noise")
        self.assertEqual((req["status"], req["note"]), ("queued", "the maths\nstart with noise"))
        self.assertTrue(os.path.exists(os.path.join(self.bot.REQUESTS_DIR, req["id"], "paper.txt")))
        self.assertIsNone(self.p.give_pdf(PDF, "a.pdf"))

    def test_names_in_shoumars_voice(self):
        made = []
        fake = types.SimpleNamespace(phonemize=lambda text, lang: text.replace("Khaled", "kald").replace("'s", "z"))
        self.bot.tts = types.SimpleNamespace(tokenizer=fake, create=lambda text, **k: made.append((text, k)))
        self.bot.voiced("Hi Khaled")  # nothing chosen yet
        path = os.path.join(self.bot.DATA_DIR, "podcast", "names.json")
        with open(path, "w") as f:
            json.dump({"Khaled": {"shoumar": "xalid"}}, f)
        self.bot.voiced("Hi Khaled, Khaled's bus is late")
        self.bot.voiced("No name here")
        self.assertEqual([m[0] for m in made], ["Hi Khaled", "Hi xalid, xalidz bus is late", "No name here"])
        self.assertEqual([bool(m[1].get("is_phonemes")) for m in made], [False, True, False])

    def test_news_about_papers(self):
        text = self.p.news_text({"need_pdf": "Deep Cables", "url": "https://x.org"})
        self.assertIn("send me the PDF", text)
        item = {"title": "T", "show_title": "N", "minutes": 9, "summary": "S", "left_out": ["Closed paper"]}
        self.assertIn("• Closed paper", self.p.news_text(item))


if __name__ == "__main__":
    unittest.main()
