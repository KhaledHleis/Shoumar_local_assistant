# Shoumar

A personal Telegram assistant that uses the `claude` CLI, Google Calendar, and local Kokoro text-to-speech.

## Setup

1. Create a Python 3.12 venv and install dependencies:
   ```bash
   uv venv --python 3.12 venv312
   uv pip install --python venv312/bin/python -r requirements.txt
   ```
2. Download `kokoro-v1.0.onnx` and `voices-v1.0.bin` (from the kokoro-onnx releases) into this folder.
3. Copy `.env.example` to `.env` and fill it in.
4. Put the Google service-account key in `google-key.json`.
5. Run the bot: `. ./.env && venv312/bin/python bot.py`

## Files

- `bot.py`: the bot
- `morning_jazz.sh`: plays a jazz stream with a slow fade-in
- `test_cal.py`: checks Google Calendar access
- `try_voice.py`: makes sample WAVs of a few voices
- `vault/`: notes and lists (not tracked)
