import asyncio
import logging

import llm
import store
from models import Job, JobScore, norm

log = logging.getLogger("scorer")

SYSTEM = """You are a senior tech recruiter evaluating job offers for one specific candidate.
Candidate profile:
{profile}
Evaluate the job below strictly for THIS candidate. Be critical: most jobs are not a great fit.
Return only JSON matching this schema:
{
"score": int 0-100, // overall fit
"seniority_match": "under" | "match" | "over",
"role_type": "agentic_systems" | "ml_research" | "genai_integration" | "data" | "management" | "other",
"location_fit": "good" | "possible" | "bad", // considering relocation/remote/time zone
"salary_fit": "above" | "ok" | "below" | "unknown",
"visa_or_relocation_support": true | false | null,
"red_flags": [string],
"why": "one sentence, concrete"
}
Scoring guide: 85+ = apply today; 70-84 = strong; 50-69 = maybe; <50 = skip.
Penalize: anything the profile avoids or rules out, hard requirements the candidate does not meet,
locations incompatible with the candidate's constraints.
Reward: what the profile targets and prefers."""


def job_prompt(j: Job, max_chars: int) -> str:
    sal = f"{j.salary_min or '?'}-{j.salary_max or '?'} {j.currency or ''}" if (j.salary_min or j.salary_max) else "not posted"
    return (f"Title: {j.title}\nCompany: {j.company}\nLocation: {j.location}\nRemote: {j.remote}\n"
            f"Salary: {sal}\nSource: {j.source}\nPosted: {j.posted_at}\n\nDescription:\n{j.description[:max_chars]}")


async def score_one(cfg, j: Job) -> JobScore:
    return await llm.ask(SYSTEM.replace("{profile}", cfg["profile"]), job_prompt(j, cfg["max_desc_chars"]),
                         JobScore, cfg["model"], effort="low")


async def score_jobs(db, cfg, jobs: list[Job]) -> list[str]:
    """Score jobs, return the ids scored. Same company+title in several cities is scored once."""
    groups: dict[tuple, list[Job]] = {}
    for j in jobs:
        groups.setdefault((norm(j.company), norm(j.title)), []).append(j)
    sem, done = asyncio.Semaphore(cfg.get("llm_concurrency", 3)), []

    async def run(group: list[Job]):
        rep = max(group, key=lambda j: len(j.description))
        async with sem:
            try:
                s = await score_one(cfg, rep)
            except llm.LLMError as e:
                log.warning("scoring %s (%s) failed, retried next run: %s", rep.id, rep.title, e)
                return
        for j in group:  # shortcut: location_fit copied across cities; all passed the location prefilter
            store.save_score(db, j.id, s, cfg["model"])
        done.extend(j.id for j in group)

    await asyncio.gather(*(run(g) for g in groups.values()))
    log.info("scored %d jobs (%d LLM calls)", len(done), len(groups))
    return done
