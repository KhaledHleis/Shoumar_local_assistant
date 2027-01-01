"""Checks voice.py without any model: python3 test_voice.py"""
import array
import voice as v

assert v.score("L’année commence à Pâques !", "l'année commence à pâques") == 1
assert v.score("Bonjour à tous", "Bonjour à tous. Non.") < 0.9
long = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen"
assert v.score(long, long + " no") < 0.97  # one stray word at the end is never accepted

d, s = v.controls({"text": "Why today? Today!", "style": "curious", "pace": 9, "stress": ["today", "absent"]}, "en")
assert d["delivery.tempo"] == 1.5 and d["expressive.expressive"] == 5
assert [(x["start"], x["end"]) for x in s] == [(4, 9)]
assert v.controls({"text": "a"}, "fr")[0]["delivery.tempo"] == -0.5
assert v.controls({"text": "a", "stress": ["a"]}, "fr", plain=True) == ({}, [])
assert "delivery.conversational" not in v.controls({"text": "a", "style": "serious"}, "en")[0]

rate = 1000
pcm = array.array("h", [0] * 500 + [5000] * 200 + [0] * 900).tobytes()
assert len(v.trim(pcm, rate)) // 2 == 50 + 200 + 50
assert v.trim(bytes(200), rate) == bytes(200)
print("all voice checks passed")
