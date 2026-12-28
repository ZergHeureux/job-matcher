import json
import sqlite3
from pathlib import Path

from models import Job, JobScore, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, title TEXT, company TEXT, location TEXT, remote INTEGER,
  salary_min REAL, salary_max REAL, currency TEXT, description TEXT, url TEXT, source TEXT,
  posted_at TEXT, fetched_at TEXT, first_seen TEXT,
  prefilter TEXT,              -- NULL = passed, else rejection reason
  notified INTEGER DEFAULT 0, cv_path TEXT,
  cv_added TEXT, cv_missing TEXT  -- JSON lists from the CV builder
);
CREATE TABLE IF NOT EXISTS scores (
  job_id TEXT PRIMARY KEY REFERENCES jobs(id), score INTEGER, seniority_match TEXT, role_type TEXT,
  location_fit TEXT, salary_fit TEXT, visa_or_relocation_support INTEGER, red_flags TEXT, why TEXT,
  model TEXT, scored_at TEXT
);
"""
JOB_COLS = list(Job.model_fields)


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    # Rows written on Windows before cv_path was stored with "/": unreadable on the Linux runner.
    db.execute("UPDATE jobs SET cv_path = replace(cv_path, '\\', '/') WHERE instr(cv_path, '\\')")
    db.commit()
    return db


def seen_ids(db) -> set[str]:
    return {r[0] for r in db.execute("SELECT id FROM jobs")}


def insert_jobs(db, jobs: list[Job], reasons: dict[str, str | None]):
    rows = []
    for j in jobs:
        d = j.model_dump(mode="json")
        if reasons.get(j.id):
            d["description"] = ""  # rejected jobs only need their id; keeps the DB small
        rows.append([d[c] for c in JOB_COLS] + [now().isoformat(), reasons.get(j.id)])
    db.executemany(f"INSERT OR IGNORE INTO jobs ({','.join(JOB_COLS)}, first_seen, prefilter) "
                   f"VALUES ({','.join('?' * (len(JOB_COLS) + 2))})", rows)
    db.commit()


def _job(r) -> Job:
    return Job(**{c: r[c] for c in JOB_COLS})


def unscored(db) -> list[Job]:
    return [_job(r) for r in db.execute(
        "SELECT * FROM jobs WHERE prefilter IS NULL AND id NOT IN (SELECT job_id FROM scores)")]


def set_prefilter(db, reasons: dict[str, str]):
    db.executemany("UPDATE jobs SET prefilter = ? WHERE id = ?", [[r, i] for i, r in reasons.items()])
    db.commit()


def save_score(db, job_id: str, s: JobScore, model: str):
    d = s.model_dump()
    d["red_flags"] = json.dumps(d["red_flags"])
    db.execute("INSERT OR REPLACE INTO scores VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               [job_id, *d.values(), model, now().isoformat()])
    db.commit()


def matches(db, threshold: int, only_new: bool = True) -> list[sqlite3.Row]:
    q = "SELECT j.*, s.* FROM jobs j JOIN scores s ON s.job_id = j.id WHERE s.score >= ?"
    return db.execute(q + (" AND j.notified = 0" if only_new else "") + " ORDER BY s.score DESC", [threshold]).fetchall()


def scored_rows(db, ids: list[str]) -> list[sqlite3.Row]:
    q = f"SELECT j.*, s.* FROM jobs j JOIN scores s ON s.job_id = j.id WHERE j.id IN ({','.join('?' * len(ids))})"
    return db.execute(q + " ORDER BY s.score DESC", ids).fetchall()


def get_job(db, job_id: str) -> Job:
    return _job(db.execute("SELECT * FROM jobs WHERE id = ?", [job_id]).fetchone())


def set_cv(db, job_id: str, path: str, added: list[str], missing: list[str]):
    db.execute("UPDATE jobs SET cv_path = ?, cv_added = ?, cv_missing = ? WHERE id = ?",
               [path, json.dumps(added), json.dumps(missing), job_id])
    db.commit()


def mark_notified(db, ids: list[str]):
    db.executemany("UPDATE jobs SET notified = 1 WHERE id = ?", [[i] for i in ids])
    db.commit()
