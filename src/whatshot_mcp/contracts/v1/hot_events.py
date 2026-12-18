"""Hot events board and detail models for Contract v1."""

from __future__ import annotations

from datetime import date as Date
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from whatshot_mcp.contracts.v1.common import ContractModel


class HotEventsQuery(ContractModel):
    board: Literal["general", "ai-tech"] = "general"
    day: Date | None = None
    limit: Annotated[int, Field(strict=True, ge=1, le=60)] = 20


class HotEventDetailQuery(ContractModel):
    event_id: Annotated[str, Field(min_length=1, max_length=120)]
    include_series: bool = False
    series_hours: Annotated[int, Field(strict=True, ge=1, le=168)] = 24


class HotEventContributor(ContractModel):
    site: str
    name: str
    family: str | None = None
    rank: int | None = None
    title: str | None = None
    url: str | None = None


class HotEventSummaryItem(ContractModel):
    rank: int
    event_id: str
    title: str
    category: str | None = None
    is_ai: bool
    score: float
    source_count: int
    news_outlets: int
    member_count: int
    news_count: int
    best_rank: int | None = None
    duration_minutes: int | None = None
    claims: list[str] = Field(default_factory=list)
    first_seen_at: AwareDatetime
    contributors: list[HotEventContributor] = Field(default_factory=list)


class HotEventsBoardData(ContractModel):
    board: Literal["general", "ai-tech"]
    mode: Literal["current", "history"]
    date: str | None = None
    run_id: int | None = None
    cutoff_at: AwareDatetime | None = None
    update_time: AwareDatetime | None = None
    total_count: int
    items: list[HotEventSummaryItem]


class HotEventNewsRef(ContractModel):
    id: str
    title: str
    url: str | None = None
    source: str | None = None
    published_at: AwareDatetime | None = None


class HotEventMemberRef(ContractModel):
    id: int
    title: str
    site: str | None = None
    name: str | None = None
    url: str | None = None
    first_seen_at: AwareDatetime
    last_seen_at: AwareDatetime


class HotEventSeriesPoint(ContractModel):
    run_id: int
    at: AwareDatetime
    score: float
    ai_score: float
    observed: bool
    source_count: int
    general_rank: int | None = None
    ai_rank: int | None = None


class HotEventDetailData(ContractModel):
    event_id: str
    requested_id: str
    title: str
    category: str | None = None
    is_ai: bool
    first_seen_at: AwareDatetime
    last_seen_at: AwareDatetime
    content_changed_at: AwareDatetime | None = None
    score: float | None = None
    ai_score: float | None = None
    general_rank: int | None = None
    ai_rank: int | None = None
    source_count: int = 0
    news_outlets: int = 0
    claims: list[str] = Field(default_factory=list)
    news: list[HotEventNewsRef] = Field(default_factory=list)
    members: list[HotEventMemberRef] = Field(default_factory=list)
    series: list[HotEventSeriesPoint] | None = None
