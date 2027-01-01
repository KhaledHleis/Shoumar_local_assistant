# Shoumar

A personal Telegram assistant that uses the `claude` CLI, Google Calendar, and local Kokoro text-to-speech.

## Setup

1. Create a Python 3.12 venv and install dependencies:
   ```bash
   uv venv --python 3.12 venv312
   uv pip install --python venv312/bin/python -r requirements.txt
   ```
2. Download `kokoro-v1.0.onnx` and `voices-v1.0.bin` (from the kokoro-onnx releases) into this folder.
3. Install `poppler-utils` (`sudo apt install poppler-utils`), used to read PDFs.
4. Copy `.env.example` to `.env` and fill it in.
5. Put the Google service-account key in `google-key.json`.
6. Run the bot: `. ./.env && venv312/bin/python bot.py`

## Restarting

Code changes only take effect after a restart. Shoumar announces it on Telegram and out loud on the speakers.

```bash
sudo systemctl restart shoumar
```

Without sudo (the bot runs under your user, and systemd starts it again about 5 seconds after it stops):

```bash
kill "$(systemctl show -p MainPID --value shoumar)"
```

Send `/version` on Telegram to see which version is running, since when, and what is new in it.

Check that it is running, and read the logs:

```bash
systemctl status shoumar
journalctl -u shoumar -n 30
```

## Files

- `bot.py`: the bot
- `papers.py`: fetches papers you send and queues them for the podcast
- `test_papers.py`: tests for that, run with `venv312/bin/python test_papers.py`
- `RELEASES.md`: what each version brought; Shoumar reads it to say what is new
- `test_releases.py`: checks that file, run with `venv312/bin/python test_releases.py`
- `morning_jazz.sh`: plays a jazz stream with a slow fade-in
- `test_cal.py`: checks Google Calendar access
- `try_voice.py`: makes sample WAVs of a few voices
- `vault/`: notes, lists and ideas (not tracked)
- `.agent/`: guide to the project and code for AI agents
