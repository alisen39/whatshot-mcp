from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
from mcp_types import (
    CLIENT_CAPABILITIES_META_KEY,
    LATEST_PROTOCOL_VERSION,
    PROTOCOL_VERSION_META_KEY,
)

from whatshot_mcp.contracts.v1 import (
    AiMilestoneDetailData,
    AiTimelinePageData,
    BackendCapabilities,
    BackendErrorCode,
    CategoryCurrentData,
    CurrentData,
    EntityUnfollowData,
    HotEventDetailData,
    HotEventsBoardData,
    ItemKind,
    NavigationData,
    SourceMode,
    SubscriptionDeleteData,
    SubscriptionInboxData,
    SubscriptionPreviewData,
    SubscriptionRuleItem,
    SubscriptionsOverviewData,
)
from whatshot_mcp.errors import BackendAPIError, UnsupportedCapability
from whatshot_mcp.server import build_mcp_server, build_streamable_http_app

EXPECTED_NAMES = [
    "whatshot_analyze_hot_event",
    "whatshot_analyze_newsflash_coverage",
    "whatshot_get_capabilities",
    "whatshot_get_current",
    "whatshot_get_current_batch",
    "whatshot_get_data_coverage",
    "whatshot_get_source_schema",
    "whatshot_get_trend_series",
    "whatshot_list_sources",
    "whatshot_query_history",
    "whatshot_search_history",
]

CORE_ONLY_NAMES = [
    "whatshot_get_capabilities",
    "whatshot_get_current",
    "whatshot_get_source_schema",
    "whatshot_list_sources",
]

CLOUD_NAMES = sorted(
    EXPECTED_NAMES + ["whatshot_fetch_category_hotlists", "whatshot_list_navigation"]
)


class StubBackend:
    async def get_capabilities(self) -> BackendCapabilities:
        return BackendCapabilities.model_validate(
            {
                "backend": {"name": "stub", "version": "1"},
                "boardKeyVersion": 1,
                "profiles": ["core-read"],
                "features": {
                    "sources": True,
                    "sourceSchema": True,
                    "current": True,
                    "liveFetch": False,
                    "batchCurrent": False,
                    "history": False,
                    "historySearch": False,
                    "trendSeries": False,
                    "coverage": False,
                    "navigation": False,
                    "semanticSearch": False,
                    "kinds": ["hotlist"],
                },
            }
        )

    async def get_current_batch(self, _request: object) -> object:
        raise UnsupportedCapability("batchCurrent")

    async def query_history(self, _request: object) -> object:
        raise UnsupportedCapability("history")

    async def search_history(self, _request: object) -> object:
        raise UnsupportedCapability("historySearch")

    async def aclose(self) -> None:
        return None


class FullStubBackend(StubBackend):
    async def get_capabilities(self) -> BackendCapabilities:
        return BackendCapabilities.model_validate(
            {
                "backend": {"name": "stub", "version": "1"},
                "boardKeyVersion": 1,
                "profiles": ["core-read", "history-read"],
                "features": {
                    "sources": True,
                    "sourceSchema": True,
                    "current": True,
                    "batchCurrent": True,
                    "history": True,
                    "historySearch": True,
                    "trendSeries": True,
                    "coverage": True,
                    "kinds": ["hotlist", "newsflash"],
                },
            }
        )


class CurrentRecordingBackend(FullStubBackend):
    def __init__(self) -> None:
        self.current_calls: list[object] = []

    async def get_current(self, request: object) -> CurrentData:
        self.current_calls.append(request)
        now = datetime(2026, 8, 13, tzinfo=UTC)
        return CurrentData(
            site=request.site,  # type: ignore[attr-defined]
            board_key=request.board_key or "hot",  # type: ignore[attr-defined]
            kind=ItemKind.HOTLIST,
            title="Example",
            update_time=now,
            observed_at=now,
            source_mode=SourceMode.LIVE,
            items=[],
        )


class NavigationStubBackend(FullStubBackend):
    def __init__(self) -> None:
        self.navigation_calls: list[object] = []
        self.category_calls: list[object] = []

    async def get_capabilities(self) -> BackendCapabilities:
        capabilities = await super().get_capabilities()
        return capabilities.model_copy(
            update={
                "features": capabilities.features.model_copy(
                    update={"navigation": True}
                )
            }
        )

    async def list_navigation(self, query: object) -> NavigationData:
        self.navigation_calls.append(query)
        return NavigationData.model_validate(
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
                "nextCursor": None,
                "truncated": False,
            }
        )

    async def fetch_category_hotlists(self, request: object) -> CategoryCurrentData:
        self.category_calls.append(request)
        return CategoryCurrentData(
            category="tech", results=[], errors=[], truncated=False
        )


