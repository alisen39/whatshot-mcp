from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from whatshot_mcp.backend import BackendClient
from whatshot_mcp.contracts.v1 import (
    AiTimelineQuery,
    BackendErrorCode,
    CategoryCurrentRequest,
    CoverageQuery,
    CurrentRequest,
    EntityFollowRequest,
    HistoryQuery,
    HistorySearchQuery,
    HotEventDetailQuery,
    HotEventsQuery,
    NavigationQuery,
    SourceListQuery,
    SubscriptionCreateRequest,
    SubscriptionInboxQuery,
    SubscriptionPreviewRequest,
    SubscriptionUpdateRequest,
    TrendQuery,
)
from whatshot_mcp.errors import (
    BackendAPIError,
    BackendBoardKeyVersionError,
    BackendProtocolError,
    BackendTransportError,
    UnsupportedCapability,
)

ROOT = Path(__file__).resolve().parents[1]


def _fixture(name: str) -> dict[str, Any]:
    path = ROOT / "contracts" / "fixtures" / "v1" / name
    return json.loads(path.read_text(encoding="utf-8"))


def _meta(request_id: str) -> dict[str, str]:
    return {"requestId": request_id, "contractVersion": "1"}


def _success(data: dict[str, Any], request_id: str = "test") -> dict[str, Any]:
    return {"data": data, "meta": _meta(request_id)}


def _capabilities(
    *,
    batch_current: bool = True,
    history: bool = False,
    navigation: bool = False,
    hot_events: bool = False,
    ai_timeline: bool = False,
    subscriptions: bool = False,
) -> dict[str, Any]:
    payload = _fixture("capabilities-current.json")
    payload["data"]["features"]["batchCurrent"] = batch_current
    payload["data"]["features"]["navigation"] = navigation
    if hot_events:
        payload["data"]["features"]["hotEvents"] = True
    if ai_timeline:
        payload["data"]["features"]["aiTimeline"] = True
    if subscriptions:
        payload["data"]["features"]["subscriptions"] = True
    if history:
        payload["data"]["profiles"].append("history-read")
        for feature in ("history", "historySearch", "trendSeries", "coverage"):
            payload["data"]["features"][feature] = True
    return payload


def test_capabilities_are_cached_and_can_be_refreshed() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        assert request.url.path == "/api/v1/capabilities"
        assert request.headers["x-whatshot-capabilities-version"] == "1.1"
        calls += 1
        return httpx.Response(200, json=_capabilities())

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            first, second = await asyncio.gather(
                client.get_capabilities(), client.get_capabilities()
            )
            assert first.backend.name == "whatshot-local"
            assert second == first
            assert calls == 1
            await client.get_capabilities(force_refresh=True)
            assert calls == 2

    asyncio.run(scenario())


def test_frozen_capabilities_do_not_change_until_process_restart() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_capabilities())

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            snapshot = await client.get_capabilities(force_refresh=True)
            client.freeze_capabilities(snapshot)
            assert await client.get_capabilities(force_refresh=True) is snapshot
            assert await client.get_capabilities() is snapshot
            assert calls == 1

    asyncio.run(scenario())


def test_authorization_is_header_only_and_contract_models_are_used() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.headers["user-agent"].startswith("whatshot-mcp/")
        assert request.headers["authorization"] == "Bearer super-secret"
        if request.url.path.endswith("/capabilities"):
            assert (
                request.headers["x-whatshot-tool-name"] == "whatshot_get_capabilities"
            )
        else:
            assert request.headers["x-whatshot-tool-name"] == "whatshot_get_current"
        assert "super-secret" not in str(request.url)
        assert b"super-secret" not in request.content
        if request.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=_capabilities())
        assert request.url.path.endswith("/current")
        assert json.loads(request.content) == {
            "site": "weibo",
            "boardKey": None,
            "freshness": "prefer_cache",
            "limit": 1,
        }
        return httpx.Response(
            200,
            json=_success(
                {
                    "site": "weibo",
                    "boardKey": "default",
                    "kind": "hotlist",
                    "title": "微博热搜",
                    "type": "热搜榜",
                    "updateTime": "2026-08-13T00:00:00Z",
                    "observedAt": "2026-08-13T00:00:01Z",
                    "sourceMode": "memory_cache",
                    "items": [
                        {
                            "itemId": "1",
                            "rank": 1,
                            "title": "示例",
                            "url": "https://example.test/1",
                            "mobileUrl": None,
                            "hot": 123,
                            "description": None,
                            "publishedAt": None,
                            "extra": {},
                        }
                    ],
                }
            ),
        )

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            api_key="super-secret",
            transport=httpx.MockTransport(handler),
        ) as client:
            result = await client.get_current(CurrentRequest(site="weibo", limit=1))
            assert result.board_key == "default"
            assert result.items[0].title == "示例"
            assert len(requests) == 2

    asyncio.run(scenario())


