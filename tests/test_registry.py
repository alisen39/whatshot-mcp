from __future__ import annotations

from whatshot_mcp.contracts.v1 import BackendCapabilities
from whatshot_mcp.tools import (
    ALL_TOOL_MAP,
    ALL_TOOL_SPECS,
    CLOUD_TOOL_SPECS,
    CORE_READ_TOOL_MAP,
    CORE_READ_TOOL_SPECS,
    ToolAvailability,
    list_tool_specs,
    tool_specs_for_capabilities,
)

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


def test_core_read_catalog_is_fixed_and_deterministic() -> None:
    assert [spec.name for spec in CORE_READ_TOOL_SPECS] == EXPECTED_NAMES
    assert list_tool_specs() is CORE_READ_TOOL_SPECS
    assert list(CORE_READ_TOOL_MAP) == EXPECTED_NAMES


def test_first_catalog_is_universal_read_only_and_has_contract_schemas() -> None:
    for spec in CORE_READ_TOOL_SPECS:
        assert spec.availability is ToolAvailability.UNIVERSAL
        assert spec.read_only is True
        assert spec.required_capability
        assert spec.input_model.model_json_schema()["type"] == "object"
        assert spec.output_model.model_json_schema()["type"] == "object"
        if spec.name == "whatshot_get_capabilities":
            assert spec.required_scopes == frozenset()
        else:
            assert spec.required_scopes == {"data:read"}


EXPECTED_CLOUD_METADATA: dict[str, tuple[str, set[str], bool, bool, bool]] = {
    "whatshot_create_subscription": (
        "subscriptions",
        {"subscriptions:write"},
        False,
        False,
        False,
    ),
    "whatshot_delete_subscription": (
        "subscriptions",
        {"subscriptions:write"},
        False,
        True,
        True,
    ),
    "whatshot_fetch_category_hotlists": (
        "navigation",
        {"data:read"},
        True,
        False,
        True,
    ),
    "whatshot_follow_entity": (
        "subscriptions",
        {"subscriptions:write"},
        False,
        False,
        True,
    ),
    "whatshot_get_ai_milestone_detail": (
        "aiTimeline",
        {"data:read"},
        True,
        False,
        True,
    ),
    "whatshot_get_event_detail": (
        "hotEvents",
        {"data:read"},
        True,
        False,
        True,
    ),
    "whatshot_get_hot_events": (
        "hotEvents",
        {"data:read"},
        True,
        False,
        True,
    ),
    "whatshot_get_subscription_inbox": (
        "subscriptions",
        {"subscriptions:read"},
        True,
        False,
        True,
    ),
    "whatshot_list_ai_timeline": (
        "aiTimeline",
        {"data:read"},
        True,
        False,
        True,
    ),
    "whatshot_list_navigation": (
        "navigation",
        {"data:read"},
        True,
        False,
        True,
    ),
    "whatshot_list_subscriptions": (
        "subscriptions",
        {"subscriptions:read"},
        True,
        False,
        True,
    ),
    "whatshot_preview_subscription": (
        "subscriptions",
        {"subscriptions:read"},
        True,
        False,
        True,
    ),
    "whatshot_unfollow_entity": (
        "subscriptions",
        {"subscriptions:write"},
        False,
        True,
        True,
    ),
    "whatshot_update_subscription": (
        "subscriptions",
        {"subscriptions:write"},
        False,
        False,
        True,
    ),
}


def test_cloud_catalog_metadata_is_explicit() -> None:
    assert [spec.name for spec in CLOUD_TOOL_SPECS] == sorted(EXPECTED_CLOUD_METADATA)
    assert [spec.name for spec in ALL_TOOL_SPECS] == sorted(ALL_TOOL_MAP)
    assert len(ALL_TOOL_SPECS) == 25
    for spec in CLOUD_TOOL_SPECS:
        capability, scopes, read_only, destructive, idempotent = (
            EXPECTED_CLOUD_METADATA[spec.name]
        )
        assert spec.availability is ToolAvailability.CLOUD
        assert spec.required_capability == capability
        assert spec.required_scopes == scopes
        assert spec.read_only is read_only
        assert spec.destructive is destructive
        assert spec.idempotent is idempotent
        assert spec.input_model.model_json_schema()["type"] == "object"
        assert spec.output_model.model_json_schema()["type"] == "object"


def test_deployment_catalog_uses_features_not_user_identity() -> None:
    capabilities = BackendCapabilities.model_validate(
        {
            "backend": {"name": "local", "version": "1"},
            "boardKeyVersion": 1,
            "profiles": ["core-read"],
            "features": {
                "sources": True,
                "sourceSchema": True,
                "current": True,
                "batchCurrent": False,
                "history": False,
                "kinds": ["hotlist"],
            },
        }
    )

    assert [spec.name for spec in tool_specs_for_capabilities(capabilities)] == [
        "whatshot_get_capabilities",
        "whatshot_get_current",
        "whatshot_get_source_schema",
        "whatshot_list_sources",
    ]

    local_full_core = BackendCapabilities.model_validate(
        {
            "backend": {"name": "whatshot-local", "version": "1"},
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
    assert [spec.name for spec in tool_specs_for_capabilities(local_full_core)] == (
        EXPECTED_NAMES
    )

    navigation_capabilities = capabilities.model_copy(
        update={
            "features": capabilities.features.model_copy(update={"navigation": True})
        }
    )
    assert [
        spec.name
        for spec in tool_specs_for_capabilities(navigation_capabilities)
        if spec.availability is ToolAvailability.CLOUD
    ] == [
        "whatshot_fetch_category_hotlists",
        "whatshot_list_navigation",
    ]

    full_cloud = local_full_core.model_copy(
        update={
            "features": local_full_core.features.model_copy(
                update={
                    "navigation": True,
                    "hot_events": True,
                    "ai_timeline": True,
                    "subscriptions": True,
                }
            )
        }
    )
    assert [spec.name for spec in tool_specs_for_capabilities(full_cloud)] == [
        spec.name for spec in ALL_TOOL_SPECS
    ]
