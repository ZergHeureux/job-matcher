"""Tailored CV per matching job: Claude rewrites cv/master.md (+ profile) for the job, lists what it added and
which job requirements you lack, then we render Markdown + PDF."""
import asyncio
import logging
import re
from pathlib import Path

import markdown
from fpdf import FPDF
from fpdf.fonts import TextStyle
from pydantic import BaseModel

import llm
import store
from models import Job, norm

log = logging.getLogger("cv")
ROOT = Path(__file__).parent

SYSTEM = """You tailor a candidate's CV to one job offer. Two sources are true: the MASTER CV and the CANDIDATE PROFILE.

Rules:
- You may rephrase, reorder, merge, shorten or drop master CV content.
- You may ADD elements (a bullet, a skill, a profile sentence) that the CANDIDATE PROFILE states but the master CV
  lacks, when they matter for this job. List every such addition in "added", worded as it appears in the CV.
- Never invent anything found in neither source: no employer, title, date, degree, certification, metric, technology,
  client or skill. Do not inflate seniority, scope, outcomes or numbers: "a team of 6 people" must not become
  "6 engineers", and a prototype is not "taken to production".
- Keep every fact under the employer and project the master CV gives it, in the Profile section too.
- Never name a client the master CV does not name, even if the profile does (confidentiality).
- "added" must be complete: any skill or claim in your CV that is not in the master CV is listed there.
- Read the job's requirements and nice-to-haves. Every one that neither source covers goes in "missing", as a short
  phrase (e.g. "Python in production", "Kubernetes", "German C1", "5+ years managing managers"). Do not put them in the CV.
- Rewrite the Profile (3-4 sentences) for this job, using the job's vocabulary only where a source backs it.
- Order bullets and skills so the most relevant to the job come first; drop clearly irrelevant ones.
- Keep the master CV's section structure and contact block exactly; about 450 words so it fits on one page.
- Same language as the job posting if the candidate speaks it; otherwise English.
- "cv_markdown" is the CV in Markdown, starting with "# ".

CANDIDATE PROFILE:
{profile}

MASTER CV:
{master}"""


class CVResult(BaseModel):
    cv_markdown: str
    added: list[str]    # elements taken from the profile, not in the master CV: check they are true
    missing: list[str]  # job requirements found in neither source

# PDF fonts: first family whose regular file exists (DejaVu on Ubuntu runners, Arial on Windows).
FONTS = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans", {"": ".ttf", "B": "-Bold.ttf", "I": "-Oblique.ttf", "BI": "-BoldOblique.ttf"}),
    ("C:/Windows/Fonts/arial", {"": ".ttf", "B": "bd.ttf", "I": "i.ttf", "BI": "bi.ttf"}),
]


def _pdf() -> tuple[FPDF, str]:
    pdf = FPDF(format="A4")
    pdf.set_margins(15, 12, 15)
    pdf.set_auto_page_break(True, 12)
    pdf.add_page()
    for base, styles in FONTS:
        if Path(base + styles[""]).exists():
            for st, suffix in styles.items():
                pdf.add_font("cv", st, base + suffix)
            return pdf, "cv"
    return pdf, "helvetica"  # latin-1 only; text is sanitized in to_pdf


def to_pdf(md: str, path: Path):
    md = re.sub(r"(?m)^(?![ \t]*[-*] )(\S.*)\n([ \t]*[-*] )", r"\1\n\n\2", md)  # a list needs a blank line before it
    html = markdown.markdown(md, extensions=["nl2br"])
    for k in (1, 0.95, 0.9, 0.85):  # shrink until it fits one page; below 85% it stops being readable
        pdf, family = _pdf()
        if family == "helvetica":
            html = html.encode("latin-1", "replace").decode("latin-1")
        pdf.set_font(family, size=9.5 * k)
        pdf.write_html(html, font_family=family, li_prefix_color=(60, 60, 60), tag_styles={
            "h1": TextStyle(font_style="B", font_size_pt=18 * k, color=(30, 80, 140), b_margin=1),
            "h2": TextStyle(font_style="B", font_size_pt=12 * k, color=(30, 80, 140), t_margin=3, b_margin=1),
            "h3": TextStyle(font_style="B", font_size_pt=10.5 * k, color=(20, 20, 20), t_margin=2, b_margin=0.5)})
        if pdf.page_no() == 1:
            break
    pdf.output(str(path))
    return pdf.page_no()


def slug(s: str) -> str:
    return norm(s).replace(" ", "-")[:40]


async def tailor(cfg, master: str, job: Job) -> CVResult:
    system = SYSTEM.replace("{profile}", cfg["profile"]).replace("{master}", master)
    prompt = (f"JOB OFFER\nTitle: {job.title}\nCompany: {job.company}\nLocation: {job.location}\n\n"
              f"{job.description[:cfg['max_desc_chars']]}")
    res = await llm.ask(system, prompt, CVResult, cfg["model"], effort="medium", timeout=600)
    md = res.cv_markdown.strip()
    res.cv_markdown = md[md.find("# "):] if "# " in md else md
    return res


async def generate_cvs(db, cfg, rows, out_dir: Path) -> int:
    """rows: store.matches() rows without a CV yet. Same company+title in several cities shares one CV (.md + .pdf)."""
    master = (ROOT / "cv" / "master.md").read_text(encoding="utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(cfg.get("llm_concurrency", 3))

    groups: dict[tuple, list[Job]] = {}
    for r in rows:
        j = store.get_job(db, r["id"])
        groups.setdefault((norm(j.company), norm(j.title)), []).append(j)

    async def one(group: list[Job]):
        job = group[0].model_copy(update={"location": "; ".join(j.location for j in group)})
        async with sem:
            try:
                res = await tailor(cfg, master, job)
            except llm.LLMError as e:
                log.warning("CV for %s failed: %r", job.id, e)
                return 0
        base = out_dir / f"{job.fetched_at:%Y%m%d}_{slug(job.company)}_{slug(job.title)}"
        base.with_suffix(".md").write_text(res.cv_markdown, encoding="utf-8")
        to_pdf(res.cv_markdown, base.with_suffix(".pdf"))
        for j in group:
            store.set_cv(db, j.id, base.with_suffix(".pdf").relative_to(ROOT).as_posix(), res.added, res.missing)
        if res.missing:
            log.info("CV %s: missing from your profile: %s", job.id, "; ".join(res.missing))
        return 1

    n = sum(await asyncio.gather(*(one(g) for g in groups.values())))
    log.info("generated %d CVs", n)
    return n


if __name__ == "__main__":  # render the master CV, to check fonts and layout offline
    out = ROOT / "out" / "master.pdf"
    out.parent.mkdir(exist_ok=True)
    pages = to_pdf((ROOT / "cv" / "master.md").read_text(encoding="utf-8"), out)
    print(out, "pages:", pages)
