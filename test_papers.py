"""Tests for episode requests. No network, no model, and nothing touches the real bot or vault."""
import json, os, sys, tempfile, types, unittest
from unittest import mock
import papers

HERE = os.path.dirname(os.path.abspath(__file__))


def make_pdf(title, words=400):
    """A small one-page PDF with a large title."""
    body = f"BT /F1 24 Tf 50 750 Td ({title}) Tj ET\n"
    for i in range(0, words, 10):
        body += f"BT /F1 9 Tf 50 {730 - i} Td ({' '.join(f'word{j}' for j in range(i, i + 10))}) Tj ET\n"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(body)} >>\nstream\n{body}endstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, places = "%PDF-1.4\n", []
    for n, obj in enumerate(objs, 1):
        places.append(len(out))
        out += f"{n} 0 obj\n{obj}\nendobj\n"
    start = len(out)
    out += f"xref\n0 6\n0000000000 65535 f \n" + "".join(f"{p:010} 00000 n \n" for p in places)
    return (out + f"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF").encode()


PDF = make_pdf("A Paper About Microphones")


def load_bot(folder):
    """bot.py up to its Start section, with stand-ins for everything outside (see changing.md)."""
    env = {"TELEGRAM_TOKEN": "x", "TELEGRAM_CHAT_ID": "1", "GOOGLE_CALENDAR_ID": "x",
           "SHOUMAR_DATA": os.path.join(folder, "vault")}
    fakes = {name: mock.MagicMock() for name in (
        "google", "google.oauth2", "google.oauth2.service_account", "googleapiclient",
        "googleapiclient.discovery", "soundfile", "kokoro_onnx")}
    with open(os.path.join(HERE, "bot.py"), encoding="utf-8") as f:
        source = f.read().split("# ---------- Start ----------")[0]
    bot = types.ModuleType("bot")
    bot.__file__ = os.path.join(folder, "bot.py")
    with mock.patch.dict(os.environ, env), mock.patch.dict(sys.modules, fakes):
        exec(compile(source, "bot.py", "exec"), bot.__dict__)
    return bot


class Papers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.join(tmp.name, "requests")

    def test_links(self):
        pdf = "https://arxiv.org/pdf/2212.04356"
        for url in ("https://arxiv.org/abs/2212.04356", "https://www.arxiv.org/pdf/2212.04356.pdf",
                    "https://arxiv.org/html/2212.04356", "https://huggingface.co/papers/2212.04356",
                    "https://doi.org/10.48550/arXiv.2212.04356"):
            self.assertEqual(papers.pdf_link(url), pdf, url)
        self.assertEqual(papers.pdf_link("https://arxiv.org/abs/2212.04356v2"), pdf + "v2")
        self.assertEqual(papers.pdf_link("https://arxiv.org/abs/cs/0112017"),
                         "https://arxiv.org/pdf/cs/0112017")
        self.assertEqual(papers.pdf_link("https://openreview.net/forum?id=ab"),
                         "https://openreview.net/pdf?id=ab")
        self.assertEqual(papers.pdf_link("https://example.org/x"), "https://example.org/x")

    def test_home_network_refused(self):
        for url in ("http://127.0.0.1/a.pdf", "http://192.168.1.1/", "http://[::1]/",
                    "http://localhost:8080/", "http://100.100.1.1/", "file:///etc/passwd"):
            with self.assertRaises(papers.PaperError, msg=url):
                papers.check_url(url)
            with self.assertRaises(papers.PaperError, msg=url):
                papers.SafeRedirects().redirect_request(None, None, 302, "", {}, url)

    def test_pdf_queued(self):
        req, new = papers.add_pdf(self.root, PDF, "1234.pdf", "focus on noise")
        self.assertTrue(new)
        self.assertEqual(req["title"], "A Paper About Microphones")
        folder = os.path.join(self.root, req["id"])
        self.assertEqual(sorted(os.listdir(folder)), ["paper.pdf", "paper.txt", "request.json"])
        with open(os.path.join(folder, "request.json")) as f:
            self.assertEqual(json.load(f), req)
        self.assertEqual((req["status"], req["languages"]), ("queued", ["en", "fr"]))

    def test_same_paper_twice(self):
        papers.add_pdf(self.root, PDF, "a.pdf", "one")
        req, new = papers.add_pdf(self.root, PDF, "b.pdf", "two")
        self.assertFalse(new)
        self.assertEqual(req["note"], "one\ntwo")
        self.assertEqual(len(papers.waiting(self.root)), 1)

    def test_bad_files(self):
        for data in (b"hello", b"%PDF-1.4 broken", make_pdf("A Scan With No Text", 10)):
            with self.assertRaises(papers.PaperError):
                papers.add_pdf(self.root, data, "a.pdf")
        self.assertEqual(papers.load_requests(self.root), [])

    def fetch(self, pages):
        def download(url):
            if url not in pages:
                raise papers.PaperError("refused")
            return pages[url], url, "utf-8"
        with mock.patch.object(papers, "download", download):
            return papers.fetch("https://j.org/p")

    def test_journal_page(self):
        page = (b'<title>J</title><meta name="citation_title" content="Nice &amp; Short">'
                b'<meta name="citation_pdf_url" content="/p.pdf"><p>' + b"abstract " * 400)
        got = self.fetch({"https://j.org/p": page, "https://j.org/p.pdf": PDF})
        self.assertEqual((got["title"], got["pdf"]), ("Nice & Short", PDF))
        with self.assertRaises(papers.PaperError):  # only the abstract can be reached
            self.fetch({"https://j.org/p": page})

    def test_article(self):
        got = self.fetch({"https://j.org/p": b"<title>Post</title><script>bad()</script><nav>menu</nav><p>"
                          + b"text " * 400})
        self.assertEqual((got["title"], got["pdf"]), ("Post", None))
        self.assertNotIn("bad", got["text"])
        self.assertNotIn("menu", got["text"])


