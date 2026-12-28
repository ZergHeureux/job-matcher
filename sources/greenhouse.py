from models import Job
from sources import per_company
from sources._http import get_json, is_remote, strip_html


async def fetch(c, cfg) -> list[Job]:
    async def one(co):
        d = await get_json(c, f"https://boards-api.greenhouse.io/v1/boards/{co['slug']}/jobs", {"content": "true"})
        out = []
        for j in d["jobs"]:
            loc = (j.get("location") or {}).get("name", "")
            meta = " ".join(str(m.get("value") or "") for m in j.get("metadata") or [])
            out.append(Job(
                title=j["title"], company=co["name"], location=loc,
                remote=is_remote(loc, meta), description=strip_html(j.get("content")),
                url=j["absolute_url"], source="greenhouse",
                posted_at=j.get("first_published") or j.get("updated_at"),
            ))
        return out

    return await per_company(cfg, "greenhouse", one)
