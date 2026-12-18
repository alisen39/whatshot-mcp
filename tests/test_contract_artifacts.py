from __future__ import annotations

from pathlib import Path

from whatshot_mcp.contracts.export import build_artifacts, build_openapi


def test_committed_contract_artifacts_are_current() -> None:
    root = Path(__file__).parents[1]
    expected = build_artifacts()

    assert expected
    for relative, content in expected.items():
        assert (root / relative).read_text() == content, relative


def test_openapi_contains_cloud_navigation_contract() -> None:
    openapi = build_openapi()

    navigation = openapi["paths"]["/navigation"]["get"]
    category = openapi["paths"]["/category/current"]["post"]
    assert navigation["operationId"] == "listNavigation"
    assert navigation["x-whatshot-required-scopes"] == ["data:read"]
    assert category["operationId"] == "fetchCategoryCurrent"
    assert category["x-whatshot-required-scopes"] == ["data:read"]


def test_openapi_models_backend_auth_as_a_deployment_policy() -> None:
    openapi = build_openapi()

    assert openapi["security"] == [{}, {"bearerAuth": []}]
    policy = openapi["x-whatshot-deployment-auth"]
    assert policy["selection"] == "deployment"
    assert policy["capabilitiesPublic"] is True
    assert policy["policies"]["core"]["bearerRequired"] is False
    assert policy["policies"]["cloud"]["bearerRequired"] is True
    assert openapi["paths"]["/capabilities"]["get"]["security"] == []

    data_operations = {
        ("/sources", "get"): ["data:read"],
        ("/sources/{site}", "get"): ["data:read"],
        ("/current", "post"): ["data:read"],
        ("/current/batch", "post"): ["data:read"],
        ("/navigation", "get"): ["data:read"],
        ("/category/current", "post"): ["data:read"],
        ("/history", "get"): ["data:read"],
        ("/history/search", "get"): ["data:read"],
        ("/history/trends", "get"): ["data:read"],
        ("/coverage", "get"): ["data:read"],
        ("/hot-events", "get"): ["data:read"],
        ("/hot-events/{eventId}", "get"): ["data:read"],
        ("/milestones", "get"): ["data:read"],
        ("/milestones/{milestoneId}", "get"): ["data:read"],
        ("/me/subscriptions", "get"): ["subscriptions:read"],
        ("/me/subscriptions", "post"): ["subscriptions:write"],
        ("/me/subscriptions/inbox", "get"): ["subscriptions:read"],
        ("/me/subscriptions/preview", "post"): ["subscriptions:read"],
        ("/me/subscriptions/{subscriptionId}", "patch"): ["subscriptions:write"],
        ("/me/subscriptions/{subscriptionId}", "delete"): ["subscriptions:write"],
        ("/me/subscriptions/follows", "post"): ["subscriptions:write"],
        ("/me/subscriptions/follows/{entityType}/{entityId}", "delete"): [
            "subscriptions:write"
        ],
    }
    for (path, method), scopes in data_operations.items():
        operation = openapi["paths"][path][method]
        assert operation["x-whatshot-required-scopes"] == scopes
        assert "security" not in operation
