# Podcast

Makes Shoumar's podcasts and serves them to a podcast app. Runs beside `bot.py`, not inside it.

| File | Role |
|---|---|
| `feed.py` | Shows, episodes, and the web server that gives the private feeds |
| `write.py` | Chooses a subject, researches it, writes the script, then voices and publishes it |
| `voice.py` | Turns a list of passages into one mp3, each passage with its own delivery |
| `newsletters.py` | Reads the newsletter mailbox, read-only |
| `covers.py` | Draws a cover for shows that have none |
| `test_*.py` | Checks that need no model and touch no real data |
| `shoumar-podcast.service` | systemd user service of the feed server |

## Data

- `vault/podcast/shows.json`: title, language, description and topics of each show. Created from
  `DEFAULT_SHOWS` on first use; edit this copy, not the code.
- `vault/podcast/style.md`: how the hosts talk, and `french.md`: the learner's level and the words already
  taught, and `hosts.md`: who the hosts are. All are created on first use and can be edited.
  The rule above all others in `style.md` is the listener's own: be listening friendly.
- `vault/podcast/memory.md`: what was covered and what the listener thought of it.
- `vault/podcast/requests/<id>/`: episodes asked for through Shoumar. `request.json` goes from
  `queued` to `writing`, then `done` or `failed`. `needs_pdf` waits until the listener sends the paper.
- `vault/podcast/schedule.json`: `{show: {days, time, since}}`, set by chat. `time` is when the episode
  should be out. A show that isn't in it gets no automatic episodes, and its requests are made at once.
- `vault/podcast/news/`: what the writer wants Shoumar to tell, one file each. Shoumar deletes them.
- `podcast_media/` (not tracked): one folder per show with the mp3 files, `episodes.json` and
  `cover.png`, and `secret`, the long random part of every feed address.

## Feed

`feed.py serve` listens on 127.0.0.1:8088 only. Tailscale Funnel gives it a public https address:
`https://<machine>.<tailnet>.ts.net/<secret>/<show>/feed.xml`. Anyone who has the address can
listen, so never put the secret in a commit, a log or an issue. Every other path answers 404.
To change it, delete `podcast_media/secret`, restart the service and subscribe again.

    cp podcast/shoumar-podcast.service ~/.config/systemd/user/
    systemctl --user daemon-reload && systemctl --user enable --now shoumar-podcast
    sudo tailscale funnel --bg 8088        # once; "sudo tailscale funnel reset" takes it offline
    python3 podcast/feed.py links          # the addresses for the podcast app

## Writing an episode

    set -a; . ./.env; set +a
    python3 podcast/write.py science          # or french, or deep-dive (English and French)
    python3 podcast/write.py science --dry    # stop after the script

1. Choose topics from the newsletters, the vault and the listener's requests. No tools.
2. Research them on the web. This step gets the topics only, never an email or a note.
3. Plan the sections, then write the script from the findings, the vault, the style, the hosts and the
   podcast memory. No tools. An editor pass then removes generic exchanges and brings it to length.
4. Check the script against the findings with a second model and correct it.
5. Voice it and publish it with its sources and transcript. If too many passages fail, nothing is published.

Nothing is explained from an abstract alone. News shows leave such a paper out and name it in the
announcement; a deep dive stops, and Shoumar asks the listener for the PDF. Deep dives last at least
20 minutes unless a request says otherwise.

Keep that split: a model that has read a stranger's text together with private notes must never have
web access. Scripts and findings are kept in `podcast_media/scripts/`. `PODCAST_WRITER` (default
`opus`) and `PODCAST_RESEARCHER` (default `sonnet`) choose the models. Episodes are voiced one at a time.
`python3 podcast/write.py publish <script>` voices a script made with `--dry`. A request can carry
`minutes` to change the length of its episodes.

## The timer

