import html
import json
import logging
from collections import Counter
from pathlib import Path

import httpx

log = logging.getLogger("notify")
ROOT = Path(__file__).parent
TG_LIMIT = 4000  # Telegram caps messages at 4096 chars


def salary(r) -> str:
    if not (r["salary_min"] or r["salary_max"]):
        return "salary n/a"
    k = lambda v: f"{v / 1000:.0f}k" if v else "?"
    return f"{k(r['salary_min'])}–{k(r['salary_max'])} {r['currency'] or ''}".strip()


def cv_lists(r) -> tuple[list[str], list[str]]:
    return json.loads(r["cv_added"] or "[]"), json.loads(r["cv_missing"] or "[]")


def top_gaps(rows, n=10) -> list[tuple[str, int]]:
    """Job requirements missing from the profile, most frequent first."""
    c = Counter(m.strip().lower() for r in rows for m in cv_lists(r)[1])
    return c.most_common(n)


def write_digest(rows, path: Path, threshold: int, date: str):
    lines = [f"# Job digest {date}", "", f"{len(rows)} jobs scored this run; ≥ {threshold} = match.", ""]
    for i, r in enumerate(rows, 1):
        if i == 1 or (rows[i - 2]["score"] >= threshold > r["score"]):
            lines += ["## Matches" if r["score"] >= threshold else f"## Below {threshold}", ""]
        flags = ", ".join(json.loads(r["red_flags"] or "[]")) or "none"
        cv = f" · CV: `{r['cv_path']}`" if r["cv_path"] else ""
        lines += [f"{i}. **{r['score']}** [{r['title']}]({r['url']}) — {r['company']} · {r['location']} · {salary(r)}",
                  f"   {r['why']}  ",
                  f"   _{r['role_type']} · seniority {r['seniority_match']} · location {r['location_fit']} · "
                  f"salary {r['salary_fit']} · source {r['source']} · red flags: {flags}_{cv}"]
        added, missing = cv_lists(r)
        if added:
            lines.append(f"   ➕ Added to the CV from your profile (check it is true): {'; '.join(added)}")
        if missing:
            lines.append(f"   ⚠️ Missing from your profile: {'; '.join(missing)}")
        lines.append("")
    if gaps := top_gaps(rows):
        lines += ["## Gaps across this run", "", "Requirements of matching jobs that neither your CV nor your profile covers. "
                  "If you have them, add them to `cv/master.md` or the profile in `config.yaml`.", ""]
        lines += [f"- {g} ({n} job{'s' * (n > 1)})" for g, n in gaps] + [""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _chunks(rows, date: str) -> list[tuple[str, list[str]]]:
    """Message texts, each with the ids of the jobs it lists."""
    e = html.escape
    def entry(i, r):
        added, missing = cv_lists(r)
        return (f"{i}. <b>{r['score']}</b> · <a href=\"{e(r['url'], quote=True)}\">{e(r['title'])}</a>\n"
                f"{e(r['company'])} · {e(r['location'] or '?')} · {e(salary(r))}\n<i>{e(r['why'])}</i>"
                + (f"\n➕ CV adds: {e('; '.join(added))}" if added else "")
                + (f"\n⚠️ Missing from your profile: {e('; '.join(missing))}" if missing else ""))

    entries = [(f"<b>Job matches {date}</b> ({len(rows)} new)", None)]
    entries += [(entry(i, r), r["id"]) for i, r in enumerate(rows, 1)]
    if gaps := top_gaps(rows):
        entries.append(("<b>Gaps to fix in your CV/profile</b> (if you have them):\n"
                       + "\n".join(f"• {e(g)} ({n})" for g, n in gaps), None))
    chunks, cur, ids = [], "", []
    for text, job_id in entries:
        if cur and len(cur) + len(text) + 2 > TG_LIMIT:
            chunks.append((cur, ids))
            cur, ids = "", []
        cur = f"{cur}\n\n{text}" if cur else text[:TG_LIMIT]
        if job_id:
            ids.append(job_id)
    return chunks + [(cur, ids)] if cur else chunks


def telegram_chunks(rows, date: str) -> list[str]:
    return [text for text, _ in _chunks(rows, date)]


def send_telegram(rows, token: str, chat_id: str, date: str) -> list[str]:
    """Send ranked matches + their CV PDFs. Returns ids whose message went out (to mark as notified)."""
    api = f"https://api.telegram.org/bot{token}"
    sent = []
    with httpx.Client(timeout=30) as c:
        for text, ids in _chunks(rows, date):
            try:
                c.post(f"{api}/sendMessage", data={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                                    "disable_web_page_preview": "true"}).raise_for_status()
            except httpx.HTTPError as e:
                if not sent:
                    raise
                # type only: the message of an httpx error contains the bot token
                log.error("Telegram failed after %d of %d jobs, the rest goes out next run: %s", len(sent), len(rows), type(e).__name__)
                break
            sent += ids
        for r in rows:
            if r["id"] in sent and r["cv_path"] and (ROOT / r["cv_path"]).exists():
                try:
                    with open(ROOT / r["cv_path"], "rb") as f:
                        c.post(f"{api}/sendDocument", data={"chat_id": chat_id, "caption": f"CV · {r['company']} · {r['title']}"[:1000]},
                               files={"document": f}).raise_for_status()
                except httpx.HTTPError as e:
                    log.warning("sending CV %s failed: %r", r["cv_path"], e)
    return sent
