# Podcast

Makes Shoumar's podcasts and serves them to a podcast app. Runs beside `bot.py`, not inside it.

| File | Role |
|---|---|
| `feed.py` | Shows, episodes, and the web server that gives the private feeds |
| `voice.py` | Turns a list of passages into one mp3, each passage with its own delivery |
| `covers.py` | Draws a cover for shows that have none |
| `test_feed.py`, `test_voice.py` | Checks that need no model and touch no real data |
| `shoumar-podcast.service` | systemd user service of the feed server |

## Data

- `vault/podcast/shows.json`: title, language, description and topics of each show. Created from
  `DEFAULT_SHOWS` on first use; edit this copy, not the code.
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

## Voices

`voice.py` splits the work by passage: text, `style` (see `STYLES`), `pace`, `stress` (words to
emphasise) and `pause`. It speaks each passage with Zonos3-Mini on the CPU, has Qwen3-ASR listen to
the result, tries again with another seed when the words are wrong, then joins everything. Both
models run only while an episode is being made.

- The style controls exist only in Zyphra's own server, not in llama.cpp, so it is compiled from
  https://github.com/Zyphra/ZONOS3 (`servers/ggml`). Binaries and models live in
  `~/.cache/shoumar-tts` (`PODCAST_VOICES`).
- Tags such as `<laugh/>` are read aloud as words. Write reactions as words instead.
- Keep passages to one or two sentences: long ones tend to get stray words at the end.
- `paul`, `hugo` are cloned from CML-TTS recordings (CC BY 4.0), so French episodes need a credit.
