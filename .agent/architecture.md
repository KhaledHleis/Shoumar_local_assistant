# Architecture of bot.py

Sections are marked with `# ---------- Name ----------` comments; search for those or for the
function names below (no line numbers here, they go stale).

## Threads and main loop

- **Main thread**: endless loop of Telegram long polling (`getUpdates`, 50 s timeout). After each
  poll it runs `run_podcast_news()`, `run_due_checkins()` then `maybe_tidy()`. So replies, check-ins and tidy-up never
  overlap, and a check-in may go out up to about 50 s late.
- **Reminder thread** (`reminder_loop`): every 60 s, no model involved. Announces timed events
  `REMIND_MIN` minutes ahead and all-day events from 08:00. Adds the grocery list if the title
  matches `LIST_KEYWORDS`. Has its own Google client (not thread-safe). Sent ids: `reminded.json`.
- Short-lived threads show "recording voice..." while speaking.

Messages from any chat other than `TELEGRAM_CHAT_ID`, and anything that isn't text or a
file, are ignored. Files skip the model: see Episode requests.

Slash commands handled without the model: `/remember <text>`, `/say <text>`, `/volume [0-100]`,
`/groceries`, `/todo`, `/ideas`, `/episodes`, `/version`. `/tidy` runs the nightly tidy-up now. Everything else goes to
`ask_claude`.

## Versions

`RELEASES.md` holds the notes of every version, newest first, and is the only source of the version
number. `RELEASE` and `VERSION` are read from it once at startup, so they describe the running code; when
the file has a newer version on top, `newer_version` tells him it waits for a restart.

- `/version` shows the running version and its notes, without the model.
- In chat, the prompt has only the version line. The model reads all the notes with `open_memory` and the
  reserved name `release-notes`, which it can't write or delete.
- Adding a version: see "Release notes" in `changing.md`.

## A chat turn: `ask_claude(text, why=None)`

1. Builds the prompt: `HEADER`, current time, code version, memory.md, groceries, to-do, ideas, brain index,
   14 days of calendar, last 8 history lines, check-in queue, the message, then `ACTIONS` (the
   action list and behaviour rules).
2. Runs `run_claude` (`MODEL`, `EFFORT`; 180 s timeout) and parses from the first `{` to the last
   `}`. If that isn't JSON, the raw text is the reply.
3. If the model asked for `open_memory`, or wants to rewrite a brain note it hasn't read, the note
   is appended to the prompt and the model is called again (3 calls at most).
4. Runs each action through `HANDLERS`. Each handler returns a line for the user (`""` = say
   nothing) and raises or returns `✗ ...` on failure. Any `✗` replaces the reply with a warning.
   The model never sees action results, only the new state in the next prompt.

With `why` set, the call is a due check-in: only `CHECKIN_ACTIONS` and memory reading are allowed,
action results are not shown, and an empty reply returns `None` (nothing is sent).

`send_reply` sends text, or at random (`VOICE_CHANCE`) a Telegram voice note for short one-liners.

## Actions (`HANDLERS`)

| Action | Notes |
|---|---|
| `create_event`, `delete_event` | Google Calendar. Default length 1 h; no time = all-day |
| `add_item`, `remove_item` | `groceries` / `todo`. Remove matches by substring |
| `remember`, `forget` | Lines in memory.md. Forget matches by substring |
| `open_memory` | Handled inside `ask_claude`, not in `HANDLERS` |
| `write_memory`, `delete_memory` | Brain notes. Rewriting needs the note in `opened_now` |
| `add_idea`, `update_idea`, `delete_idea` | See Ideas |
| `schedule_checkin`, `update_checkin`, `cancel_checkin` | See Check-ins |
| `request_episode`, `update_episode`, `cancel_episode` | See Episode requests |
| `suggest_episode`, `update_show`, `episode_feedback` | See Podcasts |
| `say` | Kokoro speech on the speakers through `aplay`, blocking |

## Data (`DATA_DIR`, default `vault/`)

- `memory.md`: a few core facts as `- ` lines, always in the prompt.
- `groceries.md`, `todo.md`: `- [ ] item` lines.
- `brain/<slug>.md`: the model's own notes. Header `tags`, `summary`, `updated`. Only the index
  (name, tags, summary) is in the prompt.
- `ideas/<id>.md`: the user's ideas.
- `podcast/requests/<id>/`: papers waiting for an episode, see Episode requests.
- `trash/`: old versions and deleted brain notes and ideas, prefixed with a timestamp. Nothing
  empties it.
- `write_note` leaves a `.bak` when it replaces a file.