class Bot(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bot = load_bot(tmp.name)

    def test_only_links_he_sent(self):
        page = {"text": "w " * 500, "title": "T", "pages": None, "pdf": None}
        self.bot.history[:] = [["Khaled", "look: arxiv.org/abs/1706.03762"], ["Shoumar", "https://evil.org/x"]]
        with mock.patch.object(papers, "fetch", return_value=page):
            self.assertIn("🎙", self.bot.request_episode({"url": "https://arxiv.org/abs/1706.03762"}))
            for url in ("https://evil.org/x", "https://", ""):
                with self.assertRaises(ValueError):
                    self.bot.request_episode({"url": url})

    def send(self, data, **doc):
        doc = {"file_id": "1", "file_name": "a.pdf", "mime_type": "application/pdf", **doc}
        answer = mock.MagicMock()
        answer.__enter__.return_value.read.return_value = data
        self.bot.call = lambda *a, **k: {"result": {"file_path": "documents/a.pdf"}}
        with mock.patch("urllib.request.urlopen", return_value=answer):
            return self.bot.receive_file(doc, "focus on noise")

    def test_file_then_change_then_cancel(self):
        self.assertIn("A Paper About Microphones", self.send(PDF))
        req = papers.waiting(self.bot.REQUESTS_DIR)[0]
        self.assertIn("focus on noise", self.bot.episode_listing())
        self.bot.update_episode({"id": req["id"], "note": "maths"})
        self.assertIn("maths", self.bot.episode_listing())
        self.bot.cancel_episode({"id": req["id"]})
        self.assertEqual(self.bot.episode_listing(), "(none)")
        self.assertEqual(len(os.listdir(self.bot.TRASH_DIR)), 1)

    def test_started_episode_is_left_alone(self):
        self.send(PDF)
        req = papers.waiting(self.bot.REQUESTS_DIR)[0]
        papers.save_request(self.bot.REQUESTS_DIR, {**req, "status": "writing"})
        for handler in (self.bot.update_episode, self.bot.cancel_episode):
            with self.assertRaises(papers.PaperError):
                handler({"id": req["id"], "note": "x"})

    def test_refused_files(self):
        self.assertIn("only read PDF", self.send(b"", file_name="a.docx", mime_type="x"))
        self.assertIn("20 MB", self.send(b"", file_size=30_000_000))
        self.assertTrue(self.send(b"junk").startswith("✗"))


if __name__ == "__main__":
    unittest.main()
