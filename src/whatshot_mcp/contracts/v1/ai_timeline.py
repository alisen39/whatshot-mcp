"""AI model release timeline and milestone detail models for Contract v1."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from whatshot_mcp.contracts.v1.common import ContractModel


class AiTimelineQuery(ContractModel):
    label: str | None = None
    source: Literal["official", "media"] | None = None
    org: str | None = None
    region: Literal["cn", "intl", "mixed", "unknown"] | None = None
    importance: Literal["major", "all"] = "major"
    year: Annotated[int | None, Field(strict=True, ge=2010, le=2100)] = None
    open_weights: bool | None = None
    cursor: str | None = None
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 30


class AiMilestoneDetailQuery(ContractModel):
    milestone_id: Annotated[str, Field(min_length=1, max_length=120)]


class AiMilestoneOrg(ContractModel):
    id: str
    name: str


class AiMilestoneItem(ContractModel):
    id: str
    title: str
    title_en: str | None = None
    summary: str | None = None
    model_name: str | None = None
    open_weights: bool | None = None
    importance: str
    orgs: list[AiMilestoneOrg] = Field(default_factory=list)
    region: str
    label: str
    tier: str
    status: str
    source_kind: Literal["official", "media"]
    occurred_at: AwareDatetime
    official_at: AwareDatetime | None = None
    first_reported_at: AwareDatetime | None = None
    confirmed_at: AwareDatetime | None = None
    status_changed_at: AwareDatetime | None = None
    corrected_at: AwareDatetime | None = None
    official_url: str | None = None
    sources_count: int = 0
    outlets: list[str] = Field(default_factory=list)
    updated_at: AwareDatetime | None = None


class AiTimelinePageData(ContractModel):
    items: list[AiMilestoneItem]
    next_cursor: str | None = None


class AiMilestoneSourceItem(ContractModel):
    id: int
    channel: str
    site: str | None = None
    name: str | None = None
    title: str
    url: str
    published_at: AwareDatetime | None = None
    first_seen_at: AwareDatetime | None = None
    claim: str | None = None
    origin: str | None = None
    tier: str


class AiMilestoneDetailData(AiMilestoneItem):
    claims: list[str] = Field(default_factory=list)
    redirected_from: str | None = None
    sources: list[AiMilestoneSourceItem] = Field(default_factory=list)
