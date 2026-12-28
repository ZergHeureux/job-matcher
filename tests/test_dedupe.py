from dedupe import dedupe
from models import Job, norm


def job(**kw):
    base = dict(title="Head of AI", company="Acme", location="Paris, France", url="https://x", source="t")
    return Job(**{**base, **kw})


def test_norm_strips_accents_case_punctuation():
    assert norm("  Société Générale — Paris!! ") == "societe generale paris"


def test_same_job_from_two_sources_gets_same_id():
    a = job(company="ACME", title="Head of AI ", location="Paris , France", source="greenhouse")
    b = job(company="acme", title="head of ai", location="paris france", source="adzuna")
    assert a.id == b.id


def test_different_location_is_different_job():
    assert job().id != job(location="Berlin, Germany").id


def test_keeps_richest_duplicate():
    poor = job(description="short")
    rich = job(description="short", salary_max=90000, currency="EUR")
    longer = job(description="x" * 500)
    assert dedupe([poor, rich, longer], set())[0].salary_max == 90000
    assert dedupe([poor, longer], set())[0].description == "x" * 500


def test_skips_ids_already_in_db():
    a, b = job(), job(title="AI Team Lead")
    assert [j.id for j in dedupe([a, b], {a.id})] == [b.id]