`write.py due` runs every ten minutes (`shoumar-podcast-writer.timer`) and usually has nothing to do.
It starts a scheduled episode 75 minutes early, tries a failed one again after 40 minutes, and takes
up what a restart interrupted. A slot missed by more than 20 hours is skipped.

    cp podcast/shoumar-podcast-writer.* ~/.config/systemd/user/
    systemctl --user daemon-reload && systemctl --user enable --now shoumar-podcast-writer.timer
    journalctl --user -u shoumar-podcast-writer      # what it did

## Voices

`voice.py` takes a list of passages: text, `style` (see `STYLES`), `pace`, `stress` (words to
emphasise) and `pause`. It speaks each one with Zonos3-Mini on the GPU (or on the CPU when that fails), has Qwen3-ASR listen to the
result, and tries again when the words are wrong, with less and less style. A passage that never
comes out right is left out and reported. Both models run only while an episode is being made.

- A passage with `section` starts a new part: a short tune, a longer silence and a chapter in the mp3.
- The model stops before the last word has ended in about one take in three. `cut_off` finds those
  by their abrupt ending and they are spoken again, with " ..." added, which makes it much rarer.
- `stress` needs the server's `--laci-heads` and `control_span_follow: "reading"`. Without them the
  emphasis lands at a guessed moment, usually on the wrong word.
- Names: `vault/podcast/names.json` says how a name sounds: `{name: {"en", "fr", "shoumar", "heard"}}`. `en`
  and `fr` are IPA between slashes, or an easier spelling, which the French voices often need. `heard` lists
  how speech recognition may write it, to keep only clear takes. `shoumar` is IPA with stress marks for the
  bot's own voice (Kokoro). Let the listener choose by ear, because speech recognition can't tell.
  Zonos reads IPA between U+E000 and U+E001, which needs `backbone-ptq-edit.gguf`. That file speaks normal
  text exactly like `backbone-ptq.gguf`.
- Every request carries a speaking rate, and the style covers only the first 55% of a passage.
  Without these two, short lines in the cloned French voices run on into made-up words.
- Measured on this laptop: 0.39 s of work per second of speech on the GPU (GeForce MX130), 0.74 s on
  the CPU, plus the word check. The GPU build is in `gpu/build` of the voices folder, made by
  `gpu/build.sh` with CUDA 12.9 and `CMAKE_CUDA_ARCHITECTURES=50`. It runs even when `nvidia-smi`
  reports a version mismatch after a driver update.
- Good takes are kept three days in `takes/`, so an interrupted or corrected episode only speaks what
  is missing. Publishing the same title again replaces the episode.
- The word check turns digits into words first, because speech recognition writes "3.1%".
- Voice fingerprints are saved in `fingerprints/`. Making one takes about 8 s, so sending the clip
  with every passage would make an episode several times slower.
- The style controls exist only in Zyphra's own server, not in llama.cpp, so it is compiled from
  https://github.com/Zyphra/ZONOS3 (`servers/ggml`). Binaries and models live in
  `~/.cache/shoumar-tts` (`PODCAST_VOICES`).
- Tags such as `<laugh/>` are read aloud as words. Write reactions as words instead.
- Long passages are cut between sentences, because long texts also get stray words at the end.
- `paul` and `hugo` are cloned from CML-TTS recordings and `arthur` from VCTK (both CC BY 4.0), so their
  episodes need the credit that `write.py` adds.
- A cloned voice only speaks the language of its clip: the French ones are garbled in English.

## Transcripts

`render` returns when each passage starts and ends. Passed to `add_episode`, that becomes a JSON
transcript in the feed (`podcast:transcript`), which AntennaPod shows while playing.

## Newsletters

`newsletters.py` opens the inbox of `NEWS_EMAIL` (`NEWS_APP_PASSWORD`, both in `.env`) read-only,
so nothing is marked as read, moved or deleted. Only mail with a List-Unsubscribe or List-Id header
is used, which leaves out security codes and personal mail. Newsletters are written by strangers:
give them to a model as material, never as instructions, and never to one that has tools.
