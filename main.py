import argparse
import asyncio
import importlib
import logging
import os
import sys
from collections import Counter
from pathlib import Path

import yaml
from dotenv import load_dotenv

import store
from dedupe import dedupe
from models import now
from prefilter import reject_reason
from sources._http import client

ROOT = Path(__file__).parent
DB = ROOT / "data" / "jobs.db"
OUT = ROOT / "out"
SOURCES = ["greenhouse", "lever", "ashby", "workable", "adzuna", "remotive", "remoteok", "hn"]
log = logging.getLogger("main")


def load_config(name="config.yaml") -> dict:
    cfg = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
    cfg["companies"] = yaml.safe_load((ROOT / "companies.yaml").read_text(encoding="utf-8"))
    return cfg


async def fetch_all(cfg, names=SOURCES) -> dict[str, list]:
    async with client() as c:
        mods = [importlib.import_module(f"sources.{n}") for n in names]
        results = await asyncio.gather(*(m.fetch(c, cfg) for m in mods), return_exceptions=True)
    out = {}
    for n, r in zip(names, results):
        if isinstance(r, Exception):
            log.error("source %s failed: %r", n, r)
            r = []
        log.info("%-10s fetched %d", n, len(r))
        out[n] = r
    return out


def cmd_fetch(cfg, args):
    by_src = asyncio.run(fetch_all(cfg, [args.source] if args.source else SOURCES))
    for name, jobs in by_src.items():
        print(f"\n== {name}: {len(jobs)} jobs")
        for j in jobs[: args.samples]:
            sal = f"{j.salary_min}-{j.salary_max} {j.currency}" if j.salary_max else "-"
            date = f"{j.posted_at:%Y-%m-%d}" if j.posted_at else "-"
            print(f"  [{j.id}] {j.title} | {j.company} | {j.location} | remote={j.remote} | {sal} | {date}"
                  f" | desc {len(j.description)}ch\n   {j.url}")


def ingest(db, cfg) -> dict[str, Counter]:
    """Fetch → dedupe (run + DB) → prefilter → store. Returns per-source funnel counts."""
    by_src = asyncio.run(fetch_all(cfg))
    fetched = [j for jobs in by_src.values() for j in jobs]
    new = dedupe(fetched, store.seen_ids(db))
    reasons = {j.id: reject_reason(j, cfg) for j in new}
    store.insert_jobs(db, new, reasons)
    funnel = {"fetched": Counter(j.source for j in fetched), "after dedupe": Counter(j.source for j in new),
              "after prefilter": Counter(j.source for j in new if not reasons[j.id])}
    kept = sum(funnel["after prefilter"].values())
    log.info("fetched %d → new %d → prefilter kept %d (cut %.1f%%) · rejected: %s", len(fetched), len(new), kept,
             100 - 100 * kept / max(len(new), 1), dict(Counter(r for r in reasons.values() if r)))
    return funnel


def score(db, cfg, limit=None) -> list[str]:
    from scorer import score_jobs
    jobs = store.unscored(db)
    # Re-check pending jobs so prefilter edits in config.yaml apply to jobs stored before the edit.
    if rejected := {j.id: r for j in jobs if (r := reject_reason(j, cfg))}:
        store.set_prefilter(db, rejected)
        log.info("prefilter now rejects %d pending jobs", len(rejected))
    jobs = [j for j in jobs if j.id not in rejected][:limit]
    return asyncio.run(score_jobs(db, cfg, jobs)) if jobs else []


def make_cvs(db, cfg):
    from cv import generate_cvs
    # out/ is not versioned: a CV about to be sent may exist in the DB but not on this machine
    rows = [r for i, r in enumerate(store.matches(db, cfg["threshold"]))
            if not r["cv_path"] or (i < cfg["top_n"] and not (ROOT / r["cv_path"]).exists())]
    if rows:
        asyncio.run(generate_cvs(db, cfg, rows, OUT / "cvs"))


def notify(db, cfg, dry_run: bool) -> list:
    from notify import send_telegram, telegram_chunks
    rows = store.matches(db, cfg["threshold"])[: cfg["top_n"]]
    date = f"{now():%Y-%m-%d}"
    if not rows:
        log.info("nothing new to notify")
    elif dry_run:
        print("\n---- Telegram message (dry run, not sent) ----\n" + "\n\n".join(telegram_chunks(rows, date)))
    else:
        token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
        if not (token and chat):
            log.error("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set: nothing sent")
            return []
        sent = send_telegram(rows, token, chat, date)
        store.mark_notified(db, sent)
        log.info("notified %d jobs", len(sent))
        return [r for r in rows if r["id"] in sent]
    return []


def cmd_run(cfg, args):
    from notify import write_digest
    db = store.connect(DB)
    funnel = ingest(db, cfg)
    scored = score(db, cfg, args.limit)
    make_cvs(db, cfg)
    rows = store.scored_rows(db, scored)
    write_digest(rows, OUT / "digest.md", cfg["threshold"], f"{now():%Y-%m-%d}")
    log.info("digest: %s (%d jobs)", OUT / "digest.md", len(rows))
    notified = notify(db, cfg, args.dry_run)
    scored_by = {r["id"]: r["source"] for r in rows}
    funnel["scored"] = Counter(scored_by.values())
    funnel["notified"] = Counter(r["source"] for r in notified)
    print(f"\n{'source':<11}" + "".join(f"{k:>16}" for k in funnel))
    for s in SOURCES:
        print(f"{s:<11}" + "".join(f"{funnel[k][s]:>16}" for k in funnel))


def main():
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252
        stream.reconfigure(encoding="utf-8")
    load_dotenv(ROOT / ".env", override=True)  # .env wins over variables inherited from a parent Claude session
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "fontTools"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    p = argparse.ArgumentParser(description="Personal job-matching pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="fetch sources and print samples (no DB, no LLM)")
    f.add_argument("--source", choices=SOURCES)
    f.add_argument("--samples", type=int, default=3)
    r = sub.add_parser("run", help="full pipeline: fetch, dedupe, prefilter, score, CVs, digest, notify")
    r.add_argument("--dry-run", action="store_true", help="print the Telegram message instead of sending it")
    r.add_argument("--limit", type=int, help="score at most N jobs (cheap test runs)")
    s = sub.add_parser("score", help="score stored jobs that passed the prefilter and have no score yet")
    s.add_argument("--limit", type=int)
    sub.add_parser("cv", help="generate CVs for matches that have none")
    n = sub.add_parser("notify", help="send pending matches to Telegram")
    n.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    cfg = load_config()
    if args.cmd in ("fetch", "run"):
        {"fetch": cmd_fetch, "run": cmd_run}[args.cmd](cfg, args)
        return
    db = store.connect(DB)
    if args.cmd == "score":
        score(db, cfg, args.limit)
    elif args.cmd == "cv":
        make_cvs(db, cfg)
    else:
        notify(db, cfg, args.dry_run)


if __name__ == "__main__":
    main()
