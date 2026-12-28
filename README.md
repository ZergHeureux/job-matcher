# job-matcher

A small pipeline that reads public job boards, scores each offer against my profile with Claude, and drafts a tailored
CV for the good ones. It never applies for me: I read, decide and send.

I built it for my own job search, with Claude Code. The profile and CV in this repo are fictional.

```
8 sources → dedupe → keyword filter (no AI) → Claude score → tailored CV → digest.md / Telegram
```

## How it works

1. **Fetch.** Public APIs only, no scraping: Greenhouse, Lever, Ashby and Workable boards of the companies in
   `companies.yaml`, plus Adzuna, Remotive, Remote OK and Hacker News "Who is hiring". If one source fails, the rest go on.
2. **Dedupe.** The same company, title and location is one job. A job already in the database is never scored twice.
3. **Filter.** Regexes on title, location, description and salary remove most offers before any Claude call.
   With this repo's example config, one run on 28 December 2026 went from 4,077 offers to 70.
4. **Score.** Claude returns a validated JSON object: score, seniority, location and salary fit, red flags, one-sentence reason.
5. **CV.** For jobs above the threshold, Claude rewrites the master CV for the offer and renders a PDF.

## Choices

- **Rules first, model second.** Most offers are obvious misfits, and a regex is free. Claude only sees what is left.
- **The CV must stay true.** Claude may only use the master CV and the profile. It returns two lists with each CV: what it
  added from the profile, to check, and what the job asks for that I don't have. The rules live in the prompt, so they
  reduce invented content but can't rule it out: read every CV before sending it.
- **No tools for the model.** Job offers are untrusted text. Each call is a separate `claude -p` process with no tools, in an
  empty folder, and its answer must match a schema.
- **Personal files stay out of Git.** `config.yaml`, `cv/master.md`, `.env`, `data/` and `out/` are ignored.

## Setup

Needs Python 3.12, Node.js and a Claude Pro or Max plan.

```
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # Windows: .venv\Scripts\pip
npm install -g @anthropic-ai/claude-code
cp config.example.yaml config.yaml
cp cv/master.example.md cv/master.md
cp .env.example .env
```

1. Run `claude setup-token` and paste the token in `.env`. Calls count against your plan, not the API.
2. Describe yourself in `config.yaml` and `cv/master.md`.
3. Optional, in `.env`: a free [Adzuna](https://developer.adzuna.com) key, and a Telegram bot token and chat id.

## Use

Run these with the Python of the virtual environment.

| Command | Does |
|---|---|
| `python main.py fetch --source greenhouse` | print a few offers from one source; no Claude call |
| `python main.py run --dry-run --limit 10` | full pipeline on 10 offers; prints the Telegram message instead of sending it |
| `python main.py run` | full pipeline; results in `out/digest.md` and `out/cvs/` |
| `python main.py score`, `cv`, `notify` | one stage, on what is already in the database |
| `python cv.py` | render `cv/master.md` as a PDF |
| `python -m pytest` | tests: dedupe, filter, CV rendering |

## Limits

- Telegram and Adzuna are written but not yet tested against the live services.
- Scores are a model's opinion. They are good for sorting, not for deciding, and changing the profile changes them a lot.
- Hacker News posts are parsed from their first line only.
