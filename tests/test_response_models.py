from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from whatshot_mcp.contracts.v1 import (
    AiMilestoneDetailData,
    AiTimelinePageData,
    AiTimelineQuery,
    CategoryCurrentData,
    CategoryCurrentRequest,
    Coverage,
    CurrentData,
    EntityFollowRequest,
    EntityUnfollowData,
    HistoryPageData,
    HotEventDetailData,
    HotEventDetailQuery,
    HotEventsBoardData,
    HotEventsQuery,
    ItemKind,
    NavigationData,
    NavigationQuery,
    SourceDetail,
    SourceMode,
    SubscriptionCreateRequest,
    SubscriptionDeleteData,
    SubscriptionInboxData,
    SubscriptionInboxQuery,
    SubscriptionPreviewData,
    SubscriptionRuleItem,
    SubscriptionsOverviewData,
    SubscriptionUpdateRequest,
    SuccessEnvelope,
)

NOW = datetime(2026, 8, 13, tzinfo=UTC)


def test_current_response_serializes_contract_aliases() -> None:
    data = CurrentData(
        site="weibo",
        board_key="hot",
        kind=ItemKind.HOTLIST,
        title="微博",
        type="热搜榜",
        update_time=NOW,
        observed_at=NOW,
        source_mode=SourceMode.DATABASE,
        items=[{"item_id": "1", "rank": 1, "title": "示例"}],
    )
    response = SuccessEnvelope[CurrentData](
        data=data,
        meta={"request_id": "current-1"},
    )

    payload = response.model_dump(mode="json")

    assert payload["data"]["boardKey"] == "hot"
    assert payload["data"]["updateTime"].endswith("Z")
    assert payload["data"]["items"][0]["itemId"] == "1"


def test_history_page_requires_snapshot_and_coverage() -> None:
    page = HistoryPageData(
        items=[],
        truncated=False,
        as_of=NOW,
        coverage=Coverage(history_enabled=True, complete=True),
    )

    assert page.as_of == NOW
    schema = HistoryPageData.model_json_schema(by_alias=True)
    assert {"items", "truncated", "asOf", "coverage"} <= set(schema["required"])


def test_source_schema_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SourceDetail(
            site="weibo",
            title="微博",
            kinds={ItemKind.HOTLIST},
            dimensions=[],
            boards=[],
            database_table="secret",
        )


def test_source_schema_describes_finite_and_dynamic_dimensions() -> None:
    detail = SourceDetail(
        site="weather",
        title="天气预警",
        kinds={ItemKind.HOTLIST},
        dimensions=[
            {
                "key": "type",
                "label": "榜单",
                "location": "path",
                "dynamic": False,
                "options": [{"value": "hot", "label": "热门"}],
            },
            {
                "key": "province",
                "label": "省份",
                "location": "query",
                "dynamic": True,
            },
        ],
        boards=[],
    )

    payload = detail.model_dump(mode="json")
    assert payload["dimensions"][0]["location"] == "path"
    assert payload["dimensions"][1]["dynamic"] is True


def test_timestamps_must_be_timezone_aware() -> None:
    with pytest.raises(ValidationError):
        CurrentData(
            site="weibo",
            board_key="hot",
            kind=ItemKind.HOTLIST,
            title="微博",
            update_time=datetime(2026, 8, 13),
            observed_at=NOW,
            source_mode=SourceMode.LIVE,
            items=[],
        )


def test_navigation_and_category_current_contract_shapes() -> None:
    navigation = NavigationData.model_validate(
        {
            "entries": [
                {
                    "category": "tech",
                    "categoryTitle": "科技",
                    "site": "github",
                    "siteTitle": "GitHub",
                    "kinds": ["hotlist"],
                    "boardCount": 1,
                }
            ],
            "nextCursor": "opaque",
            "truncated": True,
        }
    )
    category = CategoryCurrentData(
        category="tech",
        results=[],
        errors=[],
        truncated=False,
    )

    assert navigation.model_dump(mode="json")["entries"][0]["boardCount"] == 1
    assert category.model_dump(mode="json") == {
        "category": "tech",
        "results": [],
        "errors": [],
        "truncated": False,
    }

    with pytest.raises(ValidationError):
        NavigationQuery(limit=201)
    with pytest.raises(ValidationError):
        CategoryCurrentRequest(category="tech", limit_sites=51)


