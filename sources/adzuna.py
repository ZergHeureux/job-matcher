import asyncio
import logging
import os

from models import Job
from sources._http import get_json, is_remote, strip_html

log = logging.getLogger("adzuna")
CURRENCY = {"gb": "GBP", "ch": "CHF", "pl": "PLN"}  # other configured countries use EUR


async def fetch(c, cfg) -> list[Job]:
    app_id, app_key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        log.warning("ADZUNA_APP_ID/ADZUNA_APP_KEY not set, skipping")
        return []
    a = cfg["adzuna"]

    async def one(cc, q):
        d = await get_json(c, f"https://api.adzuna.com/v1/api/jobs/{cc}/search/1", {
            "app_id": app_id, "app_key": app_key, "what": q, "results_per_page": 50,
            "max_days_old": a["max_days_old"], "content-type": "application/json"})
        return [Job(
            title=strip_html(j["title"]), company=(j.get("company") or {}).get("display_name", "?"),
            location=(j.get("location") or {}).get("display_name", ""),
            remote=is_remote(j["title"], j.get("description")),
            # predicted salaries are Adzuna estimates, not posted ones: ignore them
            salary_min=None if j.get("salary_is_predicted") == "1" else j.get("salary_min"),
            salary_max=None if j.get("salary_is_predicted") == "1" else j.get("salary_max"),
            currency=CURRENCY.get(cc, "EUR"),
            description=strip_html(j.get("description")),  # shortcut: Adzuna only gives a ~500-char snippet
            url=j["redirect_url"], source="adzuna", posted_at=j.get("created"),
        ) for j in d.get("results") or []]

    pairs = [(cc, q) for cc in a["countries"] for q in a["queries"]]
    res = await asyncio.gather(*(one(cc, q) for cc, q in pairs), return_exceptions=True)
    out = []
    for (cc, q), r in zip(pairs, res):
        if isinstance(r, Exception):
            log.warning("adzuna %s %r failed: %r", cc, q, r)
        else:
            out += r
    return out
