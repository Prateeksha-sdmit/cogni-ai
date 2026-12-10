# Cogni AI

**An agent-based system that discovers new AI tools, classifies the news,
ranks the tools for each student, and writes a short briefing.**

This project was built for these four objectives:

| # | Objective | Where it lives |
| --- | --- | --- |
| 1 | Structured MySQL database with AI tools, categories, source links, and update history | `schema/mysql_schema.sql`, `app/models.py` |
| 2 | LLM-based classification of AI news; new tool vs. update | `app/classify.py`, `app/ingest.py` |
| 3 | Personalized ranking by interest, recency, and novelty | `app/rank.py`, `app/briefing.py` |
| 4 | LLM-based briefing with a two-sentence summary per update | `app/briefing.py`, `app/llm.py` |

---

## 1. How it works

```
news (headline, link, date)
        │
        ▼
[classify]  LLM or rules  ──►  kind: new_tool / update / unrelated
        │                      category + tool name + confidence + reason
        ▼
[resolve]   find the tool, or create it when it is new
        │
        ▼
[store]     news_items, classifications, tool_updates, tool_sources
        │
        ▼
[rank]      interest 0.45 + recency 0.30 + novelty 0.25, for one student
        │
        ▼
[brief]     two sentences per update + a saved Markdown briefing
```

The agent runs in this order: **read → classify → resolve → store → rank →
brief**. Every step writes a row, so the result can be checked later.

### Database model (objective 1)

| Table | Holds |
| --- | --- |
| `categories` | name, slug, description, keyword list for the classifier |
| `tools` | name, category, vendor, website, description, use case, price |
| `tool_sources` | source links per tool (announcement, website) |
| `news_items` | headline, URL (unique), source, raw summary, published date |
| `classifications` | kind, category, tool, confidence, rationale, model |
| `tool_updates` | **update history**: kind, two-sentence summary, changes, date |
| `users`, `user_interests` | student and weighted category interests |
| `briefings`, `briefing_items` | saved briefing and each ranked row with its scores |

The same schema runs on MySQL and on SQLite. `schema/mysql_schema.sql` is the
reference DDL for MySQL 8.

### Classification (objective 2)

`classify(headline)` sends the headline, the category list, and the known tool
names to the LLM and asks for JSON: kind, tool name, category, confidence,
rationale. Bad or missing JSON falls back to a rule classifier:

- a known tool name in the headline means `update`,
- launch words ("launches", "introduces", "new tool") with no known tool mean
  `new_tool`,
- money and policy words ("funding", "valuation", "regulation") mean `unrelated`.

The stored `model` column says which path ran (`rules` or `llm:<model>`).

### Ranking (objective 3)

```
score = 0.45 × interest + 0.30 × recency + 0.25 × novelty

interest = weight(category) / max weight of the student
recency  = 0.5 ^ (days_old / 10)          # halves every 10 days
novelty  = 1.00 for a new tool
           0.60 for an update
           +0.15 if the tool has only one update
           +0.10 if the tool was first seen in the last 60 days
```

### Briefing (objective 4)

For each winning update the LLM writes exactly two sentences: what changed,
and why a student should care. The prompt forbids extra text, and
`two_sentences()` cuts the answer to two sentences as a guard. Without a key,
a template builds the same two sentences from the stored tool and update data.
The briefing is saved to `briefings` and shown in the browser.

### Login

Every person has an account. The site opens on a sign-in page and asks for a
login (email) and a password. The signed-in account is the student, so the page
never asks you to pick or create a student.

- New people click **Create account** and pick their topics.
- A password is stored only as a salted PBKDF2 hash, never as plain text.
- After sign-in the server sets a signed, `HttpOnly` cookie for 7 days.
- `/` and every `/api` path except `/api/meta` need the cookie. Without it you
get the sign-in page, or HTTP 401.
- The session is signed with `SECRET_KEY`, or with a random key the app saves in
`data/secret.key`.

---

## 2. Steps to run

### Step 1 — Python and packages

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Step 2 — Database

**Option A, MySQL (objective 1).** Install MySQL 8 or MariaDB, then:

```bash
mysql -u root -p < schema/mysql_schema.sql

# make an app user
mysql -u root -p -e "CREATE USER 'cogni'@'localhost' IDENTIFIED BY 'cogni_pass';
GRANT ALL PRIVILEGES ON cogni_ai.* TO 'cogni'@'localhost'; FLUSH PRIVILEGES;"

cp .env.example .env
# set DATABASE_URL in .env:
# DATABASE_URL=mysql+pymysql://cogni:cogni_pass@127.0.0.1:3306/cogni_ai?charset=utf8mb4
```

**Option B, no server.** Leave `DATABASE_URL` empty. The app uses
`data/cogni.db` (SQLite) with the same tables, so a demo runs in one command.
The page shows which backend is active.

