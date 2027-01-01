"""Turn a passage list into one mp3, with its own delivery for every passage. See podcast/README.md.

python3 voice.py <script.json> <out.mp3> [--plain]

Script: {"language": "en", "passages": [{"host": "arthur", "text": "...", "style": "curious",
         "pace": -1..1, "stress": ["word"], "pause": seconds after it}, ...]}
Only host and text are required.
"""
import array, base64, contextlib, difflib, hashlib, io, json, os, pathlib, re, socket, subprocess, sys, tempfile, time
import unicodedata, urllib.request, wave

KIT = pathlib.Path(os.path.expanduser(os.environ.get("PODCAST_VOICES", "~/.cache/shoumar-tts")))
ZONOS = KIT / "z3/src/servers/ggml/build/zonos3-server"
ZONOS_GPU = KIT / "gpu/build/zonos3-server"  # twice as fast; the CPU takes over if it fails
LLAMA = KIT / "llama/llama-b13880/llama-server"
THREADS = os.environ.get("PODCAST_THREADS", "4")

# Reference clip of each host, all chosen by the listener except claire. French hosts "paul" and "hugo" are voices D and E of the voice test.
HOSTS = {
    "arthur": "refs_en/raw/p273_023_enhanced",
    "savannah": "z3/src/assets/default_voices/English/Savannah_en-American_F_1",
    "paul": "refs/4937_3731_000004-0001_enhanced",
    "hugo": "refs/1770_1028_000036-0002_enhanced",
    "claire": "ref_short",
}

# Doses stay inside the "safe" ranges of Zonos's own studio (assets/steering/studio_bundle_*.json), and
# moods at the lower doses its guide gives for this model. Higher ones break the speech.
BASE = {"delivery.conversational": 2, "expressive.expressive": 2}
STYLES = {
    "neutral": {},
    "warm": {"mood.valence": 2, "expressive.expressive": 3},
    "curious": {"mood.valence": 1, "mood.arousal": 1, "expressive.expressive": 5},
    "excited": {"emotions.happy": 2, "mood.arousal": 2, "expressive.expressive": 4},
    "amused": {"emotions.happy": 2.5, "delivery.conversational": 3},
    "surprised": {"mood.arousal": 3, "expressive.expressive": 6},
    "thoughtful": {"disfluency.disfluent": 3, "delivery.conversational": 3, "mood.arousal": -1},
    "calm": {"emotions.serene": 3, "expressive.expressive": 1},
    "serious": {"mood.valence": -1, "mood.dominance": 2, "expressive.expressive": 1, "delivery.conversational": 0},
}
# Hosts who sound best close to their plain voice get only this part of the style.
HOST_STYLE = {"savannah": 0.25}
# Characters per second asked of the model. Always send one: without it, short lines of the cloned
# French voices run on into made-up words.
RATE = {"en": 15, "fr": 12}
# The style stops this far into a passage. Kept up to the end, it also makes the voice run on.
STYLE_PART = 0.55
STRENGTHS = [1, 1, 0.5, 0.5, 0, 0]  # of the style, for each try
GOOD = 0.95   # the words are right
USABLE = 0.8  # worse than this after all tries: leave the passage out
MISHEARD = 0.65  # enough when nothing was added at the end: names and Greek letters are often misheard
SHORT = (14, 0.45)  # up to so many letters, speech recognition misses names, so ask for less


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def running(cmd, port, path):
    """Run a local model server for the length of the with block, so it uses no memory afterwards."""
    with tempfile.TemporaryFile("w+") as log:
        p = subprocess.Popen([str(c) for c in cmd], stdout=log, stderr=log)
        try:
            for _ in range(240):
                with contextlib.suppress(OSError):
                    urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2).close()
                    break
                if p.poll() is not None:
                    log.seek(0)
                    raise RuntimeError("model server stopped: " + log.read()[-600:])
                time.sleep(0.5)
            else:
                raise RuntimeError("model server did not start")
            yield port
        finally:
            p.terminate()
            p.wait()


def post(port, path, body, timeout=600):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "X-TTS-Session-ID": "podcast"})
    try:
        return urllib.request.urlopen(req, timeout=timeout).read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{path}: {e.code} {e.read()[:500].decode(errors='replace')}") from None


EN = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
      "seventeen eighteen nineteen").split()