def test_static_and_request_scoped_api_keys_are_mutually_exclusive() -> None:
    with pytest.raises(ValueError, match="mutually exclusive"):
        BackendClient(
            "http://127.0.0.1:6690/api/v1",
            api_key="static",
            api_key_provider=lambda: "request-scoped",
        )


def test_source_query_and_path_follow_contract() -> None:
    seen_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.raw_path.decode())
        if request.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=_capabilities())
        if request.url.path.endswith("/sources"):
            assert dict(request.url.params) == {"kind": "hotlist", "limit": "10"}
            return httpx.Response(
                200,
                json=_success(
                    {
                        "sources": [
                            {
                                "site": "weibo",
                                "title": "微博",
                                "description": None,
                                "kinds": ["hotlist"],
                                "boardCount": 1,
                                "enabled": True,
                                "capabilities": ["current"],
                            }
                        ],
                        "nextCursor": None,
                        "truncated": False,
                    }
                ),
            )
        return httpx.Response(
            200,
            json=_success(
                {
                    "site": "site/name",
                    "title": "测试",
                    "description": None,
                    "kinds": ["hotlist"],
                    "dimensions": [],
                    "boards": [],
                }
            ),
        )

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            listed = await client.list_sources(
                SourceListQuery(kind="hotlist", limit=10)
            )
            assert listed.sources[0].site == "weibo"
            detail = await client.get_source_schema("site/name")
            assert detail.site == "site/name"
        assert any("sources/site%2Fname" in path for path in seen_paths)

    asyncio.run(scenario())


def test_stable_error_envelope_is_preserved_without_transport_details() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json=_fixture("error-unknown-source.json"))

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(BackendAPIError) as raised:
                await client.get_capabilities()
        error = raised.value
        assert error.code is BackendErrorCode.UNKNOWN_SOURCE
        assert error.status_code == 404
        assert error.request_id == "fixture-error-unknown-source"
        assert str(error) == "UNKNOWN_SOURCE: Unknown source."

    asyncio.run(scenario())


def test_invalid_or_unreachable_backend_is_sanitized() -> None:
    async def malformed() -> None:
        transport = httpx.MockTransport(
            lambda _request: httpx.Response(200, text="not-json")
        )
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            api_key="must-not-leak",
            transport=transport,
        ) as client:
            with pytest.raises(BackendProtocolError) as raised:
                await client.get_capabilities()
        assert "must-not-leak" not in str(raised.value)

    async def unreachable() -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("contains must-not-leak", request=request)

        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            api_key="must-not-leak",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(BackendTransportError) as raised:
                await client.get_capabilities()
        assert (
            str(raised.value)
            == "UPSTREAM_UNAVAILABLE: WhatsHot Backend is unavailable."
        )

    async def timed_out() -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("contains must-not-leak", request=request)

        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            api_key="must-not-leak",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(BackendTransportError) as raised:
                await client.get_capabilities()
        assert raised.value.retryable is True
        assert str(raised.value).startswith(
            "UPSTREAM_UNAVAILABLE: WhatsHot Backend did not respond in time"
        )
        assert "must-not-leak" not in str(raised.value)

    asyncio.run(malformed())
    asyncio.run(timed_out())
    asyncio.run(unreachable())


def test_capability_gating_happens_before_unsupported_endpoint_call() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json=_capabilities(batch_current=False))

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(UnsupportedCapability) as raised:
                await client.require_capability("batchCurrent")
        assert raised.value.code is BackendErrorCode.CAPABILITY_UNAVAILABLE
        assert raised.value.details == {"capability": "batchCurrent"}
        assert paths == ["/api/v1/capabilities"]

    asyncio.run(scenario())


