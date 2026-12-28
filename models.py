import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, model_validator


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def now() -> datetime:
    return datetime.now(timezone.utc)


class Job(BaseModel):
    id: str = ""
    title: str
    company: str
    location: str = ""
    remote: bool | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    currency: str | None = None
    description: str = ""
    url: str
    source: str
    posted_at: datetime | None = None
    fetched_at: datetime = Field(default_factory=now)

    @model_validator(mode="after")
    def _set_id(self):
        self.title, self.company, self.location = self.title.strip(), self.company.strip(), self.location.strip()
        if not self.id:
            key = f"{norm(self.company)}|{norm(self.title)}|{norm(self.location)}"
            self.id = hashlib.sha1(key.encode()).hexdigest()[:16]
        return self


class JobScore(BaseModel):
    score: int = Field(ge=0, le=100)
    seniority_match: Literal["under", "match", "over"]
    role_type: Literal["agentic_systems", "ml_research", "genai_integration", "data", "management", "other"]
    location_fit: Literal["good", "possible", "bad"]
    salary_fit: Literal["above", "ok", "below", "unknown"]
    visa_or_relocation_support: bool | None
    red_flags: list[str]
    why: str