EN_TENS = "x x twenty thirty forty fifty sixty seventy eighty ninety".split()
FR = ("zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize "
      "dix-sept dix-huit dix-neuf").split()
FR_TENS = "x x vingt trente quarante cinquante soixante soixante quatre-vingt quatre-vingt".split()


def number(n, language):
    """A whole number below a billion, in words."""
    small, tens, hundred = (FR, FR_TENS, "cent") if language == "fr" else (EN, EN_TENS, "hundred")
    if n < 20:
        return small[n]
    if n < 100:
        t, u = divmod(n, 10)
        if language == "fr" and t in (7, 9):
            u += 10
        link = " et " if language == "fr" and u in (1, 11) and t < 8 else " "
        return tens[t] + (link + small[u] if u else "")
    for size, word in ((10**6, "million"), (1000, "mille" if language == "fr" else "thousand"), (100, hundred)):
        if n >= size:
            many, rest = divmod(n, size)
            lead = "" if language == "fr" and many == 1 and size < 10**6 else number(many, language) + " "
            return lead + word + (" " + number(rest, language) if rest else "")


def spoken(text, language):
    """Digits as words: speech recognition writes "3.1%" for what the script spells out."""
    percent, point = (" pour cent", "virgule") if language == "fr" else (" percent", "point")
    if language == "en":
        text = re.sub(r"(met|lit|cent|fib)re(s?)\b", r"\1er\2", text)  # British and American spelling
    text = re.sub(r"(?<=\d)[,\u202f\u00a0 ](?=\d{3}(?!\d))", "", text).replace("%", percent)

    def words(m):
        whole = m[1]
        if language == "en" and len(whole) == 4 and "1100" <= whole < "2100" and whole[2:] != "00" and not m[2]:
            year = [number(int(whole[:2]), "en"), number(int(whole[2:]), "en")]  # mostly years, said in pairs
            return f" {' '.join(year)} "
        decimals = f" {point} " + " ".join(number(int(d), language) for d in m[2]) if m[2] else ""
        return f" {number(int(whole), language)}{decimals} " if len(whole) < 10 else m[0]
    return re.sub(r"(\d+)(?:[.,](\d+))?", words, text)


def letters(s):
    """Lower-case letters and digits only, without accents, so spelling differences count little."""
    s = unicodedata.normalize("NFKD", s.lower().replace("œ", "oe").replace("æ", "ae"))
    return "".join(c for c in s if c.isalnum())


def heard(asr, wav):
    audio = {"type": "input_audio", "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"}}
    out = json.loads(post(asr, "/v1/chat/completions", {"temperature": 0, "max_tokens": 400,
                     "messages": [{"role": "user", "content": [audio]}]}))
    return out["choices"][0]["message"]["content"].split("<asr_text>")[-1]


def score(text, got, language="en"):
    """1.0 = sounds the same. Extra sounds after the end cost more: that is how this model usually fails."""
    a, b = (letters(spoken(t, language)).replace("and", "") if language == "en" else letters(spoken(t, language))
            for t in (text, got))  # "a hundred and two" and "a hundred two" are the same number
    match = difflib.SequenceMatcher(None, a, b, autojunk=False)
    last = max((m.b + m.size for m in match.get_matching_blocks() if m.size > 2), default=0)
    return match.ratio() - 0.05 * min(len(b) - last, 10)


def delivery(passage, language, strength=1.0):
    """The part of a Zonos request that sets how a passage is spoken."""
    text, spans = passage["text"], []
    strength *= HOST_STYLE.get(passage.get("host"), 1)
    if strength:
        doses = {k: v * strength for k, v in {**BASE, **STYLES[passage.get("style", "neutral")]}.items() if v}
        end, at = max(1, round(len(text) * STYLE_PART)), 0
        words = (re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text, re.I) for w in passage.get("stress", []))
        for m in sorted(filter(None, words), key=lambda m: m.start()):  # the server refuses overlapping spans
            if m.start() < at:
                continue
            if at < min(m.start(), end):
                spans.append({"start": at, "end": min(m.start(), end), "controls": doses})
            inside = doses if m.start() < end else {}
            spans.append({"start": m.start(), "end": m.end(), "controls":
                          {**inside, "emphasis_nv_nodur.emphasis": 4 * strength,
                           "mood.arousal": inside.get("mood.arousal", 0) + strength}})
            at = m.end()
        if at < end:
            spans.append({"start": at, "end": end, "controls": doses})
    pace = max(-1.0, min(1.0, float(passage.get("pace", 0))))
    body = {"condition_values": {"speaking_rate": round(RATE[language] * (1 + 0.2 * pace), 1)}}
    return {**body, "control_spans": spans} if spans else body


