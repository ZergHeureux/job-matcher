import asyncio
import logging

log = logging.getLogger("sources")


async def per_company(cfg: dict, ats: str, fn) -> list:
    """Run fn(company) for every company of this ATS; one failing slug never breaks the source."""
    companies = [c for c in cfg["companies"] if c["ats"] == ats]
    results = await asyncio.gather(*(fn(co) for co in companies), return_exceptions=True)
    jobs = []
    for co, res in zip(companies, results):
        if isinstance(res, Exception):
            log.warning("%s/%s failed: %r", ats, co["slug"], res)
        else:
            log.debug("%s/%s: %d jobs", ats, co["slug"], len(res))
            jobs += res
    return jobs
