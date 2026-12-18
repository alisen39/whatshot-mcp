from __future__ import annotations

import json
from pathlib import Path

from whatshot_mcp.contracts.v1 import BackendErrorCode, ErrorEnvelope

FIXTURES = Path(__file__).parents[1] / "contracts" / "fixtures" / "v1"


def test_error_fixture_has_stable_envelope_and_camel_case() -> None:
    payload = json.loads((FIXTURES / "error-unknown-source.json").read_text())

    error = ErrorEnvelope.model_validate(payload)
    dumped = error.model_dump(mode="json")

    assert error.error.code is BackendErrorCode.UNKNOWN_SOURCE
    assert dumped["meta"]["requestId"] == "fixture-error-unknown-source"
    assert dumped["meta"]["contractVersion"] == "1"
    assert "data" not in dumped


def test_v05_error_codes_validate_in_error_envelope() -> None:
    for code in (
        BackendErrorCode.DAILY_QUOTA_EXCEEDED,
        BackendErrorCode.NOT_FOUND,
        BackendErrorCode.CONFLICT,
        BackendErrorCode.QUOTA_EXCEEDED,
    ):
        envelope = ErrorEnvelope.model_validate(
            {
                "error": {
                    "code": code.value,
                    "message": f"Error {code.value}",
                    "retryable": code is BackendErrorCode.DAILY_QUOTA_EXCEEDED,
                    "details": {"resetsAt": "2026-12-19T16:00:00Z"},
                },
                "meta": {"requestId": "err-1", "contractVersion": "1"},
            }
        )
        assert envelope.error.code is code
        assert envelope.error.details == {"resetsAt": "2026-12-19T16:00:00Z"}
