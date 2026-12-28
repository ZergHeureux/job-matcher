from models import Job


def _richness(j: Job) -> tuple:
    return (j.salary_max is not None, len(j.description))


def dedupe(jobs: list[Job], seen_ids: set[str]) -> list[Job]:
    """Collapse same-id jobs within the run (keep the one with salary / longest description), drop already-seen ids."""
    best: dict[str, Job] = {}
    for j in jobs:
        if j.id in seen_ids:
            continue
        if j.id not in best or _richness(j) > _richness(best[j.id]):
            best[j.id] = j
    return list(best.values())
