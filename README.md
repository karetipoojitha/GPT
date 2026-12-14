# MoodGPT

An emotion-aware, ChatGPT-like chatbot. Each user message is analysed by pretrained
Hugging Face models for **sentiment** (Positive / Negative / Neutral) and **emotion**
(Happy / Sad / Angry / Frustrated / Confused / Neutral), and the result shapes the
**LLM's** reply (LangChain + Azure OpenAI or any OpenAI-compatible API). Conversations
are stored in SQLite with multiple chat sessions and per-session memory. A **mood
dashboard** shows mood patterns, and **LLM monitoring & evaluation** tracks latency,
tokens, errors, user feedback and reply quality. Each user logs in and sees only their own chats.

| Chat | Mood dashboard | LLM monitoring |
|---|---|---|
| ![Chat](docs/images/chat.png) | ![Mood dashboard](docs/images/dashboard.png) | ![LLM monitoring](docs/images/monitoring.png) |

## Contents

- [Problem statement](#problem-statement)
- [Features](#features)
- [Accounts & login](#accounts--login)
- [Technology stack](#technology-stack)
- [Architecture](#architecture)
- [Folder structure](#folder-structure)
- [Installation](#installation-windows-powershell)
- [Configuration](#configuration-backendenv)
- [Running](#running)
- [Testing](#testing)
- [API reference](#api-reference)
- [Database](#database-sqlite)
- [Monitoring & evaluation](#monitoring--evaluation)
- [Mood check-ins & support](#mood-check-ins--support)
- [Security notes](#security-notes)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Delivery phases](#delivery-phases)

## Problem statement

Traditional chatbots answer the query but ignore the emotion behind it, so replies can
mismatch the user's state. MoodGPT combines LLMs with sentiment analysis and emotion
detection to give personalised, context-aware, emotion-appropriate responses, while
keeping conversation history, visualising sentiment trends, and monitoring LLM quality.

## Features

**Chat**
- ChatGPT-style interface: multiple chats grouped by date, rename, delete, a link per chat (`#<id>`).
- Each message gets a mood badge (sentiment + emotion with confidence; "Show analysis" for the details)
  and a live mood preview while you type. A "mood journey" in the header shows how the mood changed.
- Replies **stream in word by word** as the AI writes them, like ChatGPT. The mood badge appears
  first, as soon as the message is analysed.
- Replies adapt their tone to the mood (e.g. step by step for *Frustrated*, gentle for *Sad*) and use
  the chat's last 10 messages as memory.
- Replies explain in plain words. Code is only given when you ask for it ("write a code for...",
  "give me a program..."), and is then shown formatted with a "Copy code" button.
- **Regenerate** the latest reply (↻ under it) for a different answer, or **edit** your latest message
  (✎ next to it) and resend it. The new exchange replaces the old one once it has arrived; if the AI
  fails, the old one stays. Only the latest exchange can be redone, so earlier history never changes.
  Editing the chat's first message also renames the chat, unless you renamed it yourself.
- 👍 / 👎 on every reply, with an optional comment after 👎.

**Mood check-ins & support** (see [Mood check-ins & support](#mood-check-ins--support))
- After 3 sad, angry or frustrated messages in a row, MoodGPT helps first, then gently checks in
  (marked "💙 Check-in"). At most once every 6 replies, so it never nags.
- If a message mentions suicide or self-harm, the reply responds with care and a helpline card
  appears under it, added by the app itself.

**Links: web pages, PDFs and YouTube**
- Paste a link in a message and ask about it ("explain what this contains", "summarise it", "what
  does it say about X?"). MoodGPT reads the page's text, the PDF's text, or the YouTube video's
  captions, and answers from them, saying what it based the answer on.
- While it reads, the reply shows "Reading the link…". The links read are listed under your message;
  "partly read" or "couldn't read" means only the start was read, or why it failed (hover for details).
- Follow-up questions in the same chat use the content too, without pasting the link again.
- Limits: about 12,000 characters per message (≈ a 15-minute video, or the first pages of a long
  article or PDF), at most 2 links per message. Pages that need a login, pages that only show text
  through JavaScript, scanned PDFs, and videos without captions can't be read (MoodGPT says so).
- Safety: links to private or local network addresses (your router, `localhost`...) are refused, every
  redirect is checked too, only ports 80/443, downloads stop at 5 MB and after 10 seconds. The linked
  content is marked as data for the AI, which is told never to follow instructions written in it.

**Attached files: PDF, Word, text, CSV**
- Click 📎 in the message box (or drop files on it) to attach up to 2 files: `.pdf`, `.docx`, `.txt`,
  `.md`, `.csv`, `.tsv`, `.json`, `.log`, up to 10 MB each. Each file is read straight away and shows a
  chip: ✓, "partly read" (only the start fits), or "can't be read" with the reason (hover to see it),
  e.g. a scanned PDF or an old `.doc`.
- Ask anything about it, or just send: the question defaults to "Explain what this file contains."
  Files and links in one message share the same text budget. Follow-up questions, regenerate and
  edit all keep the file.
- Word files are read with Python's own `zipfile` and XML tools (headings, lists and tables kept),
  parsed with `defusedxml` so a crafted file can't use XML tricks. No file is stored on its own: the
  text is saved with the message it was sent with.
- If the AI service still says a request is too big (HTTP 413), MoodGPT halves the attached content
  and tries once more before giving up.

**Gentle follow-up after a hard day** (on by default; switch under **Account**)
- If yesterday's messages were mostly negative (at least 2, mood score −30 or lower) and you
  haven't written anything today, MoodGPT opens a chat the next time you open it (from 6 am your
  time) with a short message that refers gently to yesterday and asks how you are now.
- It's written by the AI (one call, about 500–900 tokens) in general words: no quoting, no
  advice, and a reminder that a crisis helpline is always there if yesterday's messages mentioned
  self-harm. If the AI call fails, a plain sentence is used instead.
- It shares the daily check-in's slot, so MoodGPT never starts more than one chat a day; with a
  check-in time set, the follow-up replaces that day's greeting. Follow-ups aren't graded as
  replies on the Monitoring page.

**Important messages** (⭐ in the sidebar)
- Click the ☆ under any message, yours or MoodGPT's, to mark it as important; click again to unmark.
- The **Important** page lists every marked message from all chats, most recently marked first, with
  its chat and date. Filter by *My messages* / *MoodGPT's replies*, search them, or click
  **Open in chat** to jump to the message (it glows briefly).
- Regenerating or editing the latest exchange replaces those messages, so their stars go with them.

**Mood insights** (on the Mood dashboard)
- **Your week:** an AI-written reflection on the last 7 days of your messages (all chats): how the
  week went, what came up most, what seemed to help, and one small idea for the week ahead. It's
  written when you open the dashboard, at most once a day (one LLM call, about 1,000 tokens), and
  saved; "Write again" appears when there are new messages. Only your own newest 80 messages are
  read, shortened, and the model is told they are data, not instructions. It's a reflection, not a
  diagnosis.
- **Patterns:** mood score by day of the week and by time of day (morning 5–12, afternoon 12–17,
  evening 17–22, night 22–5, your local time), for the period you picked. Findings like
  "Mondays tend to be harder for you" are only stated when a group has at least 3 messages and
  differs clearly (25 points) from your usual mood. No AI is used for patterns.

**Voice messages**
- Click 🎤 in the message box, speak, and click ■ to stop (it stops by itself after 2 minutes;
  Cancel throws the recording away). The words appear in the box, so you can fix any mistake
  before sending; from there it's a normal message, mood analysis included.
- The browser records with its own `MediaRecorder` (no plugin); the backend sends the recording to
  `TRANSCRIBE_MODEL` (default Groq's `whisper-large-v3-turbo`, free on the Groq plan) and returns
  the text. Recordings are never stored. The language is detected automatically unless
  `TRANSCRIBE_LANGUAGE` is set.
- The browser asks for microphone permission the first time. It only allows the microphone on
  `localhost` or HTTPS sites.

**Pictures: images and PDFs without text**
- Attach a screenshot or photo (`.png`, `.jpg`, `.jpeg`, `.webp`), or a link to one, and MoodGPT
  reads the text in it and describes the rest.
- PDFs that hold only pictures of text (scans, photos, screenshots saved with "Print to PDF") are
  read the same way: the first pages (`VISION_MAX_PAGES`, default 3) are drawn as images with
  `pypdfium2` (Google's PDFium) and read one by one. PDFs with real text don't use this.
- This uses a second model, `VISION_MODEL` (default `qwen/qwen3.8-27b` on Groq), only for
  reading pictures; replies still come from the main model. Each picture is one call, about
  1,000–2,000 tokens, shown on the Monitoring page.
- Text read from pictures can contain small mistakes in names and numbers; the file's note
  says so and the reply is told to mention it when exact details matter.
- Pillow isn't needed: PNGs are written with Python's own `zlib`, and big phone photos are shrunk
  by PDFium too. Pictures over 3 MB (after shrinking) are refused.

**Daily mood check-in** (optional, under **Account**)
- Pick a time (your local time). Each day, the first time you open MoodGPT after it, a new chat
  "Daily check-in · 9 Dec" is waiting, where MoodGPT asks how your day was. If you're on the empty
  New chat screen it opens by itself; anywhere else a small notice offers to open it.
- Your answer is analysed like any message, so the mood dashboard gets a point every day.
- At most one per day. The greeting is a fixed text (no AI call, no tokens), so it isn't rated,
  regenerated or counted on the monitoring page. There's no background job: the app asks
  "is a check-in due?" when it opens, when you return to the tab, and every 5 minutes.

**Accounts** (see [Accounts & login](#accounts--login))
- Login with username and password. The first account is the admin; the admin creates the others.
- Each user sees only their own chats and mood dashboard. The admin also gets LLM monitoring
  (all users) and a Users page.

**Mood dashboard** (`#dashboard`)
- Messages analysed, mood score (−100 to +100) with the change versus the previous period,
  share of positive messages, most common emotion.
- Sentiment by day, how often each emotion appears, mood per chat. Filter by period (7/30/90 days,
  all time) and by chat. Every chart has a "Show table" view.

**LLM monitoring** (`#monitoring`, admin only)
- AI calls and error rate, response time (average and 95th percentile), tokens, user satisfaction,
  quality score, number of mood check-ins and helpline cards (counts only).
- Automatic quality checks on every reply, and an on-demand **AI evaluation** (LLM-as-a-judge)
  that scores helpfulness and tone match.
- Quality by mood, errors by type with plain-language explanations, user comments, recent replies.

## Accounts & login

| Who | Can |
|---|---|
| **Admin** (the first account) | Everything a user can, plus: LLM monitoring for all users, the **Users** page (add users, make admins, set a new password, delete a user and their chats) |
| **User** | Chat, mood dashboard and 👍/👎, for their own chats only. Change their own password under **Account** |

**First start:** the app shows "Create the admin account". Chats saved before login existed are
given to this account. After that, only the admin can create accounts (there is no public sign-up).

**How it works**
- Passwords are hashed with **scrypt** (Python standard library) with a random salt per password.
  The password itself is never stored.
- Logging in sets an **HttpOnly, SameSite=Lax cookie** holding a random 256-bit key. JavaScript
  can't read it, and other websites can't make the browser send it with their requests. The database
  stores only a SHA-256 hash of the key. Logins last `SESSION_DAYS` (7) days.
- Every API route except health, login and setup needs a valid login. Someone else's chat or
  message answers "not found" (404), so ids can't be probed.
- 5 wrong passwords for a username within 15 minutes lock it for the rest of that time. Wrong
  username and wrong password give the same message and take the same time, so usernames can't be guessed.
- Changing your password logs out your other browsers. An admin setting a new password logs that user out.

**Forgot the admin password?** On the computer running MoodGPT:
```powershell
cd backend; .\.venv\Scripts\Activate.ps1
python scripts\reset_password.py <username>
```

## Technology stack

| Layer | Technology | Why |
|---|---|---|
| Frontend | React 19 + Vite | Component-based chat UI with a fast dev server |
| Charts | Recharts | React chart components for the dashboard and monitoring pages |
| API | FastAPI + Uvicorn | Python API with automatic validation and interactive docs (`/docs`) |
| Validation | Pydantic v2 | Typed request/response schemas and settings |
| LLM orchestration | LangChain (`langchain-core` 1.1.0, `langchain-openai` 1.1.0) | Prompt templates, message history, model abstraction. Pinned: newer releases need `uuid-utils`, whose DLL Smart App Control blocks |
| LLM | Azure OpenAI, or any OpenAI-compatible API (Groq by default) | `LLM_PROVIDER` in `.env` picks it. Development uses Groq (free plan, `openai/gpt-oss-120b`) until Azure access is available |
| Sentiment | Hugging Face model, run with ONNX Runtime | `Xenova/twitter-roberta-base-sentiment-latest` (ONNX export of `cardiffnlp/twitter-roberta-base-sentiment-latest`) |
| Emotion | Hugging Face model, run with ONNX Runtime | `SamLowe/roberta-base-go_emotions-onnx` (28 GoEmotions labels → 6 MoodGPT emotions) |
| Model tooling | Transformers (tokenizers, configs) + Hugging Face Hub | Tokenise text and download models. PyTorch isn't used because Smart App Control blocks its DLLs; ONNX Runtime is Microsoft-signed |
| Database | SQLite + SQLAlchemy 2 | File-based database with no server, accessed through an ORM |
| Config | pydantic-settings + `.env` | Secrets come from the environment, never from code |
| Login | Python standard library (`hashlib.scrypt`, `secrets`, `hmac`) | Password hashing and login keys without extra packages (compiled packages like `bcrypt` may be blocked by Smart App Control) |
| Tests | pytest + FastAPI TestClient | In-memory SQLite and fake models, so tests are fast and need no network |

## Architecture

Modular and layered: each layer only talks to the one below it. An interactive walkthrough of
a message's path is in `docs/workflow.html` (open it in a browser).

```
┌──────────────────────────── React (Vite) frontend ────────────────────────────┐
│  pages/  components/  hooks/  api/client.js  ── fetch('/api/...') ──┐          │
└─────────────────────────────────────────────────────────────┼──────────────────┘
                                                              │ HTTP/JSON
┌──────────────────────────── FastAPI backend ────────────────▼──────────────────┐
│ API layer      app/api/routes/     HTTP only: validate input, call services   │
│ Schemas        app/schemas/        Pydantic request/response models            │
│ Service layer  app/services/                                                   │
│     sentiment_service ── ONNX models: sentiment + emotion (run locally)       │
│     prompts           ── mood → tone instructions for the system prompt       │
│     llm_service       ── LangChain ─► Azure OpenAI / OpenAI-compatible API    │
│     memory_service    ── last N messages of the chat as context               │
│     chat_service      ── orchestrates: mood → memory → LLM → save + log       │
│     dashboard_service ── sentiment/emotion aggregates for the dashboard       │
│     quality_checks    ── rule checks on every reply (code, cut off, empty...) │
│     evaluation_service── AI judge (LLM-as-a-judge), run on demand             │
│     monitoring_service── latency, tokens, errors, feedback, quality numbers   │
│ Data layer     app/db/ + app/models/   SQLAlchemy ORM ─► SQLite file          │
│     auth_service      ── accounts, login/logout, passwords, login lockout     │
│ Core           app/core/           settings, security (scrypt), logging       │
└────────────────────────────────────────────────────────────────────────────────┘
```

**What happens when you send a message:**
validate the text → sentiment + emotion models → load the chat's last 10 messages → build the
prompt (tone instructions for the mood + memory + message) → LLM via LangChain (timed, tokens
counted) → save the message with its mood, the reply with its metrics, a call-log row and the
automatic quality checks, all in one transaction → return the reply. If the LLM fails, nothing
is saved except an error row in the call log, so retrying is safe.

## Folder structure

```
GPT/
├── README.md
├── docs/
│   ├── workflow.html            # interactive walkthrough of a message's path
│   └── images/                  # screenshots used in this README
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app: CORS, error handlers, routers, startup
│   │   ├── core/                # config.py, security.py (passwords, tokens), logging_config.py, exceptions.py
│   │   ├── api/
│   │   │   ├── dependencies.py  # wires services into routes (Depends)
│   │   │   └── routes/          # health, auth (login + users), analysis, chat, sessions, dashboard, monitoring
│   │   ├── ml/                  # onnx_classifier.py: generic Hugging Face ONNX text classifier
│   │   ├── services/            # see the architecture diagram above
│   │   ├── db/                  # database.py, migrations.py, repositories (all SQL)
│   │   ├── models/              # chat.py, monitoring.py, user.py (users, login sessions)
│   │   └── schemas/             # Pydantic models per feature
│   ├── data/                    # SQLite file (git-ignored)
│   ├── scripts/                 # verify_setup.py (environment check), reset_password.py
│   ├── tests/                   # pytest tests
│   ├── requirements.txt
│   ├── pytest.ini
│   └── .env.example             # copy to .env
└── frontend/
    ├── src/
    │   ├── api/client.js        # every backend call
    │   ├── pages/               # full pages: Login, Dashboard, Monitoring, Important, Account, Users
    │   ├── components/          # building blocks: Sidebar, Message, Composer, MoodBadge, EmptyState,
    │   │                        # PageLayout, Insights, viz (charts), AuthGate, ErrorBoundary, Icons
    │   ├── hooks/               # useSessions, useChat, useLiveMood, useDailyCheckin, useVoiceRecorder
    │   ├── styles/              # CSS, one file per area, loaded in order from styles/index.css
    │   ├── mood.js              # emoji and tone per emotion
    │   ├── App.jsx              # page switching (#<chat id>, #dashboard, #monitoring, #users, #account)
    │   └── main.jsx
    └── vite.config.js           # dev proxy /api → localhost:8000
```

## Installation (Windows, PowerShell)

Requirements: Python **3.12**, Node.js 20+.

```powershell
# Backend
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt   # no PyTorch needed: models run on ONNX Runtime
Copy-Item .env.example .env       # then edit .env (see Configuration)
python scripts\verify_setup.py    # checks Python, the installed packages and .env

# Frontend
cd ..\frontend
npm install
```

The first backend start downloads the two models (~250 MB) into the Hugging Face cache.

## Configuration (`backend/.env`)

Every setting has a default; only the LLM key is required. `.env.example` lists them all.

| Setting | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `azure` | `azure`, or `openai_compatible` for Groq / OpenAI |
| `AZURE_OPENAI_API_KEY`, `_ENDPOINT`, `_DEPLOYMENT`, `_API_VERSION` | – | Azure OpenAI connection |
| `OPENAI_COMPATIBLE_API_KEY` | – | Key for Groq (free: https://console.groq.com/keys) or OpenAI |
| `OPENAI_COMPATIBLE_BASE_URL` / `_MODEL` | Groq / `openai/gpt-oss-120b` | Which service and model |
| `LLM_TEMPERATURE` | `0.7` | `null` for reasoning models that only accept the default |
| `LLM_MAX_TOKENS` | `2000` | Reply length limit (reasoning models need room for hidden reasoning) |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRIES` | `60` / `2` | Retries cover rate limits and server errors |
| `MEMORY_WINDOW` | `10` | Earlier messages sent to the LLM as context |
| `MAX_MESSAGE_LENGTH` | `4000` | Longest message a user can send |
| `EVALUATION_BATCH_SIZE` | `5` | Replies scored per click of "Run AI evaluation" (one LLM call each) |
| `CHECK_IN_STREAK` | `3` | Sad / angry / frustrated messages in a row before a gentle check-in |
| `CHECK_IN_COOLDOWN` | `6` | At most one check-in per this many replies |
| `DATABASE_URL` | `sqlite:///./data/moodgpt.db` | Where the database file lives |
| `LOAD_MODELS_ON_STARTUP` | `true` | Load the sentiment models when the server starts |
| `SESSION_DAYS` | `7` | How long a login lasts on a browser |
| `COOKIE_SECURE` | `false` | `true` when served over HTTPS (the login cookie is then never sent over plain HTTP) |
| `CORS_ORIGINS` | `http://localhost:5173` | Browser origins allowed to call the API |
| `LOG_LEVEL` | `INFO` | Logging detail |

Switching between Azure and Groq only needs `.env` changes and a backend restart.

## Running

Use two terminals:

```powershell
# Terminal 1: backend  → http://localhost:8000  (interactive API docs: /docs)
cd backend; .\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --port 8000

# Terminal 2: frontend → http://localhost:5173
cd frontend
npm run dev
```

Open http://localhost:5173. The first time, create the admin account. Use `python -m uvicorn` / `python -m pytest` rather than
`uvicorn` / `pytest`: Smart App Control blocks the `.exe` launchers pip creates.

## Testing

```powershell
cd backend; .\.venv\Scripts\Activate.ps1
python -m pytest -m "not integration and not live_llm"   # fast: fake models, ~10 s
python -m pytest -m integration                          # real sentiment/emotion models
python -m pytest -m live_llm                             # one real LLM call (needs .env)
python -m pytest                                         # everything
```

173 tests: 164 fast, 8 with the real models, 1 live LLM test. Feature tests run as a logged-in
admin automatically (fixture `logged_in` in `conftest.py`); `test_auth.py` logs in for real with cookies. Tests use an in-memory SQLite
database and fake LLMs, so they never touch `data/moodgpt.db` or spend API quota (except
`live_llm`). What they cover:

| File | Covers |
|---|---|
| `test_phase1.py` | API boots, health (incl. database problems), secrets never exposed or logged |
| `test_sentiment_service.py`, `test_analysis_api.py`, `test_models_integration.py` | Emotion grouping, `/api/analyze`, real model predictions |
| `test_llm_service.py`, `test_chat_api.py`, `test_llm_live.py` | Prompts per mood, memory window, LLM error mapping, one live call |
| `test_repository_memory.py`, `test_sessions_api.py` | Sessions, messages, memory, validation |
| `test_dashboard_api.py` | Counts, mood score, periods, time zones, filters |
| `test_monitoring.py` | Call log, quality checks, feedback, AI judge, monitoring numbers, backfill |
| `test_auth.py` | Setup, login/logout, lockout, expired logins, admin-only pages, users can't see each other's chats or replies, account management, password change |
| `test_support.py` | Crisis phrases (and everyday phrases that aren't), low-mood streaks, cooldown, the support prompt, chat flow, `/api/reply`, monitoring counts, adding the new column to an old database |
| `test_hardening.py` | Races and edge cases: simultaneous feedback, chat deleted mid-reply, long history, odd ids, extreme time zones, log redaction |

Frontend: `npm run build` checks that it compiles.

## API reference

Interactive docs with request examples: http://localhost:8000/docs. Every route needs a login
cookie except `health`, `auth/status`, `auth/setup` and `auth/login`. 🔒 = admin only.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status (`ok`/`degraded`), config flags, `models_loaded`, `database_ok` |
| GET | `/api/auth/status` | `{"setup_needed": bool, "user": {...} \| null}` |
| POST | `/api/auth/setup` | Create the first (admin) account: `{"username", "password"}`; logs in |
| POST | `/api/auth/login` | `{"username", "password"}` → sets the login cookie |
| POST | `/api/auth/logout` | End this browser's login |
| PUT | `/api/auth/password` | `{"current_password", "new_password"}` change your own password |
| GET 🔒 | `/api/users` | All accounts with their number of chats |
| POST 🔒 | `/api/users` | `{"username", "password", "is_admin"}` create an account |
| PUT 🔒 | `/api/users/{id}/password` | `{"new_password"}` set someone's password (logs them out) |
| DELETE 🔒 | `/api/users/{id}` | Delete an account and its chats |
| POST | `/api/analyze` | `{"text": "..."}` → sentiment + emotion with scores |
| POST | `/api/sessions` | Create a chat (optional `{"title": "..."}`) |
| GET | `/api/sessions` | List chats, most recent first, with message counts |
| GET | `/api/sessions/{id}` | One chat with all its messages (mood on user messages, metrics and `rating` on replies) |
| PATCH | `/api/sessions/{id}` | Rename: `{"title": "..."}` |
| DELETE | `/api/sessions/{id}` | Delete a chat and its messages (the call log is kept) |
| POST | `/api/sessions/{id}/messages` | `{"message": "..."}` → mood analysis + mood-aware reply, both saved |
| POST | `/api/sessions/{id}/messages/stream` | Same body and result, streamed as Server-Sent Events: `mood`, then many `token` (`{"text"}`), then `done` (same data as above) or `error` (`{"detail", "status"}`). The chat UI uses this one |
| POST | `/api/sessions/{id}/messages/{reply_id}/redo/stream` | `{}` regenerates the latest reply; `{"message": "..."}` edits the latest message and resends it. Streamed like the endpoint above. 409 if `reply_id` isn't the chat's latest reply |
| POST | `/api/files/read?filename=report.pdf` | Body: the file's raw bytes. Returns its text: `{name, kind, title, text, truncated, note, ok}`. Send that back in `files` with `/messages/stream` (`{"message": "...", "files": [...]}`, at most 2) |
| GET / POST | `/api/insights/week?tz_offset=-330` | The latest weekly reflection and whether a new one can be written; POST writes today's (one LLM call) |
| POST | `/api/voice/transcribe` | Body: the recording's raw bytes, `Content-Type` its type (e.g. `audio/webm`). Returns `{text, language, duration}` |
| GET / PUT | `/api/checkin/settings` | Your daily check-in time: `{"time": "21:00"}`, or `{"time": null}` for off |
| POST | `/api/checkin/today?tz_offset=-330` | Creates today's check-in chat if it's due; returns `{"session": ...}` or `{"session": null}`. `tz_offset` is the browser's `getTimezoneOffset()` |
| PUT | `/api/messages/{id}/important` | `{"important": true \| false}` mark or unmark any of your messages |
| GET | `/api/important` | All your marked messages, most recently marked first, with their chat's title |
| PUT | `/api/messages/{id}/feedback` | `{"rating": 1 \| -1, "comment": "..."}` 👍/👎 on a reply |
| DELETE | `/api/messages/{id}/feedback` | Remove the 👍/👎 |
| GET | `/api/dashboard?days=30&session_id=&tz_offset=-330` | Mood dashboard numbers. `days=0` = all time; `tz_offset` = the browser's `getTimezoneOffset()` |
| GET 🔒 | `/api/monitoring?days=7&tz_offset=-330` | Monitoring numbers: calls, errors, latency (avg/p50/p95), tokens, feedback, quality, per day, per mood, recent replies |
| POST 🔒 | `/api/monitoring/evaluate?limit=5` | AI judge scores the newest unscored replies (helpfulness, tone match, 1–5) |
| POST | `/api/reply` | Stateless reply (nothing saved): `{"message": "...", "history": [{"role": "user"\|"assistant", "content": "..."}]}` |

**Errors** always come back as `{"detail": "..."}` with a message that is safe to show:
`401` not logged in, `403` admin only, `409` username taken / already set up,
`422` invalid input, `404` chat or message not found, `400` feedback on a user message,
`429` LLM rate limit, `502`/`504` LLM service problems, `503` models or LLM not ready,
`500` anything unexpected (details only in the server log).

Example response from `/api/analyze`:
```json
{
  "sentiment": "Negative", "sentiment_confidence": 0.95,
  "sentiment_scores": {"Negative": 0.95, "Neutral": 0.04, "Positive": 0.01},
  "emotion": "Frustrated", "emotion_confidence": 0.68,
  "emotion_scores": {"Happy": 0.01, "Sad": 0.21, "Angry": 0.19, "Frustrated": 0.68, "Confused": 0.02, "Neutral": 0.03},
  "top_raw_emotions": [{"label": "annoyance", "score": 0.68}, {"label": "disappointment", "score": 0.21}, {"label": "anger", "score": 0.19}]
}
```

## Database (SQLite)

File: `backend/data/moodgpt.db`, created automatically at startup. New tables are added
automatically too, and `app/db/migrations.py` adds new columns to existing tables
(e.g. `chat_sessions.user_id`, `messages.support_type`); existing data is never lost.

| Table | Columns |
|---|---|
| `users` | `id`, `username` (unique, lowercase), `password_hash` (scrypt), `is_admin`, `created_at`, `last_login_at` |
| `auth_sessions` | `id`, `token_hash` (SHA-256 of the cookie key), `user_id` → users (cascade), `created_at`, `expires_at` |
| `chat_sessions` | `id` (UUID), `user_id` → users (the owner), `title`, `created_at`, `updated_at` |
| `messages` | `id`, `session_id` → chat_sessions (cascade delete), `role`, `content`, `created_at`; mood on user messages: `sentiment`, `emotion`, confidences, scores; LLM metrics on replies: `latency_ms`, tokens, `model`, `support_type` (`check_in` / `crisis` / empty) |
| `llm_calls` | One row per LLM call, ok or error: `kind` (chat/judge), `status`, `session_id`, `message_id` (cleared if the reply is deleted; the log is kept), `emotion`, `latency_ms`, tokens, `finish_reason`, `error_type`, `http_status` |
| `feedback` | `message_id` (one per reply), `rating` (+1/−1), `comment` |
| `evaluations` | `message_id` (one per reply), `checks` (JSON pass/fail), `auto_score`; AI judge: `helpfulness`, `tone_match` (1–5), `judge_reason`, `judged_at` |

Timestamps are stored in UTC. To start fresh, stop the backend and delete the `data/moodgpt.db*` files.

## Monitoring & evaluation

| Measure | How it's calculated |
|---|---|
| Response time | From sending the request to the LLM until the reply arrives. p95 = 95% of replies were faster |
| Error rate | Failed chat calls ÷ all chat calls. Errors are grouped by type (rate limit, timeout, bad key...) |
| Tokens | Prompt + completion tokens reported by the LLM. AI-judge tokens are counted separately |
| Satisfaction | 👍 ÷ (👍 + 👎) |
| Quality score | Share of automatic checks passed: has a real answer, not cut off, no code unless the user asked for it, doesn't mention the mood analysis |
| AI evaluation | The same LLM grades a reply 1–5 for helpfulness and tone match, given the user's message and mood. On demand, because each score is an extra LLM call. A reply whose grade can't be read is marked and not retried. Treat the scores as a trend: a judge can be wrong |
| Mood score (dashboard) | (positive − negative) ÷ all messages, shown from −100 to +100 |

## Mood check-ins & support

The sentiment models judge one message at a time; `app/services/support_service.py` looks at the
last few messages of the chat before each reply:

| Situation | What happens |
|---|---|
| The message mentions suicide or self-harm | The LLM is told to respond with warmth, take it seriously and encourage reaching out. The app shows a **helpline card** under the reply: Tele-MANAS 14416 / 1-800-891-4416 (India, free, 24/7), emergency 112, and findahelpline.com for other countries. Checked first, whatever the detected mood |
| `CHECK_IN_STREAK` (3) low messages in a row (Sad, Angry, Frustrated, or negative; *Confused* doesn't count) | The reply answers the question first, then adds one or two gentle sentences acknowledging it and offering a small idea, such as a short break |
| A check-in in the last `CHECK_IN_COOLDOWN` (6) replies | No new check-in |

- Crisis detection is a simple phrase list on purpose: fast, predictable, and it works even if the
  models get the mood wrong. Showing a helpline by mistake costs little; missing one costs a lot.
- The stateless `POST /api/reply` has no saved history, so it only does the crisis check
  (`support_type` in its response).
- The admin's monitoring page shows only how many check-ins and helpline cards there were, not
  which chats they were in.
- Helpline numbers live in `frontend/src/components/Message.jsx` (`HELPLINES`). Check them now
  and then, because numbers change.
- MoodGPT is not a therapist or an emergency service, and the phrase list can miss things.

## Security notes

- Login: scrypt password hashes, HttpOnly SameSite cookies, only token hashes stored, login
  lockout, per-user data isolation (see [Accounts & login](#accounts--login)).
- Secrets live only in `backend/.env`, which git ignores. `.env.example` holds placeholders.
- API keys are stored as `SecretStr`, which prints as `**********`.
- A logging filter masks keys, tokens and the configured key values in log messages and tracebacks.
- Conversation text is never logged, only metrics. LLM errors are logged by type only.
- Unhandled errors return a generic `500`. Details go to the server log only.
- The frontend never sees API keys; it only calls the FastAPI backend. Replies are rendered with
  react-markdown, which never inserts raw HTML, so a reply can't inject scripts.
- Input is validated at the API (message length, ratings, ids, query ranges), and ids are
  URL-encoded by the frontend.

## Troubleshooting

| Problem | Fix |
|---|---|
| Forgot your password | Ask the admin to set a new one on the Users page. Admin: run `python scripts\reset_password.py <username>` in `backend` |
| "Too many wrong passwords" | Wait 15 minutes, or restart the backend (the lockout is kept in memory) |
| Logged out unexpectedly | Logins last `SESSION_DAYS` days; changing a password also logs out your other browsers |
| "The LLM isn't configured" banner | Fill in the key for your `LLM_PROVIDER` in `backend/.env` and restart the backend |
| "Backend unreachable" banner | Start the backend (Terminal 1) and check http://localhost:8000/api/health |
| `uvicorn` / `pytest` blocked by Windows | Smart App Control blocks pip's `.exe` launchers: use `python -m uvicorn` and `python -m pytest` |
| "Sentiment models are not available yet" (503) | Wait for the first download to finish (see the backend log). Without internet, the models can't download |
| "The AI service is busy (rate limit reached)" | Groq's free plan limits requests per minute and per day. Wait and retry, or lower `EVALUATION_BATCH_SIZE` |
| Replies cut off ("Cut off" on the monitoring page) | Raise `LLM_MAX_TOKENS`: reasoning models spend part of it on hidden reasoning |
| `/api/health` says `degraded` | The database file can't be read: check that `backend/data/` exists and isn't locked by another program |
| Page shows "Something went wrong" | Click Reload. Details are in the browser console (F12) |

## Known limitations

- **Reading links.** A website's address is checked before it's opened, but a site that changes its
  address between that check and the download ("DNS rebinding") could in theory slip past; fine on a
  personal computer, worth a proper outbound proxy before running MoodGPT for others. YouTube captions
  come through an unofficial route that YouTube sometimes changes; if they stop loading, update the
  `youtube-transcript-api` package.
- **Closing the page mid-reply.** If the page is closed or reloaded while a reply is still
  streaming, the backend stops writing it and nothing from that exchange is saved, so send the
  message again. Switching to another chat is fine: the reply finishes and is saved in its own chat.
- **No email.** There's no self sign-up or "forgot password" email: the admin creates accounts
  and resets passwords. The login lockout is kept in memory, so it resets when the backend restarts.
- **HTTPS.** Locally the app runs on plain HTTP. Before putting it on a network, serve it over
  HTTPS and set `COOKIE_SECURE=true`.
- **Daylight-saving time.** The dashboard and monitoring pages use the browser's current
  time-zone offset for the whole period. In a long period that crosses a daylight-saving change
  (not used in India), messages within an hour of midnight can land on the neighbouring day.
  A full fix needs the `tzdata` package on Windows.
- **Emotion model language.** The models were trained on English text; other languages get
  less reliable moods.
- **Crisis detection** is an English phrase list. It can miss indirect wording and other
  languages, and sometimes shows the card when it isn't needed.
- **AI evaluation** uses the same model that wrote the replies, so it can be lenient on its own
  mistakes.
- **Frontend tests.** There are no automated browser tests yet; the frontend is checked by
  building it and by hand. The linter (oxlint) can't run on this machine.

## Delivery phases

| Phase | Scope | Status |
|---|---|---|
| 1 | Architecture, tech setup, folder structure, installation | ✅ |
| 2 | Sentiment + emotion detection service (Hugging Face) + API endpoint | ✅ |
| 3 | LLM service: LangChain + Azure OpenAI, emotion-aware prompts | ✅ |
| 4 | SQLite persistence, multiple chat sessions, conversation memory, chat API | ✅ |
| 5 | React chat UI (sessions sidebar, messages, mood badges) | ✅ |
| 6 | Mood analytics dashboard (API aggregates + charts) | ✅ |
| 7 | LLM monitoring & evaluation (latency, tokens, errors, feedback, quality scoring) | ✅ |
| 8 | Hardening: edge cases, tests, final documentation | ✅ |
| + | Accounts & login: admin-created users, per-user chats, admin-only monitoring | ✅ |
| + | Mood check-ins & support: gentle check-ins after a low streak, helpline card for crisis messages | ✅ |
