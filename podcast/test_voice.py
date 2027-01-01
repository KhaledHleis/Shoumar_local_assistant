"""Checks voice.py without any model: python3 test_voice.py"""
import array
import voice as v

assert v.score("L’année commence à Pâques !", "l'annee commence à pâques") == 1
got = "Bonjour à tous mes amis. Non."
assert not v.usable("Bonjour à tous mes amis", 0.79, got)
long = "Franchement, je ne m'attendais pas à cette réponse, et pourtant elle est très simple !"
assert v.score(long, long + " Non.") < v.GOOD  # stray words at the end are never accepted

assert v.score("It rose from three point one percent to three point eight.", "It rose from 3.1% to 3.8.") == 1
assert v.score("In twenty twenty-one, a hundred and twenty-three of 384,000.", "In 2021, a 123 of 384000") > v.GOOD
assert v.score("soixante-quinze pour cent, quatre-vingt-dix et vingt et un", "75%, 90 et 21", "fr") == 1
assert v.score("mille sept cent quatre-vingt-treize", "1793", "fr") == 1 and v.number(200, "fr") == "deux cent"
assert v.score("three point one", "3.8") < v.GOOD  # a wrong number is still wrong

d = v.delivery({"text": "Why today? Today!", "style": "curious", "pace": 9, "stress": ["today", "absent"]}, "en")
style, stress = d["control_spans"]
assert d["condition_values"] == {"speaking_rate": 18} and style["controls"]["expressive.expressive"] == 5
assert (style["start"], style["end"], stress["start"], stress["end"]) == (0, 4, 4, 9)  # no overlap
assert stress["controls"]["mood.arousal"] == 2 and stress["controls"]["expressive.expressive"] == 5
spans = v.delivery({"text": "One two three four", "stress": ["four", "one"]}, "en")["control_spans"]
assert [(s["start"], s["end"]) for s in spans] == [(0, 3), (3, 10), (14, 18)]
assert v.delivery({"text": "abcd", "style": "warm"}, "fr", 0.5)["control_spans"][0]["controls"]["mood.valence"] == 1
assert v.delivery({"text": "a", "stress": ["a"]}, "fr", 0) == {"condition_values": {"speaking_rate": 12}}
assert "delivery.conversational" not in v.delivery({"text": "a", "style": "serious"}, "en")["control_spans"][0]["controls"]

cut = v.split_long([{"host": "a", "text": "Un deux trois ! Quatre ? " + "Cinq six sept huit. " * 6, "pause": 1}])
assert len(cut) == 2 and all(len(p["text"]) <= 110 for p in cut) and [p["pause"] for p in cut] == [0.2, 1]
assert v.split_long([{"host": "a", "text": "Court."}]) == [{"host": "a", "text": "Court."}]

assert v.usable("And Mimi?", 0.62, "And me") and not v.usable("This is a longer passage.", 0.62, "passage")
assert v.usable("Là, tau vaut exactement un.", 0.69, "Là tovo exactement un")

long = "And this next sentence is quite long, so that both together go far past the limit of one hundred and ten."
assert len(v.split_long([{"host": "a", "text": "Yes. " + long}])) == 1  # never a lone "Yes."
assert v.score("sixty centimetres", "60 centimeters") == 1

rate = 1000
pcm = array.array("h", [0] * 500 + [5000] * 200 + [0] * 900).tobytes()
assert len(v.trim(pcm, rate)) // 2 == 50 + 200 + 50
assert v.trim(bytes(200), rate) == bytes(200)
print("all voice checks passed")
