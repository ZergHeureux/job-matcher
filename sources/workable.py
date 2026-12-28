import asyncio
import logging

from models import Job
from prefilter import title_ok
from sources import per_company
from sources._http import get_json, strip_html

log = logging.getLogger("workable")
BASE = "https://apply.workable.com/api"


async def fetch(c, cfg) -> list[Job]:
    async def detail(co, j):
        # The widget list has no description; fetch it only for titles the prefilter would keep anyway.
        if title_ok(j["title"], cfg):
            try:
                d = await get_json(c, f"{BASE}/v2/accounts/{co['slug']}/jobs/{j['shortcode']}")
                return strip_html(d.get("description", "")) + "\n" + strip_html(d.get("requirements", ""))
            except Exception as e:
                log.warning("workable/%s %s: no description, retried next run: %r", co["slug"], j["shortcode"], e)
                return None
        return ""

    async def one(co):
        d = await get_json(c, f"{BASE}/v1/widget/accounts/{co['slug']}")
        jobs = d.get("jobs") or []
        descs = await asyncio.gather(*(detail(co, j) for j in jobs))
        out = []
        for j, desc in zip(jobs, descs):
            if desc is None:  # not returned, so not stored as seen
                continue
            loc = ", ".join(filter(None, [j.get("city"), j.get("country")]))
            out.append(Job(
                title=j["title"], company=co["name"], location=loc,
                remote=True if j.get("telecommuting") else None, description=desc,
                url=j["url"], source="workable", posted_at=j.get("published_on") or None,
            ))
        return out

    return await per_company(cfg, "workable", one)
