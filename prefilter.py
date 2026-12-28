"""Cheap keyword rules that run before the LLM."""
import re
from functools import lru_cache

from models import Job


@lru_cache(maxsize=None)
def _rx(words: tuple[str, ...]) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(words) + r")\b", re.I)


def _p(cfg, key) -> re.Pattern:
    return _rx(tuple(cfg["prefilter"][key]))


def title_ok(title: str, cfg: dict) -> bool:
    t = title.replace("/", " / ")
    return bool(_p(cfg, "seniority").search(t) and _p(cfg, "domain").search(t)
                and not _p(cfg, "exclude_title").search(t))


def reject_reason(job: Job, cfg: dict) -> str | None:
    if not title_ok(job.title, cfg):
        return "title"
    desc = job.description[:20000]
    if _p(cfg, "exclude_description").search(desc):
        return "description"

    loc = job.location or ""
    if not _p(cfg, "onsite_ok").search(loc):  # anything located there is fine
        remote = job.remote or re.search(r"\bremote\b", f"{loc} {job.title}", re.I)
        region_ok = re.fullmatch(r"[\W_]*(remote)?[\W_]*", loc, re.I) or _p(cfg, "remote_ok_regions").search(loc)
        if not remote or not region_ok or _p(cfg, "remote_bad").search(f"{loc}\n{desc[:6000]}"):
            return "location"

    floor = cfg["prefilter"]["salary_floor"].get((job.currency or "").upper())
    if floor and job.salary_max and job.salary_max < floor:
        return "salary"
    return None
