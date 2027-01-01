"""Checks newsletters.py with a fake mailbox: python3 test_newsletters.py"""
from email.message import EmailMessage
import newsletters as n

m = EmailMessage()
m["From"], m["Subject"] = "Écho IA <news@example.org>", "Un  résumé"
m["Date"], m["Message-ID"] = "Fri, 01 Jan 2027 06:00:00 +0000", "<1@x>"
m.set_content("View this in your browser")
m.add_alternative("<head><title>t</title><style>p{}</style></head><p>Modèle&nbsp;<b>rapide</b>\u200b</p>"
                  "<script>alert(1)</script><a href='https://example.org/a'>lire</a>"
                  "<a href='javascript:x'>non</a>", subtype="html")
calls = []


class Box:
    def select(self, name, readonly=False):
        assert readonly
        return "OK", [b"1"]

    def uid(self, cmd, *args):
        calls.append((cmd, *args))
        if cmd == "SEARCH":
            return "OK", [b"5"]
        return "OK", [(b"5 (BODY[] {9}", m.as_bytes()), b")"]

    def logout(self):
        calls.append(("LOGOUT",))


assert n.fetch(3, connect=Box) == []  # no list header: not a newsletter
calls.clear()
m["List-Unsubscribe"] = "<https://example.org/u>"
got, = n.fetch(3, connect=Box)
assert got["from"] == "Écho IA" and got["subject"] == "Un résumé" and got["date"] == "2027-01-01T07:00:00+01:00"
assert got["text"] == "Modèle rapide\nlire <https://example.org/a>non", repr(got["text"])
assert {c[0] for c in calls} == {"SEARCH", "FETCH", "LOGOUT"} and "PEEK" in calls[1][2]
print("all newsletter checks passed")
