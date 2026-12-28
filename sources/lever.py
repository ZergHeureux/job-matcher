from datetime import datetime, timezone

from models import Job
from sources import per_company
from sources._http import get_json, is_remote


async def fetch(c, cfg) -> list[Job]:
    async def one(co):
        d = await get_json(c, f"https://api.lever.co/v0/postings/{co['slug']}", {"mode": "json"})
        out = []
        for j in d:
            cat = j.get("categories") or {}
            loc = cat.get("location") or ", ".join(cat.get("allLocations") or [])
            lists = "\n".join(f"{l.get('text', '')}\n{l.get('content', '')}" for l in j.get("lists") or [])
            sal = j.get("salaryRange") or {}
            out.append(Job(
                title=j["text"], company=co["name"], location=loc,
                remote=True if j.get("workplaceType") == "remote" else is_remote(loc),
                salary_min=sal.get("min"), salary_max=sal.get("max"), currency=sal.get("currency"),
                description="\n".join(filter(None, [j.get("descriptionPlain"), lists, j.get("additionalPlain")])),
                url=j["hostedUrl"], source="lever",
                posted_at=datetime.fromtimestamp(j["createdAt"] / 1000, timezone.utc) if j.get("createdAt") else None,
            ))
        return out

    return await per_company(cfg, "lever", one)
