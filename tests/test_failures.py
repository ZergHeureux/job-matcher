"""What happens when Telegram, Workable, Claude or a local file lets the pipeline down."""
import asyncio
import sys

import httpx
import pytest

import cv
import llm
import main
import notify
import store
from models import Job, JobScore
from sources import workable

SCORE = JobScore(score=80, seniority_match="match", role_type="management", location_fit="good", salary_fit="ok",
                 visa_or_relocation_support=None, red_flags=[], why="x" * 1500)


@pytest.fixture
def db(tmp_path):
    db = store.connect(tmp_path / "jobs.db")
    jobs = [Job(title=f"Head of AI {i}", company="Acme", url="https://example.com", source="hn") for i in range(4)]
    store.insert_jobs(db, jobs, {})
    for j in jobs:
        store.save_score(db, j.id, SCORE, "test")
    yield db
    db.close()


def fake_telegram(monkeypatch, fail_from: int):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(500 if len(calls) >= fail_from else 200)

    real = httpx.Client
    monkeypatch.setattr(notify.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def test_telegram_partial_failure_reports_only_sent_jobs(db, monkeypatch):
    rows = store.matches(db, 70)
    chunks = notify._chunks(rows, "2026-12-28")
    assert len(chunks) > 1 and [i for _, ids in chunks for i in ids] == [r["id"] for r in rows]
    fake_telegram(monkeypatch, fail_from=2)
    assert notify.send_telegram(rows, "token", "chat", "2026-12-28") == chunks[0][1]


def test_telegram_total_failure_raises(db, monkeypatch):
    fake_telegram(monkeypatch, fail_from=1)
    with pytest.raises(httpx.HTTPStatusError):
        notify.send_telegram(store.matches(db, 70), "token", "chat", "2026-12-28")


def test_windows_cv_paths_are_normalised(db, tmp_path):
    job_id = store.matches(db, 70)[0]["id"]
    store.set_cv(db, job_id, "out\\cvs\\a.pdf", [], [])
    again = store.connect(tmp_path / "jobs.db")
    assert [r["cv_path"] for r in store.matches(again, 70) if r["id"] == job_id] == ["out/cvs/a.pdf"]
    again.close()


def test_cv_missing_on_disk_is_rebuilt_only_if_about_to_be_sent(db, tmp_path, monkeypatch):
    rows = store.matches(db, 70)
    (tmp_path / "here.pdf").touch()
    for r, name in zip(rows, ["here.pdf", "gone.pdf", "gone.pdf", "gone.pdf"]):
        store.set_cv(db, r["id"], name, [], [])
    built = []

    async def fake_generate(db, cfg, rows, out_dir):
        built.extend(r["id"] for r in rows)

    monkeypatch.setattr(main, "ROOT", tmp_path)
    monkeypatch.setattr(cv, "generate_cvs", fake_generate)
    main.make_cvs(db, {"threshold": 70, "top_n": 2})
    assert built == [rows[1]["id"]]


def test_workable_job_without_description_is_left_for_next_run(monkeypatch):
    async def fake_get(c, url, params=None):
        if "/widget/" in url:
            return {"jobs": [{"title": "Head of AI", "shortcode": s, "url": "https://example.com"} for s in ("ok", "ko")]}
        if url.endswith("ko"):
            raise httpx.ConnectError("down")
        return {"description": "Lead the team"}

    monkeypatch.setattr(workable, "get_json", fake_get)
    cfg = {"companies": [{"ats": "workable", "slug": "acme", "name": "Acme"}],
           "prefilter": {"seniority": ["head"], "domain": ["ai"], "exclude_title": ["junior"]}}
    jobs = asyncio.run(workable.fetch(None, cfg))
    assert [j.description.strip() for j in jobs] == ["Lead the team"]


def test_claude_timeout_is_an_llm_error(monkeypatch):
    real = asyncio.create_subprocess_exec
    monkeypatch.setattr(llm, "claude_bin", lambda: "claude")
    monkeypatch.setattr(llm.asyncio, "create_subprocess_exec",
                        lambda *a, **kw: real(sys.executable, "-c", "import time; time.sleep(30)", **kw))
    with pytest.raises(llm.LLMError, match="timed out"):
        asyncio.run(llm.ask("s", "p", JobScore, "m", "low", timeout=1))