def _modern_request(
    method: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    merged = dict(params or {})
    merged["_meta"] = {
        PROTOCOL_VERSION_META_KEY: LATEST_PROTOCOL_VERSION,
        CLIENT_CAPABILITIES_META_KEY: {},
    }
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": merged}


def _modern_headers(method: str, *, name: str | None = None) -> dict[str, str]:
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": LATEST_PROTOCOL_VERSION,
        "Mcp-Method": method,
    }
    if name is not None:
        headers["Mcp-Name"] = name
    return headers


def test_public_mcpserver_catalog_is_frozen_from_deployment_capabilities() -> None:
    async def scenario() -> None:
        backend = StubBackend()
        server = build_mcp_server(  # type: ignore[arg-type]
            backend, await backend.get_capabilities()
        )
        tools = await server.list_tools()
        assert [tool.name for tool in tools] == CORE_ONLY_NAMES
        assert all(
            tool.annotations and tool.annotations.read_only_hint for tool in tools
        )
        assert all(
            tool.meta and tool.meta["top.whatshot/catalogHash"] == server.catalog_hash
            for tool in tools
        )
        assert all(
            tool.meta and "top.whatshot/requiredScopes" in tool.meta for tool in tools
        )

    asyncio.run(scenario())


def test_modern_streamable_http_single_post_and_cache_headers() -> None:
    async def scenario() -> None:
        backend = FullStubBackend()
        server = build_mcp_server(  # type: ignore[arg-type]
            backend, await backend.get_capabilities()
        )
        app = server.streamable_http_app(
            streamable_http_path="/mcp",
            json_response=True,
            stateless_http=True,
        )
        transport = httpx.ASGITransport(app=app)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as client:
                response = await client.post(
                    "/mcp",
                    headers=_modern_headers("tools/list"),
                    json=_modern_request("tools/list"),
                )
                unsupported = await client.post(
                    "/mcp",
                    headers=_modern_headers(
                        "tools/call", name="whatshot_get_current_batch"
                    ),
                    json=_modern_request(
                        "tools/call",
                        {
                            "name": "whatshot_get_current_batch",
                            "arguments": {"targets": [{"site": "weibo"}]},
                        },
                    ),
                )
                unsupported_history = await client.post(
                    "/mcp",
                    headers=_modern_headers(
                        "tools/call", name="whatshot_query_history"
                    ),
                    json=_modern_request(
                        "tools/call",
                        {
                            "name": "whatshot_query_history",
                            "arguments": {"cursor": "opaque+/= cursor"},
                        },
                    ),
                )
                unsupported_analysis = await client.post(
                    "/mcp",
                    headers=_modern_headers(
                        "tools/call", name="whatshot_analyze_hot_event"
                    ),
                    json=_modern_request(
                        "tools/call",
                        {
                            "name": "whatshot_analyze_hot_event",
                            "arguments": {"keyword": "ACME", "scanBudget": 10},
                        },
                    ),
                )
        assert response.status_code == 200
        assert "mcp-session-id" not in response.headers
        result = response.json()["result"]
        assert [tool["name"] for tool in result["tools"]] == EXPECTED_NAMES
        assert result["ttlMs"] == 300_000
        assert result["cacheScope"] == "public"
        assert result["_meta"]["top.whatshot/catalogHash"] == server.catalog_hash
        assert unsupported.status_code == 200
        unsupported_result = unsupported.json()["result"]
        assert unsupported_result["isError"] is True
        assert "CAPABILITY_UNAVAILABLE" in unsupported_result["content"][0]["text"]
        assert unsupported_history.status_code == 200
        history_result = unsupported_history.json()["result"]
        assert history_result["isError"] is True
        assert "CAPABILITY_UNAVAILABLE" in history_result["content"][0]["text"]
        assert unsupported_analysis.status_code == 200
        analysis_result = unsupported_analysis.json()["result"]
        assert analysis_result["isError"] is True
        assert "CAPABILITY_UNAVAILABLE" in analysis_result["content"][0]["text"]

    asyncio.run(scenario())