def test_hot_events_and_ai_timeline_contract_shapes() -> None:
    board = HotEventsBoardData.model_validate(
        {
            "board": "ai-tech",
            "mode": "history",
            "date": "2026-12-18",
            "runId": 42,
            "cutoffAt": "2026-12-18T15:59:59Z",
            "updateTime": "2026-12-18T16:00:00Z",
            "totalCount": 1,
            "items": [
                {
                    "rank": 1,
                    "eventId": "evt_1",
                    "title": "New Model Release",
                    "category": "ai",
                    "isAi": True,
                    "score": 98.5,
                    "sourceCount": 6,
                    "newsOutlets": 3,
                    "memberCount": 10,
                    "newsCount": 4,
                    "bestRank": 1,
                    "durationMinutes": 180,
                    "claims": ["Official release confirmed"],
                    "firstSeenAt": "2026-12-18T08:00:00Z",
                    "contributors": [
                        {"site": "zhihu", "name": "知乎", "rank": 1, "title": "示例"}
                    ],
                }
            ],
        }
    )
    assert board.items[0].event_id == "evt_1"
    assert board.model_dump(mode="json")["items"][0]["firstSeenAt"].endswith("Z")

    detail = HotEventDetailData.model_validate(
        {
            "eventId": "evt_canonical",
            "requestedId": "evt_old",
            "title": "New Model Release",
            "isAi": True,
            "firstSeenAt": "2026-12-18T08:00:00Z",
            "lastSeenAt": "2026-12-18T12:00:00Z",
            "series": [
                {
                    "runId": 10,
                    "at": "2026-12-18T09:00:00Z",
                    "score": 88.0,
                    "aiScore": 92.0,
                    "observed": True,
                    "sourceCount": 5,
                    "generalRank": 2,
                    "aiRank": 1,
                }
            ],
        }
    )
    assert detail.requested_id == "evt_old"
    assert detail.series is not None and detail.series[0].ai_rank == 1

    timeline = AiTimelinePageData.model_validate(
        {
            "items": [
                {
                    "id": "ms_1",
                    "title": "Model X 发布",
                    "titleEn": "Model X Released",
                    "openWeights": True,
                    "importance": "major",
                    "orgs": [{"id": "org_1", "name": "OrgOne"}],
                    "region": "intl",
                    "label": "official",
                    "tier": "tier1",
                    "status": "official",
                    "sourceKind": "official",
                    "occurredAt": "2026-12-18T10:00:00Z",
                    "sourcesCount": 2,
                    "outlets": ["Blog"],
                }
            ],
            "nextCursor": "cursor-2",
        }
    )
    assert timeline.items[0].open_weights is True
    assert timeline.model_dump(mode="json")["nextCursor"] == "cursor-2"

    milestone = AiMilestoneDetailData.model_validate(
        {
            **timeline.items[0].model_dump(mode="json"),
            "claims": ["Weights on Hugging Face"],
            "redirectedFrom": "ms_old",
            "sources": [
                {
                    "id": 1,
                    "channel": "official",
                    "title": "Release post",
                    "url": "https://example.test/release",
                    "tier": "tier1",
                }
            ],
        }
    )
    assert milestone.redirected_from == "ms_old"

    assert HotEventsQuery(day=date(2026, 12, 18)).model_dump(
        mode="json", exclude_none=True
    ) == {"board": "general", "day": "2026-12-18", "limit": 20}
    with pytest.raises(ValidationError):
        HotEventsQuery(limit=61)
    with pytest.raises(ValidationError):
        HotEventDetailQuery(event_id="evt_1", series_hours=169)
    with pytest.raises(ValidationError):
        AiTimelineQuery(year=2009)
    with pytest.raises(ValidationError):
        AiTimelineQuery(limit=101)


