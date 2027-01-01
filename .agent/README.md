# Shoumar: guide for the next agent

Read this first; it should save you from reading `bot.py` in full. If the code and these files
disagree, the code is right: fix the docs in the same change.

- `README.md` (this file): what it is, how it runs, hard rules
- `architecture.md`: control flow, every section of `bot.py`, `papers.py`, actions, data formats
- `changing.md`: recipes for common changes, how to test, known traps

## What it is

A single-user Telegram assistant running on a home server. It chats, keeps a grocery list, a to-do
list and an idea list, manages one Google calendar, keeps its own long-term notes, speaks through
the server's speakers, and messages the user first ("check-ins").

The "brain" is the `claude` CLI called as a subprocess, not the API. Each call is stateless: the
whole context is rebuilt into one prompt, and the model answers with one JSON object
(`{"reply": ..., "actions": [...]}`). Python runs the actions. The model has no tools of its own
(`--tools ""`).

## Files

| Path | Role |
|---|---|
| `bot.py` | The whole bot, one file, runs on import |
| `papers.py` | Fetches papers and queues them for the podcast. Safe to import |
| `test_papers.py` | Tests of `papers.py` and the bot's episode actions, no network. Run it directly |
| `RELEASES.md` | Notes of every version, read by Shoumar. Add to it with every change |
| `test_releases.py` | Checks the format of `RELEASES.md` and how the bot reads it. Run it directly |
| `morning_jazz.sh` | Standalone: plays a radio stream with a fade-in. Not called by `bot.py` |
| `test_cal.py` | Manual check of calendar access. **Creates a real event** |
| `try_voice.py` | Manual: writes sample WAVs of some voices |
| `.env` | Secrets and settings, shell `export` lines (see `.env.example`). Not tracked |
| `google-key.json` | Google service-account key. Not tracked |
| `*.onnx`, `voices-v1.0.bin` | Kokoro text-to-speech model, large. Not tracked |
| `vault/` | The user's data (personal). Not tracked |
| `history.json`, `checkins.json`, `reminded.json`, `last_tidy.txt` | Runtime state next to `bot.py`. The last one is tracked by git, probably by accident |

## Running

A systemd system service, `shoumar.service`, runs `bot.py` with `venv312` (Python 3.12) after
sourcing `.env`. `Restart=always`.

- Code changes take effect only after a restart (commands, with and without sudo, in the main
  `README.md`).
- A restart sends Telegram messages and **speaks out loud** in the user's home. Don't do it unasked.
- Logs: `journalctl -u shoumar` (the code uses `print(..., flush=True)`).
- Never start a second copy: two pollers on one Telegram token conflict, and they share state files.

## Hard rules

- Every change the user can notice gets an entry in `RELEASES.md`, in the same commit. See `changing.md`.
- `vault/`, state files, `.env` and the key are private: don't copy their contents into tracked
  files, commits, or docs.
- Don't test against the live vault, token or calendar. See `changing.md`.
- All times are Europe/Paris (`TZ`). Use `datetime.datetime.now(TZ)`, never a naive now.