def test_cloud_navigation_tools_follow_capabilities_snapshot() -> None:
    async def scenario() -> None:
        backend = NavigationStubBackend()
        server = build_mcp_server(  # type: ignore[arg-type]
            backend, await backend.get_capabilities()
        )
        app = server.streamable_http_app(
            streamable_http_path="/mcp",
            json_response=True,
            stateless_http=True,
        )
        transport = httpx.ASGITransport(app=app)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as client:
                listed = await client.post(
                    "/mcp",
                    headers=_modern_headers("tools/list"),
                    json=_modern_request("tools/list"),
                )
                navigation = await client.post(
                    "/mcp",
                    headers=_modern_headers(
                        "tools/call", name="whatshot_list_navigation"
                    ),
                    json=_modern_request(
                        "tools/call",
                        {
                            "name": "whatshot_list_navigation",
                            "arguments": {"category": "tech", "limit": 1},
                        },
                    ),
                )
                category = await client.post(
                    "/mcp",
                    headers=_modern_headers(
                        "tools/call", name="whatshot_fetch_category_hotlists"
                    ),
                    json=_modern_request(
                        "tools/call",
                        {
                            "name": "whatshot_fetch_category_hotlists",
                            "arguments": {
                                "category": "tech",
                                "freshness": "prefer_cache",
                                "limitSites": 1,
                                "limitPerBoard": 1,
                            },
                        },
                    ),
                )

        tools = listed.json()["result"]["tools"]
        assert [tool["name"] for tool in tools] == CLOUD_NAMES
        cloud_tools = {
            tool["name"]: tool
            for tool in tools
            if tool["name"]
            in {"whatshot_fetch_category_hotlists", "whatshot_list_navigation"}
        }
        assert all(
            tool["_meta"]["top.whatshot/toolAvailability"] == "cloud"
            for tool in cloud_tools.values()
        )
        assert all(
            tool["_meta"]["top.whatshot/requiredScopes"] == ["data:read"]
            for tool in cloud_tools.values()
        )
        category_properties = cloud_tools["whatshot_fetch_category_hotlists"][
            "inputSchema"
        ]["properties"]
        assert category_properties["limitSites"]["maximum"] == 50
        assert category_properties["limitPerBoard"]["default"] == 10
        navigation_properties = cloud_tools["whatshot_list_navigation"]["inputSchema"][
            "properties"
        ]
        assert navigation_properties["limit"]["maximum"] == 200
        assert navigation.json()["result"]["isError"] is False
        assert category.json()["result"]["isError"] is False
        assert len(backend.navigation_calls) == 1
        assert len(backend.category_calls) == 1
        assert backend.category_calls[0].limit_sites == 1  # type: ignore[attr-defined]
        assert backend.category_calls[0].limit_per_board == 1  # type: ignore[attr-defined]

    asyncio.run(scenario())


def test_universal_tool_schema_is_strict_camel_case_and_forwards_board_key() -> None:
    async def scenario() -> None:
        backend = CurrentRecordingBackend()
        server = build_mcp_server(  # type: ignore[arg-type]
            backend, await backend.get_capabilities()
        )
        app = server.streamable_http_app(
            streamable_http_path="/mcp",
            json_response=True,
            stateless_http=True,
        )
        transport = httpx.ASGITransport(app=app)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as client:
                listed = await client.post(
                    "/mcp",
                    headers=_modern_headers("tools/list"),
                    json=_modern_request("tools/list"),
                )
                correct = await client.post(
                    "/mcp",
                    headers=_modern_headers("tools/call", name="whatshot_get_current"),
                    json=_modern_request(
                        "tools/call",
                        {
                            "name": "whatshot_get_current",
                            "arguments": {
                                "site": "bilibili",
                                "boardKey": "type=181",
                                "limit": 1,
                            },
                        },
                    ),
                )
                snake_case = await client.post(
                    "/mcp",
                    headers=_modern_headers("tools/call", name="whatshot_get_current"),
                    json=_modern_request(
                        "tools/call",
                        {
                            "name": "whatshot_get_current",
                            "arguments": {
                                "site": "bilibili",
                                "board_key": "type=181",
                            },
                        },
                    ),
                )
                string_limit = await client.post(
                    "/mcp",
                    headers=_modern_headers("tools/call", name="whatshot_get_current"),
                    json=_modern_request(
                        "tools/call",
                        {
                            "name": "whatshot_get_current",
                            "arguments": {"site": "bilibili", "limit": "1"},
                        },
                    ),
                )

        tools = {tool["name"]: tool for tool in listed.json()["result"]["tools"]}
        schema = tools["whatshot_get_current"]["inputSchema"]
        assert schema["additionalProperties"] is False
        assert "boardKey" in schema["properties"]
        assert "board_key" not in schema["properties"]
        assert schema["properties"]["limit"]["minimum"] == 1
        assert schema["properties"]["limit"]["maximum"] == 200

        assert correct.json()["result"]["isError"] is False
        assert backend.current_calls[0].board_key == "type=181"  # type: ignore[attr-defined]
        assert snake_case.json()["result"]["isError"] is True
        assert string_limit.json()["result"]["isError"] is True
        for response in (snake_case, string_limit):
            message = response.json()["result"]["content"][0]["text"]
            assert "INVALID_ARGUMENT" in message
            assert "validation error for" not in message

    asyncio.run(scenario())