def test_history_endpoints_use_contract_queries_and_preserve_cursor() -> None:
    seen: list[tuple[str, dict[str, str]]] = []
    opaque_cursor = "opaque+/= cursor"

    def history_page() -> dict[str, Any]:
        return _success(
            {
                "items": [
                    {
                        "kind": "hotlist",
                        "site": "weibo",
                        "boardKey": "default",
                        "evidenceId": "capture-1:item-1",
                        "itemId": "item-1",
                        "captureId": "capture-1",
                        "title": "历史证据",
                        "url": "https://example.test/item-1",
                        "description": None,
                        "rank": 1,
                        "hot": 100,
                        "updateTime": "2026-08-13T00:00:00Z",
                        "observedAt": "2026-08-13T00:00:01Z",
                        "firstSeenAt": None,
                        "lastSeenAt": None,
                        "publishedAt": None,
                    }
                ],
                "nextCursor": "next-opaque",
                "truncated": True,
                "asOf": "2026-08-13T00:00:02Z",
                "coverage": {
                    "historyEnabled": True,
                    "earliestAvailableAt": "2026-08-01T00:00:00Z",
                    "latestAvailableAt": "2026-08-13T00:00:00Z",
                    "configuredSites": ["weibo"],
                    "complete": True,
                    "limitations": [],
                },
            }
        )

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, dict(request.url.params)))
        if request.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=_capabilities(history=True))
        if request.url.path.endswith("/history/trends"):
            return httpx.Response(
                200,
                json=_success(
                    {
                        "site": "weibo",
                        "boardKey": "default",
                        "itemId": "item-1",
                        "bucket": "1h",
                        "series": [
                            {
                                "bucketStart": "2026-08-13T00:00:00Z",
                                "bestRank": 1,
                                "worstRank": 2,
                                "averageRank": 1.5,
                                "minHot": 90,
                                "maxHot": 100,
                                "samples": 2,
                            }
                        ],
                        "coverage": {
                            "historyEnabled": True,
                            "complete": True,
                            "limitations": [],
                        },
                    }
                ),
            )
        if request.url.path.endswith("/coverage"):
            return httpx.Response(
                200,
                json=_success(
                    {
                        "historyEnabled": True,
                        "earliestAvailableAt": "2026-08-01T00:00:00Z",
                        "latestAvailableAt": "2026-08-13T00:00:00Z",
                        "configuredSites": ["weibo"],
                        "complete": True,
                        "limitations": [],
                    }
                ),
            )
        return httpx.Response(200, json=history_page())

    async def scenario() -> None:
        since = datetime(2026, 8, 1, tzinfo=UTC)
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            page = await client.query_history(
                HistoryQuery(
                    site="weibo",
                    board_key="default",
                    since=since,
                    limit=10,
                    cursor=opaque_cursor,
                )
            )
            searched = await client.search_history(
                HistorySearchQuery(keyword="OpenAI", cursor=opaque_cursor)
            )
            trend = await client.get_trend_series(
                TrendQuery(
                    site="weibo",
                    board_key="default",
                    item_id="item-1",
                )
            )
            coverage = await client.get_data_coverage(CoverageQuery(site="weibo"))
        assert page.next_cursor == "next-opaque"
        assert page.items[0].evidence_id == "capture-1:item-1"
        assert searched.as_of.isoformat().startswith("2026-08-13")
        assert trend.series[0].samples == 2
        assert coverage.history_enabled is True

    asyncio.run(scenario())

    by_path = {path: params for path, params in seen}
    assert by_path["/api/v1/history"]["cursor"] == opaque_cursor
    assert by_path["/api/v1/history"]["boardKey"] == "default"
    assert by_path["/api/v1/history"]["since"] == "2026-08-01T00:00:00Z"
    assert by_path["/api/v1/history/search"]["cursor"] == opaque_cursor
    assert by_path["/api/v1/history/search"]["keyword"] == "OpenAI"
    assert by_path["/api/v1/history/trends"]["itemId"] == "item-1"
    assert by_path["/api/v1/coverage"] == {"site": "weibo"}


def test_history_capability_gating_avoids_endpoint_call() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json=_capabilities())

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(UnsupportedCapability) as raised:
                await client.query_history(HistoryQuery(cursor="opaque"))
        assert raised.value.capability == "history"

    asyncio.run(scenario())
    assert paths == ["/api/v1/capabilities"]


