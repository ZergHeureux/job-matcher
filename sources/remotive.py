from models import Job
from sources._http import get_json, strip_html

# Remotive terms: link back to the Remotive URL and name Remotive as the source (we keep url + source).


async def fetch(c, cfg) -> list[Job]:
    # Dec 2026: the free API returns the same ~13 latest jobs whatever the category/search params.
    d = await get_json(c, "https://remotive.com/api/remote-jobs")
    out = []
    for j in d.get("jobs") or []:
        sal = f"Salary: {j['salary']}\n" if j.get("salary") else ""
        out.append(Job(
            title=j["title"], company=j["company_name"].strip(),
            location=f"Remote ({j.get('candidate_required_location') or 'Worldwide'})", remote=True,
            description=sal + strip_html(j.get("description")), url=j["url"], source="remotive",
            posted_at=j.get("publication_date"),
        ))
    return out