def test_modern_streamable_http_rejects_method_and_name_header_mismatch() -> None:
    async def scenario() -> None:
        backend = StubBackend()
        server = build_mcp_server(  # type: ignore[arg-type]
            backend, await backend.get_capabilities()
        )
        app = server.streamable_http_app(
            streamable_http_path="/mcp",
            json_response=True,
            stateless_http=True,
        )
        transport = httpx.ASGITransport(app=app)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as client:
                method_mismatch = await client.post(
                    "/mcp",
                    headers=_modern_headers("tools/call"),
                    json=_modern_request("tools/list"),
                )
                name_mismatch = await client.post(
                    "/mcp",
                    headers=_modern_headers("tools/call", name="wrong-name"),
                    json=_modern_request(
                        "tools/call",
                        {
                            "name": "whatshot_get_capabilities",
                            "arguments": {},
                        },
                    ),
                )
        assert method_mismatch.status_code == 400
        assert method_mismatch.json()["error"]["code"] == -32020
        assert name_mismatch.status_code == 400
        assert name_mismatch.json()["error"]["code"] == -32020

    asyncio.run(scenario())


def test_health_and_readiness_expose_deployment_not_user_state() -> None:
    async def scenario() -> None:
        backend = StubBackend()
        server = build_mcp_server(  # type: ignore[arg-type]
            backend, await backend.get_capabilities()
        )
        app = build_streamable_http_app(server)
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as client,
        ):
            health = await client.get("/health")
            ready = await client.get("/ready")
        assert health.json() == {"status": "ok"}
        assert ready.status_code == 200
        assert ready.json() == {
            "status": "ready",
            "catalogHash": server.catalog_hash,
            "backend": {"name": "stub", "version": "1"},
            "contractVersion": "1",
            "boardKeyVersion": 1,
        }

    asyncio.run(scenario())


