"""Version 1 local response contract. Asset links are revision-specific."""
from typing import Literal

from pydantic import BaseModel, PositiveInt


class Source(BaseModel):
    url: str
    at: str
    sha256: str


class PageGap(BaseModel):
    beforePage: PositiveInt
    afterPage: PositiveInt
    beforePrinted: PositiveInt
    afterPrinted: PositiveInt


class Pdf(Source):
    href: str
    pageGap: PageGap | None = None


class Text(BaseModel):
    version: str
    sha256: str
    warnings: list[str]
    href: str


class Sheet(BaseModel):
    page: int
    printed: tuple[int, int] | None
    sha256: str
    href: str


class Drawings(BaseModel):
    version: str
    warning: str
    sheets: list[Sheet]
    confirmed_absent: bool = False


class Metadata(BaseModel):
    wo_source: str | None = None
    wo_translation: str | None = None
    epo_language: Literal['en', 'fr', 'de'] | None = None
    epo_bibliography_only: bool = False
    proprietors: list[str] = []
    related_wo: str | None = None
    title: str | None
    publication_date: str | None
    inventors: list[str]
    application_number: str | None = None
    filing_date: str | None = None
    applicants: list[str] = []
    applicant_from_filing: bool = False
    application_publication_date: str | None = None
    grant_date: str | None = None


State = Literal['missing', 'review', 'ready']


class Status(BaseModel):
    text: State
    metadata: State
    pdf: State
    drawings: State | Literal['confirmed_absent']


class Manifest(BaseModel):
    edition: str
    number: str
    revision: str
    complete: bool
    status: Status
    errors: dict[str, str]
    metadata: Metadata | None = None
    html: Source | None = None
    text: Text | None = None
    pdf: Pdf | None = None
    preview: Pdf | None = None
    drawings: Drawings | None = None
