"""Personal event subscription, inbox, and entity follow models for Contract v1."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from whatshot_mcp.contracts.v1.common import ContractModel

ImportanceThreshold = Literal["major", "important", "digest"]
SubscriptionKind = Literal["preset", "keyword", "entity"]
EntityType = Literal["event", "milestone"]


class SubscriptionPlanInfo(ContractModel):
    code: str
    label: str
    expires_at: AwareDatetime | None = None


class SubscriptionQuotaInfo(ContractModel):
    max_presets: int
    max_keyword_rules: int
    max_include_terms: int
    max_exclude_terms: int
    max_entity_follows: int
    max_webhook_channels: int
    max_webhook_deliveries_per_day: int
    max_email_channels: int


class SubscriptionUsageInfo(ContractModel):
    presets: int
    keyword_rules: int
    entity_follows: int
    webhook_channels: int
    email_channels: int
    webhook_deliveries_today: int


class SubscriptionPresetInfo(ContractModel):
    preset_key: str
    name: str
    description: str
    default_threshold: ImportanceThreshold


class SubscriptionChannelSummary(ContractModel):
    id: int
    channel_type: str
    name: str
    target_masked: str
    status: str
    digest_schedule: str | None = None
    quiet_hours_enabled: bool


class SubscriptionRuleItem(ContractModel):
    id: int
    kind: SubscriptionKind
    name: str
    prompt_text: str | None = None
    preset_key: str | None = None
    entity_type: EntityType | None = None
    entity_id: str | None = None
    include_terms: list[str] = Field(default_factory=list)
    exclude_terms: list[str] = Field(default_factory=list)
    importance_threshold: ImportanceThreshold
    channel_ids: list[int] = Field(default_factory=list)
    enabled: bool
    # Pydantic to_camel() turns "hit_count_7d" into "hitCount7D"; Cloud emits "hitCount7d".
    hit_count_7d: int = Field(default=0, alias="hitCount7d")
    noise_count_7d: int = Field(default=0, alias="noiseCount7d")
    created_at: AwareDatetime | None = None
    updated_at: AwareDatetime | None = None


class SubscriptionsOverviewData(ContractModel):
    plan: SubscriptionPlanInfo
    quota: SubscriptionQuotaInfo
    usage: SubscriptionUsageInfo
    presets_catalog: list[SubscriptionPresetInfo]
    subscriptions: list[SubscriptionRuleItem]
    channels: list[SubscriptionChannelSummary]


class SubscriptionInboxQuery(ContractModel):
    after_id: Annotated[int | None, Field(strict=True, ge=0)] = None
    since: AwareDatetime | None = None
    until: AwareDatetime | None = None
    importance: ImportanceThreshold | None = None
    subscription_id: Annotated[int | None, Field(strict=True, ge=1)] = None
    limit: Annotated[int, Field(strict=True, ge=1, le=50)] = 20


class SubscriptionInboxItem(ContractModel):
    id: int
    progress_id: int
    subscription_id: int | None = None
    subscription_name: str
    source_kind: str
    title: str
    summary: str
    url: str
    importance_level: ImportanceThreshold
    importance_reason: str
    source_names: list[str] = Field(default_factory=list)
    occurred_at: AwareDatetime | None = None
    created_at: AwareDatetime


class SubscriptionNoiseSample(ContractModel):
    id: int
    title: str
    reason: str
    subscription_name: str
    created_at: AwareDatetime


class SubscriptionInboxData(ContractModel):
    items: list[SubscriptionInboxItem]
    next_after_id: int | None = None
    has_more: bool
    today_noise_count: int
    today_noise_samples: list[SubscriptionNoiseSample] = Field(default_factory=list)


class SubscriptionPreviewRequest(ContractModel):
    kind: Literal["preset", "keyword"] = "keyword"
    preset_key: str | None = None
    include_terms: list[str] = Field(default_factory=list)
    exclude_terms: list[str] = Field(default_factory=list)
    importance_threshold: ImportanceThreshold = "important"


class SubscriptionPreviewSample(ContractModel):
    title: str
    importance_level: ImportanceThreshold
    reason: str
    url: str
    occurred_at: AwareDatetime


class SubscriptionPreviewNoiseSample(ContractModel):
    title: str
    reason: str


class SubscriptionPreviewData(ContractModel):
    matched_event_count: int
    filtered_noise_count: int
    window_days: int
    preset_label: str | None = None
    samples: list[SubscriptionPreviewSample] = Field(default_factory=list)
    noise_samples: list[SubscriptionPreviewNoiseSample] = Field(default_factory=list)


class SubscriptionCreateRequest(ContractModel):
    kind: Literal["preset", "keyword"]
    name: str | None = None
    preset_key: str | None = None
    include_terms: list[str] = Field(default_factory=list)
    exclude_terms: list[str] = Field(default_factory=list)
    importance_threshold: ImportanceThreshold = "important"
    channel_ids: list[int] = Field(default_factory=list)
    enabled: bool = True


class SubscriptionUpdateRequest(ContractModel):
    name: str | None = None
    include_terms: list[str] | None = None
    exclude_terms: list[str] | None = None
    importance_threshold: ImportanceThreshold | None = None
    channel_ids: list[int] | None = None
    enabled: bool | None = None


class SubscriptionUpdateInput(SubscriptionUpdateRequest):
    subscription_id: Annotated[int, Field(strict=True, ge=1)]


class SubscriptionDeleteInput(ContractModel):
    subscription_id: Annotated[int, Field(strict=True, ge=1)]


class SubscriptionDeleteData(ContractModel):
    deleted: bool
    subscription_id: int


class EntityFollowRequest(ContractModel):
    entity_type: EntityType
    entity_id: Annotated[str, Field(min_length=1, max_length=120)]


class EntityUnfollowData(ContractModel):
    unfollowed: bool
    entity_type: EntityType
    entity_id: str
