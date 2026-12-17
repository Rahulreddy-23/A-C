import json
from pathlib import Path

import pytest

from dhf.llm import LLM
from dhf.models import Claims

PACK = {
    "facts": {},
    "evidence": [
        {"id": "SRS-001", "body": "Deliver configured flow.", "attributes": {"synthetic": True}}
    ],
}


def test_mock_cache_and_schema(tmp_path: Path) -> None:
    llm = LLM(root=tmp_path)
    Claims.model_validate(llm.generate("test", 1, "Return claims.", PACK))
    llm.generate("test", 1, "Return claims.", PACK)
    assert (llm.calls, llm.hits) == (1, 1)
    llm.generate("test", 2, "Return claims.", PACK)
    assert llm.calls == 2
    assert LLM(root=tmp_path).generate("test", 1, "Return claims.", PACK)


def test_schema_file_matches_contract() -> None:
    assert (
        json.loads(Path("specs/schemas/claims.v1.json").read_text(encoding="utf-8"))
        == Claims.model_json_schema()
    )


def test_cache_key_has_unambiguous_fields_and_prompt_hash(tmp_path: Path) -> None:
    llm = LLM(root=tmp_path)
    llm.generate("x", 12, "original prompt", PACK)
    llm.generate("x1", 2, "original prompt", PACK)
    llm.generate("x", 12, "edited prompt", PACK)
    assert llm.calls == 3
    llm.generate("x", 12, "edited prompt", PACK)
    assert llm.hits == 1


def test_env_isolation_and_memoization(tmp_path: Path, monkeypatch) -> None:

    from dhf.config import load_env, setting

    assert setting("DHF_SAMPLE_UNSET") == ""
    path = tmp_path / "config.env"
    path.write_text("SAMPLE=value\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("DHF_ENV_FILE", str(path))
    assert setting("SAMPLE") == "value"
    path.write_text("SAMPLE=changed\n", encoding="utf-8", newline="\n")
    assert setting("SAMPLE") == "value"
    assert load_env.cache_info().hits > 0


def test_provider_schema_has_no_numeric_bounds_but_response_validation_does() -> None:
    from pydantic import ValidationError

    from dhf.models import Claims, strict_claims_schema

    def assert_unbounded(value):
        if isinstance(value, dict):
            assert not {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"} & set(value)
            for v in value.values():
                assert_unbounded(v)
        if isinstance(value, list):
            for v in value:
                assert_unbounded(v)

    assert_unbounded(strict_claims_schema())
    for confidence in (-0.01, 1.01):
        with pytest.raises(ValidationError):
            Claims.model_validate(
                {
                    "claims": [
                        {
                            "text": "Point",
                            "kind": "suggested",
                            "citations": [],
                            "confidence": confidence,
                        }
                    ]
                }
            )


def test_sdk_error_is_sanitized_in_section_cli(capsys) -> None:
    from dhf.cli import report_drafting_failures
    from dhf.llm.errors import DraftingUnavailable, provider_error

    class UnsafeSDKError(Exception):
        status_code = 401
        request_id = "req-test"

    error = provider_error(
        UnsafeSDKError("invalid_api_key sk-sensitive-secret-fragment"), "copilot"
    )
    assert isinstance(error, DraftingUnavailable)
    report_drafting_failures([{"id": "purpose_scope", "ai_unavailable": error.details}])
    output = capsys.readouterr().out
    assert "copilot" in output and "http=401" in output and "request=req-test" in output
    assert "sk-sensitive" not in output and "Traceback" not in output


def test_network_is_blocked_in_tests() -> None:
    import socket

    with pytest.raises(OSError, match="Tests prohibit"):
        socket.create_connection(("api.github.com", 443))


def test_only_copilot_and_mock_are_providers(tmp_path: Path) -> None:
    for provider in ("openai", "anthropic"):
        with pytest.raises(ValueError, match="use copilot or mock"):
            LLM(provider, tmp_path)


def test_cli_provider_defaults_to_env_file_and_flag_wins(tmp_path, monkeypatch) -> None:
    from dhf.cli import resolve_provider

    assert resolve_provider(None) == "mock"
    path = tmp_path / "provider.env"
    path.write_text("DHF_PROVIDER=\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("DHF_ENV_FILE", str(path))
    assert resolve_provider(None) == "mock"  # empty means the default
    path = tmp_path / "copilot.env"
    path.write_text("DHF_PROVIDER=copilot\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("DHF_ENV_FILE", str(path))
    assert resolve_provider(None) == "copilot"
    assert resolve_provider("mock") == "mock"
