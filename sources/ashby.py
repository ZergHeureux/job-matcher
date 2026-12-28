from models import Job
from sources import per_company
from sources._http import get_json, is_remote, strip_html


def _salary(j):
    for tier in (j.get("compensation") or {}).get("compensationTiers") or []:
        for comp in tier.get("components") or []:
            if comp.get("compensationType") == "Salary" and comp.get("interval") == "1 YEAR":
                return comp.get("minValue"), comp.get("maxValue"), comp.get("currencyCode")
    return None, None, None


async def fetch(c, cfg) -> list[Job]:
    async def one(co):
        d = await get_json(c, f"https://api.ashbyhq.com/posting-api/job-board/{co['slug']}",
                           {"includeCompensation": "true"})
        out = []
        for j in d["jobs"]:
            if not j.get("isListed", True):
                continue
            locs = [j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []]
            loc = "; ".join(filter(None, locs))
            smin, smax, cur = _salary(j)
            out.append(Job(
                title=j["title"], company=co["name"], location=loc,
                remote=True if j.get("workplaceType") == "Remote" else is_remote(loc),
                salary_min=smin, salary_max=smax, currency=cur,
                description=j.get("descriptionPlain") or strip_html(j.get("descriptionHtml")),
                url=j["jobUrl"], source="ashby", posted_at=j.get("publishedAt"),
            ))
        return out

    return await per_company(cfg, "ashby", one)