def test_navigation_endpoints_use_contract_queries_and_body() -> None:
    seen: list[tuple[str, str, dict[str, str], dict[str, Any] | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        seen.append((request.method, request.url.path, dict(request.url.params), body))
        if request.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=_capabilities(navigation=True))
        if request.url.path.endswith("/navigation"):
            assert request.headers["x-whatshot-tool-name"] == "whatshot_list_navigation"
            return httpx.Response(200, json=_fixture("navigation-page.json"))
        assert request.url.path.endswith("/category/current")
        assert (
            request.headers["x-whatshot-tool-name"]
            == "whatshot_fetch_category_hotlists"
        )
        return httpx.Response(200, json=_fixture("category-current.json"))

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            navigation = await client.list_navigation(
                NavigationQuery(category="tech", cursor="opaque+/= cursor", limit=10)
            )
            category = await client.fetch_category_hotlists(
                CategoryCurrentRequest(
                    category="tech",
                    freshness="live",
                    limit_sites=2,
                    limit_per_board=3,
                )
            )
        assert navigation.entries[0].site == "github"
        assert category.results[0].board_key == "default"

    asyncio.run(scenario())

    by_path = {path: (method, params, body) for method, path, params, body in seen}
    assert by_path["/api/v1/navigation"] == (
        "GET",
        {"category": "tech", "cursor": "opaque+/= cursor", "limit": "10"},
        None,
    )
    assert by_path["/api/v1/category/current"] == (
        "POST",
        {},
        {
            "category": "tech",
            "freshness": "live",
            "limitSites": 2,
            "limitPerBoard": 3,
        },
    )


def test_navigation_capability_gating_avoids_endpoint_call() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json=_capabilities(navigation=False))

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(UnsupportedCapability) as raised:
                await client.list_navigation(NavigationQuery())
        assert raised.value.capability == "navigation"

    asyncio.run(scenario())
    assert paths == ["/api/v1/capabilities"]


