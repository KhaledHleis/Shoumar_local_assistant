"""Checks RELEASES.md and how Shoumar reads it. No network, no model, nothing touches the real bot or vault."""
import contextlib, io, json, os, re, shutil, tempfile, types, unittest
from test_papers import HERE, load_bot

OLD = "# Notes\n\n## 1.1 (2027-01-02): Second\n- Two\n\n## 1.0 (2027-01-01): First\n- One\n"
NEW = OLD.replace("## 1.1", "## 1.2 (2027-01-03): Third\n- Three\n\n## 1.1")


class Releases(unittest.TestCase):
    def load(self, text=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = os.path.join(tmp.name, "RELEASES.md")
        if text:
            self.write(text)
        with contextlib.redirect_stdout(io.StringIO()):
            return load_bot(tmp.name)

    def write(self, text):
        with open(self.file, "w", encoding="utf-8") as f:
            f.write(text)

    def test_the_real_file(self):
        bot = self.load()
        shutil.copy(os.path.join(HERE, "RELEASES.md"), self.file)
        found = bot.releases()
        with open(self.file, encoding="utf-8") as f:
            self.assertEqual(len(found), len(re.findall(r"^## ", f.read(), re.M)), "a heading has the wrong format")
        numbers = [tuple(map(int, r["version"].split("."))) for r in found]
        self.assertEqual(numbers, sorted(set(numbers), reverse=True), "newest first, each number once")
        dates = [r["date"] for r in found]
        self.assertEqual(dates, sorted(dates, reverse=True))
        for r in found:
            self.assertTrue(r["notes"].startswith("- "), r["version"])
            self.assertLess(len(r["notes"]), 3000, "must fit in one Telegram message")

    def test_version_command(self):
        bot = self.load(OLD)
        reply = bot.version_reply()
        self.assertIn("1.1 (2027-01-02)", reply)
        self.assertIn("• Two", reply)
        self.assertNotIn("One", reply)
        self.assertNotIn("restart", reply)
        self.write(NEW)  # an agent changed the files, but the running code is still the old one
        reply = bot.version_reply()
        self.assertIn("1.1 (2027-01-02)", reply)
        self.assertIn("• Two", reply)
        self.assertIn("1.2", reply)
        self.assertIn("restart", reply)
        self.assertIn("Three", bot.release_notes())
        self.assertIn("1.2", bot.version_line())

    def test_without_a_file(self):
        bot = self.load()
        self.assertIn("unknown", bot.version_reply())
        self.assertIn("unknown", bot.version_line())
        bot.release_notes()

    def test_chat_opens_the_notes(self):
        bot = self.load(OLD)
        bot.upcoming_events = lambda: "(none)"
        prompts = []
        answers = [{"reply": "", "actions": [{"type": "open_memory", "name": "release-notes"}]},
                   {"reply": "It was the first one.", "actions": []}]

        def model(prompt, **k):
            prompts.append(prompt)
            return types.SimpleNamespace(stdout=json.dumps(answers[len(prompts) - 1]), stderr="")
        bot.run_claude = model
        self.assertEqual(bot.ask_claude("What was in 1.0?"), "It was the first one.")
        self.assertNotIn("- One", prompts[0])
        self.assertIn("- One", prompts[1])
        for handler in (bot.write_memory, bot.delete_memory):  # the coding agents own this file
            self.assertRaises(ValueError, handler, {"name": "Release notes", "content": "x"})


if __name__ == "__main__":
    unittest.main()