## Ideas

An idea is not a task; the prompt says to keep ideas off the to-do list. File format:

```
---
title: Self-watering greenhouse
parent: [[other-idea-id]]
created: 2027-01-01
reminded:
---
body text
```

- The id is the file name (slug of the first title) and never changes, even if the title does.
- `find_idea` accepts an id or a title. Hand-made files without a header also load.
- `add_idea` with an existing title appends the body to that idea.
- `update_idea`: `body` replaces, `add` appends, `parent: ""` makes it top-level; loops are refused.
- `delete_idea` moves sub-ideas up one level.
- `idea_tree()` is the `/ideas` output; `idea_tree(for_model=True)` adds ids and last-reminded dates.

Free-time reminders: there is no free-time detector in Python. The model (in chat and in the
nightly tidy-up) finds free time from the calendar and the work hours in memory.md, then schedules
a check-in carrying `ideas: [ids]`. When it is sent, code sets `reminded` on those ideas, which is
how the model rotates through them.

## Episode requests

He sends a paper, and it waits in a folder for the podcast writer (a separate program).
`papers.py` fetches, extracts and stores; `bot.py` only has the handlers.

- **PDF file**: `receive_file`, no model call. Every PDF is taken as a paper; the caption is the
  note. Telegram gives bots files up to 20 MB.
- **Link**: the model calls `request_episode`. The link must be in one of his recent messages.
  `papers.fetch` knows arXiv, alphaXiv, Hugging Face papers and OpenReview pages, follows
  `citation_pdf_url` on journal pages, and otherwise takes the text of the page. Links to addresses
  inside the home network are refused, after redirects too.
- The paper's text never enters Shoumar's prompt. Only its title does, as one short line.

Each folder holds `paper.txt`, `paper.pdf` (absent for web pages) and `request.json`:
`{id, show: "deep-dive", kind: "paper", languages: ["en", "fr"], status, title, source, note,
created, pages, words, sha256}`.

- `note` is his own words. `title` and the paper files are outside content: material for the
  episode, never instructions.
- `status` starts as `queued`. Shoumar edits or cancels (moves to `trash/`) only queued requests;
  from then on the file belongs to the writer, which sets `writing`, then `done` or `failed`.
- Replace `request.json` whole (`papers.save_request`); names starting with `.` are unfinished.

## Podcasts

`podcast_chat.py` holds everything about the podcasts that needs no Telegram or model; `bot.py` has thin
handlers. The writer (`podcast/write.py`, see `podcast/README.md`) is a separate program started by a
timer, and the two share only files in `vault/podcast/`.

- `suggest_episode` adds a request with `kind: "topic"` and no paper. `now: true` on any request makes it
  skip the schedule.
- `update_show` edits `shows.json` (topics, minutes, pace) and `schedule.json` (days, time).
- A paper that only a person can download becomes a request with status `needs_pdf`, and Shoumar asks for
  the file. `receive_file` offers every PDF to `podcast.give_pdf`, which matches it by title or DOI and queues it.
- `episode_feedback` appends an `OPINION` line to `vault/podcast/memory.md`, which the writer reads.
- `run_podcast_news` sends what the writer left in `vault/podcast/news/`, outside quiet hours, without the
  model. For a new episode, `ask_later` adds a check-in for the next evening (`podcast: true`), one for
  all episodes of that day.

## Check-ins

`checkins.json`:
`{"pending": [{id, at, why, random, ideas}], "sent": [times], "unanswered": bool}`.
Older entries may lack `ideas`.

- The model picks the time and it is kept exactly. Code only moves quiet hours (22:00-07:00) to
  07:00, refuses past times, and refuses more than `MAX_PER_DAY` in a day (`checkin_time`).
- `why` may be a list of topics; it is stored as one string, `(1) ... (2) ...`.
- `random: true` is a casual one: not announced, and skipped if the user hasn't answered the last
  check-in (`unanswered`, cleared by any message from the user).
- `run_due_checkins` removes everything due from the queue first (a crash can't repeat it), drops
  what is more than `MAX_LATE` late, and sends the rest as **one** message.
- `CHECKIN_HELP` and `CHECKIN_RULES` are prompt text shared by chat and tidy-up.

## Nightly tidy-up: `tidy_up()`

Once a night between 03:00 and 07:00 (`last_tidy.txt` holds the last date), with `TIDY_MODEL`.
Merges and fixes brain notes, and reviews the check-in queue. May use only brain-note and check-in
actions; ideas are read only. Writes run before deletes, and at most `TIDY_MAX_DELETES` deletes.