### Step 3 — LLM key (optional but needed for objectives 2 and 4 "by LLM")

Any OpenAI-compatible endpoint works. Put these lines in `.env`:

```
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=your-key
LLM_MODEL=gpt-4o-mini
```

Without a key, the app uses the rule-based classifier and the template
summaries. Nothing crashes and no data is lost.

### Step 4 — Load the starter data

```bash
python -m app.cli seed
python -m app.cli stats
```

This creates 10 categories, 14 tools with source links, one student
(Maya Chen), and ingests 15 sample news items from `data/news.json`.
One item is a new tool (Julius AI), so the agent creates that tool.

### Step 5 — Read a briefing in the terminal

```bash
python -m app.cli brief --user-id 1
```

### Step 6 — Start the web app

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 3000
```

Open `http://localhost:3000`. The site asks for a login and a password. Use the
demo account `maya@example.edu` / `cogni1234`, or click **Create account** and
pick your own topics.

After sign-in there are three tabs:

- **Briefing** — your own ranked updates with score bars and the text.
- **News lab** — paste a headline, classify it, store it, and read the two-sentence brief.
- **Catalog** — every tool with its source link and update history.

### Step 7 — Add real news

```bash
python -m app.cli ingest --rss https://techcrunch.com/category/artificial-intelligence/feed/
```

Or post JSON to `/api/news/bulk` with `[{ "headline": "...", "url": "..." }]`.

---

## 3. API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/meta` | backend, LLM status, categories, users, counts |
| GET | `/api/tools` | tools + sources + update history |
| GET | `/api/news?limit=20` | news with its classification |
| POST | `/api/classify` | `{ "headline": "..." }` → classification only |
| POST | `/api/news` | `{ headline, url, source, raw_summary }` → full pipeline |
| POST | `/api/news/bulk` | list of news items |
| POST | `/api/auth/signup` | `{ name, email, password, interests }` → account + cookie |
| POST | `/api/auth/login` | `{ email, password }` → cookie |
| POST | `/api/auth/logout` | clear the cookie |
| GET | `/api/auth/me` | the signed-in account and its topics |
| POST | `/api/briefings` | rank + summarize + save, for the signed-in account |
| GET | `/api/stats` | row counts, kinds, which model classified |

---

## 4. Files

```
app/
  config.py     env loading, backend, LLM and session switch
  auth.py       password hash and signed session cookie
  models.py     SQLAlchemy schema (MySQL / SQLite)
  db.py         engine, sessions, create tables, seed
  llm.py        OpenAI-compatible client + offline fallback
  classify.py   objective 2: new tool vs update, category, confidence
  ingest.py     news → classification → tool → update history
  rank.py       objective 3: interest, recency, novelty
  briefing.py   objective 4: two sentences per update, saved briefing
  seed.py       starter categories, tools, sources, student, news
  main.py       FastAPI routes and JSON API
  cli.py        seed / ingest / brief / stats
data/
  news.json     sample news feed
schema/
  mysql_schema.sql   MySQL 8 DDL for objective 1
static/         login page and the three-tab page
```

---

## 5. What was checked

- `python -m app.cli seed` created 10 categories, 15 tools (14 seeded + Julius
  AI discovered from news), 15 sources, 16 news rows, 14 updates.
- The classifier gave `new_tool` to the Julius AI story, `update` to 13 known
  tool stories, and `unrelated` to the funding and policy stories.
- `python -m app.cli brief --user-id 1` ranked NotebookLM first, because Notes
  & Study is the student's top interest and its story is the newest.
- `/api/meta`, `/api/tools`, `/api/classify`, `/api/news`,
  `/api/briefings`, and `/api/stats` answered 200 on port 3000.
- The page was used in a browser: it generated a briefing and showed the
  catalog. The two-sentence guard and the score bars rendered.

- Login was checked in a browser: `/` sent a signed-out visitor to `/login`,
  the demo account signed in, the briefing was generated for that account, and
  a new account got its own ranking (Coding and Math first). A wrong password
  gave 401, a duplicate email gave 409, and `/api/news` without the cookie gave
  401.

Not checked: no MySQL server could run in this build environment (no root),
so the app ran on the SQLite fallback. The MySQL path is the same SQLAlchemy
schema plus `schema/mysql_schema.sql`; start MySQL and set `DATABASE_URL` to
use it. No LLM key was set here, so all rows in that test say
`model = "rules"`. Add `LLM_API_KEY` to see `llm:<model>`.

---

## 6. Limits and next steps

- The classification of an unknown tool relies on headline words. Add more
  news sources and a tool-name dictionary to improve it.
- Recency uses the news date. A scheduled job (`cron` + `app.cli ingest`)
  keeps the history fresh.
- Add an email digest: send the saved briefing once a week.
- Add a feedback table (save / dismiss) and fold it into the interest weight.
