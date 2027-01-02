"""Контракты входа и выхода audit_core. Pydantic v2, без Django и сети."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from audit_core.statuses import STATUSES

Status = Literal[
    "confirmed",
    "contradicted",
    "insufficient",
    "not_applicable",
    "technical_error",
    "incomplete_coverage",
]
DocFormat = Literal["HTML", "PDF", "XLSX", "CSV"]
ParseStatus = Literal[
    "ok",
    "unreadable_scan",
    "corrupted",
    "encrypted",
    "js_required_suspected",
    "unsupported",
    "error",
]
LocatorKind = Literal["html_xpath", "pdf_page", "pdf_table", "sheet_cell", "csv_cell"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Locator(StrictModel):
    kind: LocatorKind
    xpath: str | None = None
    page: int | None = None
    row: int | None = None
    sheet: str | None = None
    cell_range: str | None = None

    def label(self) -> str:
        if self.kind == "html_xpath":
            return f"HTML · {self.xpath or ''}"
        if self.kind == "pdf_page":
            return f"PDF · стр. {self.page}"
        if self.kind == "pdf_table":
            return f"PDF · стр. {self.page}, строка {self.row}"
        if self.kind == "sheet_cell":
            return f"XLSX · лист {self.sheet}, {self.cell_range}"
        return f"CSV · {self.cell_range}"


class Block(StrictModel):
    text: str
    locator: Locator
    is_heading: bool = False


class Table(StrictModel):
    headers: list[str]
    rows: list[list[str]]
    locator: Locator
    sheet: str | None = None
    row_locators: list[Locator] = Field(default_factory=list)


class Link(StrictModel):
    href: str
    text: str = ""


class ParsedDocument(StrictModel):
    snapshot_id: str
    url: str
    fetched_at: str
    sha256: str
    format: DocFormat
    http_status: int = 200
    parse_status: ParseStatus = "ok"
    parser_version: str
    blocks: list[Block] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class CrawlMeta(StrictModel):
    target_domain: str
    plan_closed: bool = True
    pages_fetched: int = 0
    pages_failed: int = 0
    pages_skipped_robots: int = 0
    limits_hit: list[str] = Field(default_factory=list)
    coverage_gaps: list[str] = Field(default_factory=list)


class ProfileRef(StrictModel):
    profile_id: str
    profile_version: str


class EvaluationInput(StrictModel):
    engine_version: str
    profile: ProfileRef
    crawl_meta: CrawlMeta
    snapshots: list[ParsedDocument]


class ObservationContext(StrictModel):
    organization: str | None = None
    department: str | None = None
    service: str | None = None
    unit: str | None = None
    unit_or_period: str | None = None
    delivery_zone: str | None = None
    channel_context: str | None = None
    value: int | float | str | None = None
    currency: str | None = None
    date: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class Observation(StrictModel):
    obs_id: str
    snapshot_id: str
    url: str
    sha256: str
    quote: str
    locator: Locator
    context: ObservationContext
    polarity: Literal["supporting", "contradicting", "navigation_hint", "weak"] = "supporting"
    fields: dict[str, Any] = Field(default_factory=dict)
    extractor_id: str = ""


class Applicability(StrictModel):
    state: Literal["applicable", "not_applicable", "unknown"]
    basis: str


class AutoAssessment(StrictModel):
    status: Status
    explanation: str
    abstention_reasons: list[str] = Field(default_factory=list)
    next_action: str = ""
    supporting_observations: list[Observation] = Field(default_factory=list)
    contradicting_observations: list[Observation] = Field(default_factory=list)
    navigation_hints: list[Observation] = Field(default_factory=list)
    compatible_groups: list[list[str]] = Field(default_factory=list)

    @field_validator("status")
    @classmethod
    def _status_known(cls, value: str) -> str:
        if value not in STATUSES:
            raise ValueError(f"неизвестный статус: {value}")
        return value


class HumanDecision(StrictModel):
    status: Status
    author_id: str
    decided_at: str
    rationale: str
    revision: int = 1


class CriterionResult(StrictModel):
    criterion_id: str
    title: str = ""
    statement: str = ""
    applicability: Applicability
    auto_assessment: AutoAssessment
    human_decision: HumanDecision | None = None


class CoverageSummary(StrictModel):
    pages_fetched: int
    pages_failed: int
    pages_skipped_robots: int
    limits_hit: list[str]
    coverage_gaps: list[str]
    parse_issues: list[str]
    static_mode_note: str = (
        "Статический режим: JavaScript, поиск и формы не проверялись."
    )


class Denominators(StrictModel):
    total_criteria: int
    applicable: int
    confirmed: int
    contradicted: int
    insufficient: int
    not_applicable: int
    technical_error: int
    incomplete_coverage: int
    human_decided: int


class EvaluationOutput(StrictModel):
    engine_version: str
    profile_id: str
    profile_version: str
    criteria_results: list[CriterionResult]
    coverage: CoverageSummary
    denominators: Denominators
