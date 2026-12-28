import asyncio

import cv
import store
from models import Job


def test_same_role_in_two_cities_shares_one_single_page_cv(tmp_path, monkeypatch):
    asked = []

    async def fake_tailor(cfg, master, job):
        asked.append(job.location)
        return cv.CVResult(cv_markdown=master, added=[], missing=["Go"])

    monkeypatch.setattr(cv, "tailor", fake_tailor)
    monkeypatch.setattr(cv.store, "set_cv", lambda db, i, path, added, missing: saved.append((i, path)))
    monkeypatch.setattr(cv, "ROOT", tmp_path)
    (tmp_path / "cv").mkdir()
    (tmp_path / "cv" / "master.md").write_text("# A\n\n" + "\n\n".join(f"line {i}" for i in range(45)), encoding="utf-8")
    saved, db = [], store.connect(tmp_path / "t.db")
    jobs = [Job(title="Head of AI", company="Acme", location=c, url="https://x", source="t") for c in ("Paris", "Lisbon")]
    store.insert_jobs(db, jobs, {})
    assert asyncio.run(cv.generate_cvs(db, {}, [{"id": j.id} for j in jobs], tmp_path / "out")) == 1
    assert asked == ["Paris; Lisbon"]
    assert {i for i, _ in saved} == {j.id for j in jobs} and len({p for _, p in saved}) == 1


def test_pdf_shrinks_to_one_page(tmp_path):
    lines = lambda n: "# A\n\n" + "- line\n" * n
    assert cv.to_pdf(lines(50), tmp_path / "a.pdf") == 1  # two pages at full size
    assert cv.to_pdf(lines(150), tmp_path / "b.pdf") > 1  # never shrinks below readable
