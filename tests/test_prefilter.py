import pytest

from main import load_config
from models import Job
from prefilter import reject_reason, title_ok

CFG = load_config("config.example.yaml")


def job(**kw):
    base = dict(title="Head of AI", company="Acme", location="Paris, France", url="https://x", source="t")
    return Job(**{**base, **kw})


@pytest.mark.parametrize("title", ["Head of AI", "AI Team Lead", "AI Tech Lead", "Staff AI Engineer",
                                   "Principal Engineer, Agents", "Engineering Manager", "Director of Machine Learning",
                                   "AI Delivery Lead", "Lead ML Engineer", "Strategic AI Projects Lead",
                                   "Engineering Team Lead / AI"])
def test_target_titles_pass(title):
    assert title_ok(title, CFG)


@pytest.mark.parametrize("title", ["Junior AI Engineer", "AI Intern", "Machine Learning Engineer", "Senior Software Engineer",
                                   "Research Scientist, AI Lead", "Product Manager, AI", "Account Executive, AI Native",
                                   "Head of AI Sales", "Lead Designer, AI", "Mid-level ML Lead", "Technical Program Manager, AI"])
def test_non_target_titles_fail(title):
    assert not title_ok(title, CFG)


def test_phd_required_rejected():
    assert reject_reason(job(description="A PhD is required for this role."), CFG) == "description"


def test_europe_onsite_kept():
    assert reject_reason(job(location="Berlin, Germany", remote=False), CFG) is None


@pytest.mark.parametrize("loc", ["San Francisco, CA", "Singapore", "Sydney, Australia"])
def test_onsite_elsewhere_rejected(loc):
    assert reject_reason(job(location=loc), CFG) == "location"


def test_remote_us_only_rejected():
    assert reject_reason(job(location="Remote (US Only)", remote=True), CFG) == "location"
    assert reject_reason(job(location="United States", remote=True), CFG) == "location"
    assert reject_reason(job(location="Remote", remote=True, description="Must be based in the US."), CFG) == "location"


def test_remote_worldwide_kept():
    assert reject_reason(job(location="Remote (Worldwide)", remote=True), CFG) is None
    assert reject_reason(job(location="", remote=True), CFG) is None


def test_remote_europe_kept_even_with_us_timezone_text():
    assert reject_reason(job(location="Remote, Europe", remote=True, description="overlap with US time zones"), CFG) is None


def test_salary_floor():
    assert reject_reason(job(salary_max=50000, currency="EUR"), CFG) == "salary"
    assert reject_reason(job(salary_max=60000, currency="EUR"), CFG) is None
    assert reject_reason(job(salary_max=65000, currency="USD", location="Remote", remote=True), CFG) == "salary"
    assert reject_reason(job(), CFG) is None  # unknown salary kept
