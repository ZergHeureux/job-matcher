from models import Job
from sources._http import get_json, strip_html

# Remote OK terms: link back to the Remote OK URL and mention Remote OK as the source (we keep url + source).


def _fix(s: str) -> str:
    try:  # their API serves UTF-8 that was decoded as latin-1 ("â€™" style mojibake)
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


async def fetch(c, cfg) -> list[Job]:
    d = await get_json(c, "https://remoteok.com/api")
    out = []
    for j in d[1:]:  # element 0 is the legal notice
        if not j.get("position"):
            continue
        out.append(Job(
            title=_fix(j["position"]), company=_fix(j.get("company", "")),
            location=f"Remote ({j.get('location') or 'Worldwide'})", remote=True,
            salary_min=j.get("salary_min") or None, salary_max=j.get("salary_max") or None,
            currency="USD" if j.get("salary_max") else None,
            description=strip_html(_fix(j.get("description", ""))) + "\nTags: " + ", ".join(j.get("tags") or []),
            url=j["url"], source="remoteok", posted_at=j.get("date"),
        ))
    return out
