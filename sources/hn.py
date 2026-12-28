import re

from models import Job
from prefilter import title_ok
from sources._http import get_json, is_remote, strip_html

ALGOLIA = "https://hn.algolia.com/api/v1"
LOC_HINT = re.compile(r"remote|onsite|on-site|hybrid|europe|emea|\b[A-Z][a-z]+, [A-Z]{2}\b|london|paris|berlin|amsterdam|"
                      r"usa?\b|uk\b|nyc|sf\b|san francisco|new york|worldwide|anywhere", re.I)


def parse_comment(text_html: str, cfg) -> tuple[str, str, str] | None:
    """Return (company, title, location) from the usual 'Company | Role | Location | ...' first line."""
    first = strip_html(re.split(r"<p>", text_html or "", maxsplit=1)[0])
    parts = [p.strip() for p in re.split(r"\s[|•·]\s|\s[-–—]\s", first) if p.strip()]
    if len(parts) < 2:
        return None
    company, rest = parts[0][:80], parts[1:]
    # shortcut: roles listed only in the body (not the first line) are missed; parse the body if HN yields too little.
    title = next((p for p in rest if title_ok(p, cfg)), next((p for p in rest if not LOC_HINT.search(p)), rest[0]))
    location = next((p for p in rest if p is not title and LOC_HINT.search(p)), "")
    return company, title[:150], location[:150]


async def fetch(c, cfg) -> list[Job]:
    hits = (await get_json(c, f"{ALGOLIA}/search_by_date", {"tags": "story,author_whoishiring", "hitsPerPage": 10}))["hits"]
    story = next(h for h in hits if h["title"].lower().startswith("ask hn: who is hiring"))
    item = await get_json(c, f"{ALGOLIA}/items/{story['objectID']}")
    out = []
    for cm in (item.get("children") or [])[: cfg["hn"]["max_comments"]]:
        parsed = parse_comment(cm.get("text"), cfg)
        if not parsed:
            continue
        company, title, location = parsed
        body = strip_html(cm["text"])
        out.append(Job(
            title=title, company=company, location=location, remote=is_remote(location, body[:300]),
            description=body, url=f"https://news.ycombinator.com/item?id={cm['id']}", source="hn",
            posted_at=cm.get("created_at"),
        ))
    return out