def test_subscription_contract_models_and_7d_aliases() -> None:
    rule = SubscriptionRuleItem.model_validate(
        {
            "id": 7,
            "kind": "keyword",
            "name": "AI Models",
            "includeTerms": ["DeepSeek", "OpenAI"],
            "excludeTerms": ["rumor"],
            "importanceThreshold": "important",
            "channelIds": [1],
            "enabled": True,
            "hitCount7d": 5,
            "noiseCount7d": 12,
            "createdAt": "2026-12-18T00:00:00Z",
            "updatedAt": "2026-12-18T01:00:00Z",
        }
    )
    assert rule.hit_count_7d == 5
    assert rule.noise_count_7d == 12
    dumped_rule = rule.model_dump(mode="json")
    assert dumped_rule["hitCount7d"] == 5
    assert dumped_rule["noiseCount7d"] == 12
    assert "hitCount7D" not in dumped_rule
    assert "noiseCount7D" not in dumped_rule

    # Extra unknown fields (such as leaked webhook secrets) must be rejected
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SubscriptionsOverviewData.model_validate(
            {
                "plan": {"code": "beta_free", "label": "Beta Free"},
                "quota": {
                    "maxPresets": 3,
                    "maxKeywordRules": 5,
                    "maxIncludeTerms": 5,
                    "maxExcludeTerms": 5,
                    "maxEntityFollows": 10,
                    "maxWebhookChannels": 2,
                    "maxWebhookDeliveriesPerDay": 20,
                    "maxEmailChannels": 1,
                },
                "usage": {
                    "presets": 1,
                    "keywordRules": 1,
                    "entityFollows": 0,
                    "webhookChannels": 1,
                    "emailChannels": 0,
                    "webhookDeliveriesToday": 0,
                },
                "presetsCatalog": [],
                "subscriptions": [],
                "channels": [
                    {
                        "id": 1,
                        "channelType": "feishu",
                        "name": "Ops",
                        "targetMasked": "https://open.feishu.cn/***",
                        "status": "active",
                        "quietHoursEnabled": False,
                        "webhookSecret": "must-never-appear",
                    }
                ],
            }
        )

    inbox = SubscriptionInboxData.model_validate(
        {
            "items": [
                {
                    "id": 100,
                    "progressId": 200,
                    "subscriptionId": 7,
                    "subscriptionName": "AI Models",
                    "sourceKind": "event",
                    "title": "Major Release",
                    "summary": "Confirmed release",
                    "url": "https://whatshot.top/events/evt_1",
                    "importanceLevel": "major",
                    "importanceReason": "Official release",
                    "sourceNames": ["Zhihu"],
                    "occurredAt": "2026-12-18T08:00:00Z",
                    "createdAt": "2026-12-18T08:05:00Z",
                }
            ],
            "nextAfterId": 100,
            "hasMore": False,
            "todayNoiseCount": 3,
            "todayNoiseSamples": [
                {
                    "id": 99,
                    "title": "Minor rumor",
                    "reason": "Below threshold",
                    "subscriptionName": "AI Models",
                    "createdAt": "2026-12-18T07:00:00Z",
                }
            ],
        }
    )
    assert inbox.next_after_id == 100

    preview = SubscriptionPreviewData.model_validate(
        {
            "matchedEventCount": 4,
            "filteredNoiseCount": 9,
            "windowDays": 7,
            "samples": [
                {
                    "title": "Major Release",
                    "importanceLevel": "major",
                    "reason": "Matched term",
                    "url": "https://whatshot.top/events/evt_1",
                    "occurredAt": "2026-12-18T08:00:00Z",
                }
            ],
            "noiseSamples": [{"title": "Rumor", "reason": "Excluded"}],
        }
    )
    assert preview.window_days == 7

    assert SubscriptionUpdateRequest(enabled=False).model_dump(
        mode="json", exclude_none=True
    ) == {"enabled": False}
    assert SubscriptionDeleteData(deleted=True, subscription_id=7).model_dump(
        mode="json"
    ) == {"deleted": True, "subscriptionId": 7}
    assert EntityUnfollowData(
        unfollowed=True, entity_type="event", entity_id="evt_1"
    ).model_dump(mode="json") == {
        "unfollowed": True,
        "entityType": "event",
        "entityId": "evt_1",
    }
    assert (
        SubscriptionCreateRequest(kind="keyword", include_terms=["AI"]).enabled is True
    )
    assert (
        EntityFollowRequest(entity_type="milestone", entity_id="ms_1").entity_id
        == "ms_1"
    )

    with pytest.raises(ValidationError):
        SubscriptionInboxQuery(limit=51)
    with pytest.raises(ValidationError):
        SubscriptionInboxQuery(after_id="1")  # type: ignore[arg-type]