def clip(host):
    stem = KIT / HOSTS[host]
    return next(p for p in (stem.with_name(stem.name + x) for x in (".wav", ".mp3", ".ogg")) if p.exists())


def fingerprint(tts, host):
    """The voice of a host as Zonos sees it. Made once and kept: it takes longer than most passages."""
    source = clip(host)
    saved = KIT / "fingerprints" / f"{host}-{int(source.stat().st_mtime)}.npy"
    if not saved.exists():
        who = json.loads(post(tts, "/v2/speakers", {"speaker_audio_base64":
                         base64.b64encode(source.read_bytes()).decode(), "speaker_audio_name": source.name}))
        who = who.get("speaker", who)["id"]
        req = urllib.request.Request(f"http://127.0.0.1:{tts}/v2/speakers/{who}/embedding",
                                     headers={"X-TTS-Session-ID": "podcast"})
        answer = json.loads(urllib.request.urlopen(req, timeout=120).read())
        values = array.array("f", next(v for v in answer.values() if isinstance(v, list)))
        head = "{'descr': '<f4', 'fortran_order': False, 'shape': (%d,), }" % len(values)
        head = head.ljust(117) + "\n"  # the .npy format wants the data to start at byte 128
        data = b"\x93NUMPY\x01\x00" + len(head).to_bytes(2, "little") + head.encode() + values.tobytes()
        saved.parent.mkdir(exist_ok=True)
        saved.write_bytes(data)
    return base64.b64encode(saved.read_bytes()).decode()


def usable(text, s, got):
    if len(letters(text)) <= SHORT[0]:
        return s >= SHORT[1]
    return s >= USABLE or s >= MISHEARD and letters(text)[-2:] == letters(got)[-2:]


def speak(tts, asr, passage, language, plain=False, log=print):
    """The best take of a passage as (score, wav, what was heard). Takes are kept three days, so an
    interrupted or corrected episode only has to speak what changed."""
    takes = KIT / "takes"
    takes.mkdir(exist_ok=True)
    key = {k: passage.get(k) for k in ("host", "text", "style", "pace", "stress")}
    key = hashlib.sha256(json.dumps([key, language, plain, HOSTS[passage["host"]], BASE, STYLES, RATE, HOST_STYLE],
                                    sort_keys=True).encode()).hexdigest()[:24]
    for old in takes.glob("*.wav"):
        if time.time() - old.stat().st_mtime > 3 * 86400:
            old.unlink()
    saved = takes / f"{key}.wav"
    if saved.exists():
        return 1, saved.read_bytes(), passage["text"]
    best = try_takes(tts, asr, passage, language, plain, log)
    if best[0] >= GOOD:
        part = saved.with_suffix(".part")
        part.write_bytes(best[1])
        part.replace(saved)
    return best


def try_takes(tts, asr, passage, language, plain, log):
    body = {"text": passage["text"], "language": {"en": "en_us", "fr": "fr_fr"}.get(language, language),
            "stream": False, "format": "wav", "speaker_mode": "embedding",
            "speaker_embedding_base64": fingerprint(tts, passage["host"])}
    best = (-1, b"", "")
    for n, strength in enumerate([0] * 4 if plain else STRENGTHS):
        t = time.time()
        wav = post(tts, "/v2/generate", {**body, **delivery(passage, language, strength), "seed": 7 + n})
        made = time.time() - t
        got = heard(asr, wav)
        s = score(passage["text"], got, language)
        best = max(best, (s, wav, got), key=lambda x: x[0])
        log(f"  {passage['host']:9}{passage.get('style', ''):11}x{strength:<4}{s:.2f} made in {made:.1f}s"
            + ("" if s >= GOOD else f"  heard: {got}"))
        if s >= GOOD:
            break
    return best