def test_capabilities_reports_board_key_version_mismatch_separately() -> None:
    payload = _capabilities()
    payload["data"]["boardKeyVersion"] = 2

    async def scenario() -> None:
        transport = httpx.MockTransport(
            lambda _request: httpx.Response(200, json=payload)
        )
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1", transport=transport
        ) as client:
            with pytest.raises(BackendBoardKeyVersionError):
                await client.get_capabilities()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("status_code", "error_code", "retryable", "details"),
    [
        (
            429,
            BackendErrorCode.DAILY_QUOTA_EXCEEDED,
            True,
            {"dailyLimit": 500, "resetsAt": "2026-12-19T16:00:00Z"},
        ),
        (
            403,
            BackendErrorCode.QUOTA_EXCEEDED,
            False,
            {"resource": "keyword_rules", "limit": 5},
        ),
        (404, BackendErrorCode.NOT_FOUND, False, {"eventId": "evt_missing"}),
        (409, BackendErrorCode.CONFLICT, False, {"presetKey": "ai_releases"}),
        (
            403,
            BackendErrorCode.INSUFFICIENT_SCOPE,
            False,
            {"requiredScope": "subscriptions:write"},
        ),
    ],
)
def test_v05_backend_error_codes_are_preserved_as_api_errors(
    status_code: int,
    error_code: BackendErrorCode,
    retryable: bool,
    details: dict[str, Any],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/capabilities"):
            return httpx.Response(200, json=_capabilities(subscriptions=True))
        return httpx.Response(
            status_code,
            json={
                "error": {
                    "code": error_code.value,
                    "message": f"Denied: {error_code.value}",
                    "retryable": retryable,
                    "details": details,
                },
                "meta": _meta("err-req"),
            },
        )

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(BackendAPIError) as raised:
                await client.list_subscriptions()
        assert raised.value.code is error_code
        assert raised.value.status_code == status_code
        assert raised.value.retryable is retryable
        assert raised.value.details == details

    asyncio.run(scenario())


def test_v05_hot_events_timeline_and_subscription_endpoints() -> None:
    seen: list[tuple[str, str, dict[str, str], dict[str, Any] | None, str]] = []
    sample_rule = {
        "id": 7,
        "kind": "keyword",
        "name": "AI Watch",
        "includeTerms": ["DeepSeek"],
        "excludeTerms": ["rumor"],
        "importanceThreshold": "important",
        "channelIds": [1],
        "enabled": True,
        "hitCount7d": 3,
        "noiseCount7d": 5,
        "createdAt": "2026-12-18T00:00:00Z",
        "updatedAt": "2026-12-18T00:00:00Z",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        tool_name = request.headers["x-whatshot-tool-name"]
        seen.append(
            (
                request.method,
                request.url.raw_path.decode(),
                dict(request.url.params),
                body,
                tool_name,
            )
        )
        path = request.url.path
        if path.endswith("/capabilities"):
            assert request.headers["x-whatshot-capabilities-version"] == "1.1"
            return httpx.Response(
                200,
                json=_capabilities(
                    hot_events=True, ai_timeline=True, subscriptions=True
                ),
            )
        if path.endswith("/hot-events"):
            return httpx.Response(
                200,
                json=_success(
                    {
                        "board": "ai-tech",
                        "mode": "history",
                        "date": "2026-12-18",
                        "totalCount": 0,
                        "items": [],
                    }
                ),
            )
        if "/hot-events/" in path:
            return httpx.Response(
                200,
                json=_success(
                    {
                        "eventId": "evt/1",
                        "requestedId": "evt/1",
                        "title": "Event One",
                        "isAi": True,
                        "firstSeenAt": "2026-12-18T00:00:00Z",
                        "lastSeenAt": "2026-12-18T01:00:00Z",
                    }
                ),
            )
        if path.endswith("/milestones"):
            return httpx.Response(
                200, json=_success({"items": [], "nextCursor": None})
            )
        if "/milestones/" in path:
            return httpx.Response(
                200,
                json=_success(
                    {
                        "id": "ms/1",
                        "title": "Milestone One",
                        "importance": "major",
                        "region": "intl",
                        "label": "official",
                        "tier": "tier1",
                        "status": "official",
                        "sourceKind": "official",
                        "occurredAt": "2026-12-18T00:00:00Z",
                        "sources": [],
                    }
                ),
            )
        if path.endswith("/me/subscriptions") and request.method == "GET":
            return httpx.Response(
                200,
                json=_success(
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
                            "presets": 0,
                            "keywordRules": 1,
                            "entityFollows": 0,
                            "webhookChannels": 0,
                            "emailChannels": 0,
                            "webhookDeliveriesToday": 0,
                        },
                        "presetsCatalog": [],
                        "subscriptions": [sample_rule],
                        "channels": [],
                    }
                ),
            )
        if path.endswith("/me/subscriptions/inbox"):
            return httpx.Response(
                200,
                json=_success(
                    {
                        "items": [],
                        "nextAfterId": 10,
                        "hasMore": False,
                        "todayNoiseCount": 2,
                        "todayNoiseSamples": [],
                    }
                ),
            )
        if path.endswith("/me/subscriptions/preview"):
            return httpx.Response(
                200,
                json=_success(
                    {
                        "matchedEventCount": 2,
                        "filteredNoiseCount": 4,
                        "windowDays": 7,
                        "samples": [],
                        "noiseSamples": [],
                    }
                ),
            )
        if path.endswith("/me/subscriptions") and request.method == "POST":
            return httpx.Response(200, json=_success(sample_rule))
        if path.endswith("/me/subscriptions/7") and request.method == "PATCH":
            return httpx.Response(
                200, json=_success({**sample_rule, "enabled": False})
            )
        if path.endswith("/me/subscriptions/7") and request.method == "DELETE":
            return httpx.Response(
                200, json=_success({"deleted": True, "subscriptionId": 7})
            )
        if path.endswith("/me/subscriptions/follows") and request.method == "POST":
            return httpx.Response(
                200,
                json=_success(
                    {
                        **sample_rule,
                        "id": 9,
                        "kind": "entity",
                        "entityType": "event",
                        "entityId": "evt/1",
                    }
                ),
            )
        if "/me/subscriptions/follows/" in path and request.method == "DELETE":
            return httpx.Response(
                200,
                json=_success(
                    {"unfollowed": True, "entityType": "event", "entityId": "evt/1"}
                ),
            )
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            board = await client.get_hot_events(
                HotEventsQuery(board="ai-tech", day=date(2026, 12, 18), limit=10)
            )
            detail = await client.get_event_detail(
                HotEventDetailQuery(
                    event_id="evt/1", include_series=True, series_hours=48
                )
            )
            timeline = await client.list_ai_timeline(
                AiTimelineQuery(org="openai", open_weights=True, year=2026, limit=5)
            )
            milestone = await client.get_ai_milestone_detail("ms/1")
            overview = await client.list_subscriptions()
            inbox = await client.get_subscription_inbox(
                SubscriptionInboxQuery(
                    after_id=5,
                    since=datetime(2026, 12, 18, tzinfo=UTC),
                    importance="major",
                    subscription_id=7,
                    limit=10,
                )
            )
            preview = await client.preview_subscription(
                SubscriptionPreviewRequest(
                    kind="keyword",
                    include_terms=["DeepSeek"],
                    importance_threshold="important",
                )
            )
            created = await client.create_subscription(
                SubscriptionCreateRequest(
                    kind="keyword",
                    name="AI Watch",
                    include_terms=["DeepSeek"],
                    exclude_terms=["rumor"],
                    channel_ids=[1],
                )
            )
            updated = await client.update_subscription(
                7, SubscriptionUpdateRequest(enabled=False, exclude_terms=[])
            )
            deleted = await client.delete_subscription(7)
            followed = await client.follow_entity(
                EntityFollowRequest(entity_type="event", entity_id="evt/1")
            )
            unfollowed = await client.unfollow_entity(
                EntityFollowRequest(entity_type="event", entity_id="evt/1")
            )

        assert board.board == "ai-tech"
        assert detail.event_id == "evt/1"
        assert timeline.items == []
        assert milestone.id == "ms/1"
        assert overview.subscriptions[0].hit_count_7d == 3
        assert inbox.next_after_id == 10
        assert preview.matched_event_count == 2
        assert created.id == 7
        assert updated.enabled is False
        assert deleted.deleted is True
        assert followed.entity_id == "evt/1"
        assert unfollowed.unfollowed is True

    asyncio.run(scenario())

    by_tool = {tool: (method, raw_path, params, body) for method, raw_path, params, body, tool in seen}
    assert by_tool["whatshot_get_hot_events"][:3] == (
        "GET",
        "/api/v1/hot-events?board=ai-tech&day=2026-12-18&limit=10",
        {"board": "ai-tech", "day": "2026-12-18", "limit": "10"},
    )
    assert by_tool["whatshot_get_event_detail"][:3] == (
        "GET",
        "/api/v1/hot-events/evt%2F1?includeSeries=true&seriesHours=48",
        {"includeSeries": "true", "seriesHours": "48"},
    )
    assert by_tool["whatshot_list_ai_timeline"][2] == {
        "org": "openai",
        "importance": "major",
        "year": "2026",
        "openWeights": "true",
        "limit": "5",
    }
    assert by_tool["whatshot_get_ai_milestone_detail"][1] == "/api/v1/milestones/ms%2F1"
    assert by_tool["whatshot_get_subscription_inbox"][2] == {
        "afterId": "5",
        "since": "2026-12-18T00:00:00Z",
        "importance": "major",
        "subscriptionId": "7",
        "limit": "10",
    }
    # PATCH omits None fields while retaining explicit False and []
    assert by_tool["whatshot_update_subscription"] == (
        "PATCH",
        "/api/v1/me/subscriptions/7",
        {},
        {"excludeTerms": [], "enabled": False},
    )
    assert by_tool["whatshot_delete_subscription"][:2] == (
        "DELETE",
        "/api/v1/me/subscriptions/7",
    )
    assert by_tool["whatshot_unfollow_entity"][:2] == (
        "DELETE",
        "/api/v1/me/subscriptions/follows/event/evt%2F1",
    )


def test_v05_capability_gating_avoids_endpoint_calls() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json=_capabilities())

    async def scenario() -> None:
        async with BackendClient(
            "http://127.0.0.1:6690/api/v1",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(UnsupportedCapability) as e1:
                await client.get_hot_events(HotEventsQuery())
            with pytest.raises(UnsupportedCapability) as e2:
                await client.list_ai_timeline(AiTimelineQuery())
            with pytest.raises(UnsupportedCapability) as e3:
                await client.list_subscriptions()
        assert e1.value.capability == "hotEvents"
        assert e2.value.capability == "aiTimeline"
        assert e3.value.capability == "subscriptions"

    asyncio.run(scenario())
    assert paths == ["/api/v1/capabilities"]
