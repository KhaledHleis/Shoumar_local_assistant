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
assert d["condition_values"] == {"speaking_rate": 16.8} and style["controls"]["expressive.expressive"] == 5
assert (style["start"], style["end"], stress["start"], stress["end"]) == (0, 4, 4, 9)  # no overlap
assert stress["controls"]["mood.arousal"] == 2 and stress["controls"]["expressive.expressive"] == 5
spans = v.delivery({"text": "One two three four", "stress": ["four", "one"]}, "en")["control_spans"]
assert [(s["start"], s["end"]) for s in spans] == [(0, 3), (3, 10), (14, 18)]
assert v.delivery({"text": "abcd", "style": "warm"}, "fr", 0.5)["control_spans"][0]["controls"]["mood.valence"] == 1
assert v.delivery({"text": "a", "stress": ["a"]}, "fr", 0) == {"condition_values": {"speaking_rate": 12}}
assert "delivery.conversational" not in v.delivery({"text": "a", "style": "serious"}, "en")["control_spans"][0]["controls"]

cut = v.split_long([{"host": "a", "text": "Un deux trois ! Quatre ? " + "Cinq six sept huit. " * 6, "pause": 1, "section": "S"}])
assert len(cut) > 1 and all(len(p["text"]) <= 75 for p in cut)
assert [p["pause"] for p in cut] == [0.45] * (len(cut) - 1) + [1] and [p.get("section") for p in cut] == ["S"] + [None] * (len(cut) - 1)
slow = v.split_long([{"host": "a", "text": "This is the first step of it. " * 4, "pace": -0.3}])
assert slow[0]["pause"] == 0.75  # more time around what is said slowly
assert v.split_long([{"host": "a", "text": "Court."}]) == [{"host": "a", "text": "Court."}]
assert v.delivery({"text": "A big one", "host": "savannah", "stress": ["big"]}, "en")["control_spans"][1]["controls"]["emphasis_nv_nodur.emphasis"] == 4.5

def take(samples):
    import io, wave
    f = io.BytesIO()
    with wave.open(f, "wb") as w:
        w.setparams((1, 2, 1000, 0, "NONE", "")); w.writeframes(array.array("h", samples).tobytes())
    return f.getvalue()
assert v.cut_off(take([9000] * 500)) and not v.cut_off(take([9000] * 500 + [20] * 60))
assert len(v.chime(8000, [440, 880], 0.2, 1)) == 2 * int(8000 * 1.2)
assert v.usable("And Mimi?", 0.62, "And me") and not v.usable("This is a longer passage.", 0.62, "passage")
assert v.usable("Là, tau vaut exactement un.", 0.69, "Là tovo exactement un")

long = "And this next sentence is quite long, so that both together go far past the limit of one hundred and ten."
assert v.split_long([{"host": "a", "text": "Yes. " + long}])[0]["text"] != "Yes."  # never a lone "Yes."
assert v.score("sixty centimetres", "60 centimeters") == 1

rate = 1000
pcm = array.array("h", [0] * 500 + [5000] * 200 + [0] * 900).tobytes()
assert len(v.trim(pcm, rate)) // 2 == 50 + 200 + 110
assert v.trim(bytes(200), rate) == bytes(200)
# names are said as the listener chose
say = {"Khaled": ("/xa/", ["Halid", "Khalid"]), "Hleis": ("Hoolayss", ["Hulace"])}
assert v.named("Khaled Hleis, and Khaledi.", say) == "\ue000xa\ue001 Hoolayss, and Khaledi."
assert v.score_named("A paper by Khaled Hleis.", "A paper by Halid Hulace.", "en", say) == 1
assert v.score_named("A paper by Khaled Hleis.", "A paper by Calidoulet.", "en", say) < 0.95
assert v.score_named("A paper by him.", "A paper by her.", "en", say) == v.score("A paper by him.", "A paper by her.")
print("all voice checks passed")
