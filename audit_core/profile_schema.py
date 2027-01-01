"""Декларативная схема отраслевого профиля. Валидация Pydantic v2."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from audit_core.regex_safety import validate_pattern, validate_xpath

ALLOWED_OPS = {
    "html_xpath_exists",
    "html_xpath_text",
    "text_regex",
    "keyword_proximity",
    "table_columns_match",
    "value_extract",
    "negation_guard",
}
VALUE_TYPES = {
    "money_rub",
    "duration",
    "date",
    "contact_phone",
    "contact_email",
    "boolean_negation",
    "days",
    "text",
}
SOURCE_KINDS = {"HTML", "PDF", "XLSX", "CSV"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TopicHint(Strict):
    url_or_anchor_regex: str
    criteria: list[str] = Field(default_factory=list)

    @field_validator("url_or_anchor_regex")
    @classmethod
    def _rx(cls, value: str) -> str:
        validate_pattern(value)
        return value


class CrawlHints(Strict):
    topics: dict[str, TopicHint] = Field(default_factory=dict)
    excluded_path_regex: str | None = None

    @field_validator("excluded_path_regex")
    @classmethod
    def _ex(cls, value: str | None) -> str | None:
        if value:
            validate_pattern(value)
        return value


class ApplicabilityCondition(Strict):
    criterion_confirmed: str | None = None
    keywords_any: list[str] = Field(default_factory=list)


class ApplicabilitySpec(Strict):
    mode: Literal["always", "conditional"] = "always"
    condition: ApplicabilityCondition | None = None
    not_applicable_if: ApplicabilityCondition | None = None
    incomplete_if_unconfirmed: bool = True
    basis_text: str = "Применимо всегда для публичного сайта организации"


class ExtractorSpec(Strict):
    id: str
    op: str
    pattern: str | None = None
    xpath: str | None = None
    group_a: list[str] = Field(default_factory=list)
    group_b: list[str] = Field(default_factory=list)
    max_chars: int = 160
    columns: dict[str, list[str]] = Field(default_factory=dict)
    value_type: str | None = None
    value_types: dict[str, str] = Field(default_factory=dict)
    field_map: dict[str, str] = Field(default_factory=dict)
    negation_phrases: list[str] = Field(default_factory=list)
    required_fields: list[str] = Field(default_factory=list)

    @field_validator("op")
    @classmethod
    def _op(cls, value: str) -> str:
        if value not in ALLOWED_OPS:
            raise ValueError(f"Оператор не разрешён: {value}")
        return value

    @field_validator("pattern")
    @classmethod
    def _pattern(cls, value: str | None) -> str | None:
        if value:
            validate_pattern(value)
        return value

    @field_validator("xpath")
    @classmethod
    def _xpath(cls, value: str | None) -> str | None:
        if value:
            validate_xpath(value)
        return value

    @field_validator("value_type")
    @classmethod
    def _vt(cls, value: str | None) -> str | None:
        if value and value not in VALUE_TYPES:
            raise ValueError(f"Неизвестный тип значения: {value}")
        return value

    @model_validator(mode="after")
    def _shape(self):
        if self.op == "text_regex" and not self.pattern:
            raise ValueError(f"{self.id}: для text_regex нужен pattern")
        if self.op in {"html_xpath_exists", "html_xpath_text"} and not self.xpath:
            raise ValueError(f"{self.id}: для {self.op} нужен xpath")
        if self.op == "keyword_proximity" and (not self.group_a or not self.group_b):
            raise ValueError(f"{self.id}: для keyword_proximity нужны group_a и group_b")
        if self.op == "table_columns_match" and not self.columns:
            raise ValueError(f"{self.id}: для table_columns_match нужны columns")
        if self.max_chars < 8 or self.max_chars > 2000:
            raise ValueError(f"{self.id}: max_chars вне диапазона")
        for vt in self.value_types.values():
            if vt not in VALUE_TYPES:
                raise ValueError(f"{self.id}: неизвестный тип {vt}")
        return self


class ConflictPolicy(Strict):
    same_object_keys: list[str] = Field(default_factory=lambda: ["service", "unit_or_period"])
    rule: str = "different_values_same_context_is_contradiction"
    different_period_is_compatible: bool = True
    compare_field: str | None = None


class SufficiencySpec(Strict):
    mode: Literal["any", "all"] = "all"
    min_verified_observations: int = 1
    require_coherence_in_single_doc: bool = True
    parts: list[str] = Field(default_factory=list)


class CriterionSpec(Strict):
    criterion_id: str
    title: str
    statement: str
    category: str = "specific"
    applicability: ApplicabilitySpec = Field(default_factory=ApplicabilitySpec)
    allowed_sources: list[str] = Field(default_factory=lambda: ["HTML", "PDF", "XLSX", "CSV"])
    required_fields: list[str] = Field(default_factory=list)
    extractors: list[ExtractorSpec]
    conflict_policy: ConflictPolicy = Field(default_factory=ConflictPolicy)
    sufficiency: SufficiencySpec = Field(default_factory=SufficiencySpec)
    next_action_hint: str = "Сверьте найденные цитаты с исходными документами."
    negation_phrases: list[str] = Field(default_factory=list)

    @field_validator("allowed_sources")
    @classmethod
    def _src(cls, value: list[str]) -> list[str]:
        for item in value:
            if item not in SOURCE_KINDS:
                raise ValueError(f"Неизвестный источник: {item}")
        return value

    @field_validator("criterion_id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not value or not value.replace("_", "").isalnum():
            raise ValueError("criterion_id должен быть идентификатором")
        return value


class Profile(Strict):
    schema_version: str
    profile_id: str
    profile_version: str
    title: str
    description: str = ""
    includes: list[str] = Field(default_factory=list)
    crawl_hints: CrawlHints = Field(default_factory=CrawlHints)
    criteria: list[CriterionSpec] = Field(default_factory=list)
    column_roles: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("schema_version")
    @classmethod
    def _schema(cls, value: str) -> str:
        if value != "1.0":
            raise ValueError("Поддерживается schema_version 1.0")
        return value

    @model_validator(mode="after")
    def _unique(self):
        ids = [c.criterion_id for c in self.criteria]
        if len(ids) != len(set(ids)):
            raise ValueError("Повторяющиеся criterion_id")
        if not self.criteria:
            raise ValueError("Профиль должен содержать хотя бы один критерий")
        return self

    def criterion_map(self) -> dict[str, CriterionSpec]:
        return {c.criterion_id: c for c in self.criteria}
