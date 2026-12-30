from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.prompts import PromptRegistry, UnknownPromptVersionError, parse_sections
from backend.schemas import ExtractedFields, TriageInput, TriageResult
from tests.conftest import valid_output


def test_valid_output_round_trips() -> None:
    result = TriageResult.model_validate(valid_output())
    assert result.category == "billing"
    assert result.extracted.account_id == "ACC-10432"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"escalate": True, "escalation_reason": None}, "escalation_reason is required"),
        ({"escalate": False, "escalation_reason": "Outage"}, "must be null"),
        ({"priority": "p0"}, "priority"),
        ({"confidence": 1.4}, "confidence"),
        ({"unexpected": 1}, "unexpected"),
    ],
)
def test_output_contract_violations_are_rejected(
    overrides: dict[str, object], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        TriageResult.model_validate(valid_output(**overrides))


@pytest.mark.parametrize(
    "fields",
    [
        {"amount": 120.0},
        {"currency": "AUD"},
        {"amount": "1,240.50", "currency": "AUD"},
        {"account_id": "acc 30218"},
        {"deadline": "15 January 2027"},
        {"currency": "aud", "amount": 1.0},
    ],
)
def test_extracted_field_formats_are_enforced(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ExtractedFields.model_validate(fields)


def test_amount_and_currency_together_are_accepted() -> None:
    fields = ExtractedFields.model_validate({"amount": "1240.50", "currency": "AUD"})
    assert fields.amount == 1240.5


def test_input_rejects_empty_body_and_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        TriageInput(body="   ")
    with pytest.raises(ValidationError):
        TriageInput.model_validate({"body": "hello", "priority": "p1"})


def test_registry_loads_every_prompt_file() -> None:
    registry = PromptRegistry.load("triage-v3")
    assert registry.versions() == ["triage-v1", "triage-v2", "triage-v3", "triage-v4-lean"]
    assert registry.get().version == "triage-v3"
    assert [summary.is_default for summary in registry.summaries()] == [False, False, True, False]


def test_prompt_versions_differ_in_policy_sections() -> None:
    registry = PromptRegistry.load("triage-v3")
    assert registry.get("triage-v1").sections == []
    assert "Escalation policy" in registry.get("triage-v2").sections
    assert "Untrusted content" not in registry.get("triage-v2").sections
    assert "Untrusted content" in registry.get("triage-v3").sections
    assert "Escalation policy" not in registry.get("triage-v4-lean").sections


def test_prompt_sha_is_stable_and_content_addressed() -> None:
    registry = PromptRegistry.load("triage-v3")
    shas = {registry.get(version).sha for version in registry.versions()}
    assert len(shas) == 4
    assert registry.get("triage-v3").sha == PromptRegistry.load("triage-v1").get("triage-v3").sha


def test_render_user_embeds_request_as_json_inside_tags() -> None:
    prompt = PromptRegistry.load("triage-v3").get()
    rendered = prompt.render_user(TriageInput(subject="Hi", body='He said "down" — ログイン'))
    assert rendered.count("<request>") == 1
    assert '\\"down\\"' in rendered
    assert "ログイン" in rendered


def test_unknown_version_lists_available_versions() -> None:
    registry = PromptRegistry.load("triage-v3")
    with pytest.raises(UnknownPromptVersionError, match=r"triage-v9.*Available: triage-v1"):
        registry.get("triage-v9")
    with pytest.raises(UnknownPromptVersionError):
        PromptRegistry.load("missing-default")


def test_registry_rejects_version_that_does_not_match_file_name(tmp_path: Path) -> None:
    (tmp_path / "triage-x.yaml").write_text(
        "version: triage-y\ncreated: 2026-01-01\ndescription: d\nchangelog: c\n"
        "system: s\nuser_template: '{request_json}'\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="must match file name"):
        PromptRegistry.load("triage-y", tmp_path)


def test_parse_sections_reads_level_two_headings_only() -> None:
    assert parse_sections("# Title\n## One\ntext\n### Sub\n## Two  \n") == ["One", "Two"]