def trim(pcm, rate):
    """Cut the silence around a passage, keeping 50 ms, so that only the script sets the pauses."""
    a = memoryview(pcm).cast("h")
    step = rate // 100
    loud = [i for i in range(0, len(a), step) if max(map(abs, a[i:i + step])) > 250]
    if not loud:
        return pcm
    return pcm[max(0, loud[0] - 5 * step) * 2:(loud[-1] + 6 * step) * 2]


def log_now(line):
    print(line, flush=True)


def split_long(passages, limit=110):
    """Cut long passages between sentences. The model starts to add words when a text gets long."""
    out = []
    for p in passages:
        parts = [""]
        for sentence in re.split(r"(?<=[.!?…])\s+(?=[\wÀ-ÿ«\"“])", p["text"].strip()):
            # a lone "Yes." comes out silent, so short starts keep company
            if len(parts[-1]) > 24 and len(parts[-1]) + len(sentence) > limit:
                parts.append("")
            parts[-1] = f"{parts[-1]} {sentence}".strip()
        for i, text in enumerate(parts):
            piece = {**p, "text": text}
            if i + 1 < len(parts):
                piece["pause"] = 0.2
            out.append(piece)
    return out


def render(script, out, plain=False, log=log_now):
    """Returns {"seconds", "made_in", "doubtful": [passages whose words could not be confirmed],
    "segments": [{"start", "end", "host", "text"}]}; the segments become the transcript."""
    language, passages = script["language"], split_long(script["passages"])
    for p in passages:
        if p["host"] not in HOSTS or p.get("style", "neutral") not in STYLES:
            raise ValueError(f"unknown host or style: {p['host']} {p.get('style')}")
    for server in [[ZONOS_GPU, "--gpu"]] * ZONOS_GPU.exists() + [[ZONOS, "--cpu"]]:
        try:
            return render_with(server, language, passages, out, plain, log)
        except (RuntimeError, OSError) as e:
            if server[1] == "--cpu":
                raise
            log(f"  the GPU failed, going on with the CPU: {e}")


def render_with(server, language, passages, out, plain, log):
    start, pcm, rate, doubtful = time.time(), b"", 44100, []
    segments = []
    a, b = free_port(), free_port()
    with running([server[0], KIT / "z3/gguf/backbone-ptq.gguf", server[1], "--host", "127.0.0.1", "--port", a,
                  "--batch", "1", "--zac-threads", "1"],
                 a, "/v2/capabilities") as tts, \
         running([LLAMA, "-m", KIT / "asr/Qwen3-ASR-0.6B-Q8_0.gguf", "-mm", KIT / "asr/mmproj-Qwen3-ASR-0.6B-Q8_0.gguf",
                  "--host", "127.0.0.1", "--port", b, "-t", THREADS, "-np", "1", "-c", "4096"], b, "/health") as asr:
        for i, p in enumerate(passages):
            s, wav, got = speak(tts, asr, p, language, plain, log)
            if s < GOOD:
                doubtful.append({"text": p["text"], "heard": got, "score": round(s, 2), "left_out": not usable(p["text"], s, got)})
            if not usable(p["text"], s, got):
                continue
            with wave.open(io.BytesIO(wav)) as w:
                rate = w.getframerate()
                begin = len(pcm) / 2 / rate
                pcm += trim(w.readframes(w.getnframes()), rate)
                segments.append({"start": round(begin, 2), "end": round(len(pcm) / 2 / rate, 2),
                                 "host": p["host"].capitalize(), "text": p["text"]})
            turn = i + 1 < len(passages) and passages[i + 1]["host"] != p["host"]
            gap = float(p.get("pause", 0.35 if turn else 0.25)) + (0.2 if language == "fr" else 0)
            pcm += b"\0\0" * int(rate * max(0, min(gap, 3)))
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        with wave.open(f.name, "wb") as w:
            w.setparams((1, 2, rate, 0, "NONE", ""))
            w.writeframes(pcm)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", f.name, "-af", "loudnorm=I=-16:TP=-1.5",
                        "-ar", "44100", "-b:a", "96k", str(out)], check=True)
    return {"seconds": round(len(pcm) / 2 / rate, 1), "made_in": round(time.time() - start, 1), "doubtful": doubtful,
            "segments": segments}


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    script = json.loads(pathlib.Path(sys.argv[1]).read_text("utf-8"))
    print(json.dumps(render(script, sys.argv[2], "--plain" in sys.argv), ensure_ascii=False, indent=1))