class ExtendedCloudStubBackend(NavigationStubBackend):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, Any]] = []
        self.fail_code: BackendErrorCode | None = None

    async def get_capabilities(self) -> BackendCapabilities:
        capabilities = await super().get_capabilities()
        return capabilities.model_copy(
            update={
                "features": capabilities.features.model_copy(
                    update={
                        "hot_events": True,
                        "ai_timeline": True,
                        "subscriptions": True,
                    }
                )
            }
        )

    def _maybe_fail(self) -> None:
        if self.fail_code is not None:
            raise BackendAPIError(
                self.fail_code,
                f"Failed with {self.fail_code.value}",
                retryable=self.fail_code is BackendErrorCode.DAILY_QUOTA_EXCEEDED,
                status_code=429
                if self.fail_code is BackendErrorCode.DAILY_QUOTA_EXCEEDED
                else 403,
            )

    def _rule(self, **overrides: Any) -> SubscriptionRuleItem:
        payload = {
            "id": 7,
            "kind": "keyword",
            "name": "AI Watch",
            "includeTerms": ["DeepSeek"],
            "excludeTerms": [],
            "importanceThreshold": "important",
            "channelIds": [1],
            "enabled": True,
            "hitCount7d": 2,
            "noiseCount7d": 1,
            **overrides,
        }
        return SubscriptionRuleItem.model_validate(payload)

    async def get_hot_events(self, query: Any) -> HotEventsBoardData:
        self._maybe_fail()
        self.calls.append(("get_hot_events", query))
        return HotEventsBoardData(
            board=query.board,
            mode="current",
            total_count=0,
            items=[],
        )

    async def get_event_detail(self, query: Any) -> HotEventDetailData:
        self._maybe_fail()
        self.calls.append(("get_event_detail", query))
        now = datetime(2026, 12, 18, tzinfo=UTC)
        return HotEventDetailData(
            event_id=query.event_id,
            requested_id=query.event_id,
            title="Event Detail",
            is_ai=True,
            first_seen_at=now,
            last_seen_at=now,
        )

    async def list_ai_timeline(self, query: Any) -> AiTimelinePageData:
        self._maybe_fail()
        self.calls.append(("list_ai_timeline", query))
        return AiTimelinePageData(items=[], next_cursor=None)

    async def get_ai_milestone_detail(self, milestone_id: str) -> AiMilestoneDetailData:
        self._maybe_fail()
        self.calls.append(("get_ai_milestone_detail", milestone_id))
        now = datetime(2026, 12, 18, tzinfo=UTC)
        return AiMilestoneDetailData(
            id=milestone_id,
            title="Milestone",
            importance="major",
            region="intl",
            label="official",
            tier="tier1",
            status="official",
            source_kind="official",
            occurred_at=now,
        )

    async def list_subscriptions(self) -> SubscriptionsOverviewData:
        self._maybe_fail()
        self.calls.append(("list_subscriptions", None))
        return SubscriptionsOverviewData.model_validate(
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
                "subscriptions": [self._rule().model_dump(mode="json")],
                "channels": [],
            }
        )

    async def get_subscription_inbox(self, query: Any) -> SubscriptionInboxData:
        self._maybe_fail()
        self.calls.append(("get_subscription_inbox", query))
        return SubscriptionInboxData(
            items=[], next_after_id=None, has_more=False, today_noise_count=0
        )

    async def preview_subscription(self, request: Any) -> SubscriptionPreviewData:
        self._maybe_fail()
        self.calls.append(("preview_subscription", request))
        return SubscriptionPreviewData(
            matched_event_count=3, filtered_noise_count=5, window_days=7
        )

    async def create_subscription(self, request: Any) -> SubscriptionRuleItem:
        self._maybe_fail()
        self.calls.append(("create_subscription", request))
        return self._rule(name=request.name or "New Rule")

    async def update_subscription(
        self, subscription_id: int, request: Any
    ) -> SubscriptionRuleItem:
        self._maybe_fail()
        self.calls.append(("update_subscription", (subscription_id, request)))
        return self._rule(id=subscription_id, enabled=bool(request.enabled))

    async def delete_subscription(
        self, subscription_id: int
    ) -> SubscriptionDeleteData:
        self._maybe_fail()
        self.calls.append(("delete_subscription", subscription_id))
        return SubscriptionDeleteData(deleted=True, subscription_id=subscription_id)

    async def follow_entity(self, request: Any) -> SubscriptionRuleItem:
        self._maybe_fail()
        self.calls.append(("follow_entity", request))
        return self._rule(
            kind="entity",
            entityType=request.entity_type,
            entityId=request.entity_id,
        )

    async def unfollow_entity(self, request: Any) -> EntityUnfollowData:
        self._maybe_fail()
        self.calls.append(("unfollow_entity", request))
        return EntityUnfollowData(
            unfollowed=True,
            entity_type=request.entity_type,
            entity_id=request.entity_id,
        )


