# Changing Shoumar

## Recipes

- **New action**: write `handler(a)` (returns a line for the user, raises `ValueError` on bad
  input), add it to `HANDLERS`, describe it in `ACTIONS`. If tidy-up may use it, also add it to
  `allowed` in `tidy_up` and to `TIDY`.
- **New slash command**: an `elif` in the main loop, before the final `else`.
- **New context for the model**: add it to the prompt in `ask_claude`, and in `tidy_up` if needed.
- **Check-in behaviour**: timing and frequency are mostly prompt (`CHECKIN_RULES`); hard limits are
  `MAX_PER_DAY`, `QUIET_FROM`, `QUIET_TO`, `MAX_LATE`. If you change a limit, change the numbers
  written in the prompt too.

## Testing

`test_papers.py` and `test_podcast_chat.py` cover episode requests and the podcasts, and load `bot.py`
the way described below. `podcast/test_*.py` cover the writer. There is no other test suite, and importing `bot.py` starts the bot. To test safely:

1. In a temp folder, set dummy `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID=1`, `GOOGLE_CALENDAR_ID`, and
   `SHOUMAR_DATA` to an empty temp folder.
2. Put stub modules in `sys.modules` for `google.oauth2.service_account`,
   `googleapiclient.discovery`, `soundfile` and `kokoro_onnx`.
3. `exec` the source up to `# ---------- Start ----------`, with `__file__` set inside the temp
   folder (state files are placed next to `__file__`).
4. Replace `upcoming_events`, `send_reply` and, for logic tests, `ask_claude` in the namespace.

Prompt changes need a try with the real `claude` CLI: leave `ask_claude` in place, send a few
messages, then look at the stored state. The chat model is small, so check that it picks the right
action, not only that the reply sounds right.

## Heavy work

Use the laptop's GPU for model work whenever it can take it (GeForce MX130, 2 GB, Maxwell, so CUDA
12 and `sm_50`; no CUDA 13). Keep a CPU path, because the card is small and a driver update stops
some tools until the next restart. Measure both: the GPU is not always faster than the 8 CPU threads.

## Traps

- `ACTIONS` is not an f-string: it contains literal JSON braces, and `MINUTES_HERE` is replaced
  by hand. Keep it that way.
- The model doesn't learn that an action failed; only the user sees the `✗` line.
- `remove_item` and `forget` match substrings, so short text can remove several lines.
- `history` keeps 20 entries on disk, 8 in the chat prompt.
- All ideas are in every prompt, in full. If the list gets very long, show only titles and add an
  open action, as brain notes do.
- The calendar is the personal one only; work hours come from memory.md.