def test_v05_cloud_tools_annotations_handlers_and_error_passthrough() -> None:
    async def scenario() -> None:
        backend = ExtendedCloudStubBackend()
        server = build_mcp_server(  # type: ignore[arg-type]
            backend, await backend.get_capabilities()
        )
        app = server.streamable_http_app(
            streamable_http_path="/mcp",
            json_response=True,
            stateless_http=True,
        )
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as client,
        ):
            listed = await client.post(
                "/mcp",
                headers=_modern_headers("tools/list"),
                json=_modern_request("tools/list"),
            )
            tools_by_name = {
                tool["name"]: tool for tool in listed.json()["result"]["tools"]
            }
            assert len(tools_by_name) == 25

            # Verify dynamic ToolAnnotations
            assert tools_by_name["whatshot_get_hot_events"]["annotations"] == {
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            }
            assert tools_by_name["whatshot_create_subscription"]["annotations"] == {
                "readOnlyHint": False,
                "destructiveHint": False,
                "idempotentHint": False,
                "openWorldHint": False,
            }
            assert tools_by_name["whatshot_update_subscription"]["annotations"] == {
                "readOnlyHint": False,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            }
            assert tools_by_name["whatshot_delete_subscription"]["annotations"] == {
                "readOnlyHint": False,
                "destructiveHint": True,
                "idempotentHint": True,
                "openWorldHint": False,
            }
            assert tools_by_name["whatshot_follow_entity"]["annotations"] == {
                "readOnlyHint": False,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            }
            assert tools_by_name["whatshot_unfollow_entity"]["annotations"] == {
                "readOnlyHint": False,
                "destructiveHint": True,
                "idempotentHint": True,
                "openWorldHint": False,
            }

            invocations: list[tuple[str, dict[str, Any]]] = [
                ("whatshot_get_hot_events", {"board": "ai-tech", "limit": 5}),
                (
                    "whatshot_get_event_detail",
                    {"eventId": "evt_1", "includeSeries": True, "seriesHours": 12},
                ),
                (
                    "whatshot_list_ai_timeline",
                    {"org": "openai", "openWeights": True, "year": 2026},
                ),
                ("whatshot_get_ai_milestone_detail", {"milestoneId": "ms_1"}),
                ("whatshot_list_subscriptions", {}),
                (
                    "whatshot_get_subscription_inbox",
                    {"afterId": 10, "importance": "major", "limit": 5},
                ),
                (
                    "whatshot_preview_subscription",
                    {"kind": "keyword", "includeTerms": ["DeepSeek"]},
                ),
                (
                    "whatshot_create_subscription",
                    {
                        "kind": "keyword",
                        "name": "AI",
                        "includeTerms": ["DeepSeek"],
                        "channelIds": [1],
                    },
                ),
                (
                    "whatshot_update_subscription",
                    {"subscriptionId": 7, "enabled": False},
                ),
                ("whatshot_delete_subscription", {"subscriptionId": 7}),
                (
                    "whatshot_follow_entity",
                    {"entityType": "event", "entityId": "evt_1"},
                ),
                (
                    "whatshot_unfollow_entity",
                    {"entityType": "milestone", "entityId": "ms_1"},
                ),
            ]
            for name, args in invocations:
                resp = await client.post(
                    "/mcp",
                    headers=_modern_headers("tools/call", name=name),
                    json=_modern_request(
                        "tools/call", {"name": name, "arguments": args}
                    ),
                )
                assert resp.status_code == 200
                assert resp.json()["result"]["isError"] is False, name

            # Partial update should not populate unset fields
            update_call = next(
                payload
                for kind, payload in backend.calls
                if kind == "update_subscription"
            )
            sub_id, update_req = update_call
            assert sub_id == 7
            assert update_req.model_dump(mode="json", exclude_none=True) == {
                "enabled": False
            }

            # Verify error passthrough for DAILY_QUOTA_EXCEEDED, QUOTA_EXCEEDED, INSUFFICIENT_SCOPE
            for code in (
                BackendErrorCode.DAILY_QUOTA_EXCEEDED,
                BackendErrorCode.QUOTA_EXCEEDED,
                BackendErrorCode.INSUFFICIENT_SCOPE,
            ):
                backend.fail_code = code
                err_resp = await client.post(
                    "/mcp",
                    headers=_modern_headers(
                        "tools/call", name="whatshot_list_subscriptions"
                    ),
                    json=_modern_request(
                        "tools/call",
                        {"name": "whatshot_list_subscriptions", "arguments": {}},
                    ),
                )
                err_result = err_resp.json()["result"]
                assert err_result["isError"] is True
                assert code.value in err_result["content"][0]["text"]

    asyncio.run(scenario())


def test_local_core_capabilities_prune_all_cloud_tools_to_11() -> None:
    async def scenario() -> None:
        backend = FullStubBackend()
        server = build_mcp_server(  # type: ignore[arg-type]
            backend, await backend.get_capabilities()
        )
        tools = await server.list_tools()
        assert len(tools) == 11
        assert [tool.name for tool in tools] == EXPECTED_NAMES

    asyncio.run(scenario())
