"""Versioned prompt registry.

Each prompt version is one YAML file. Versions are immutable by convention: a behavioural
change ships as a new file, and the content hash recorded on every trace makes an
in-place edit visible.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.schemas import PromptDetail, PromptSummary, TriageInput

PROMPTS_DIR = Path(__file__).parent
_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_REQUEST_PLACEHOLDER = "{request_json}"


class UnknownPromptVersionError(KeyError):
    def __init__(self, version: str, available: list[str]) -> None:
        super().__init__(version)
        self.version = version
        self.available = available

    def __str__(self) -> str:
        return f"Unknown prompt version '{self.version}'. Available: {', '.join(self.available)}"


def parse_sections(system_prompt: str) -> list[str]:
    """Return the `## ` section headings of a system prompt, in order."""
    return [match.group(1) for match in _SECTION_RE.finditer(system_prompt)]


def approx_token_count(text: str) -> int:
    """Rough token estimate (4 characters per token) used where no tokenizer is available."""
    return max(1, round(len(text) / 4))


class PromptVersion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]*$")
    created: date
    description: str
    changelog: str
    system: str = Field(min_length=1)
    user_template: str

    @field_validator("user_template")
    @classmethod
    def _template_has_placeholder(cls, value: str) -> str:
        if _REQUEST_PLACEHOLDER not in value:
            raise ValueError(f"user_template must contain {_REQUEST_PLACEHOLDER}")
        return value

    @property
    def sha(self) -> str:
        digest = hashlib.sha256(f"{self.system}\x00{self.user_template}".encode()).hexdigest()
        return digest[:12]

    @property
    def sections(self) -> list[str]:
        return parse_sections(self.system)

    def render_user(self, request: TriageInput) -> str:
        request_json = json.dumps(request.model_dump(mode="json"), ensure_ascii=False, indent=2)
        return self.user_template.replace(_REQUEST_PLACEHOLDER, request_json).strip()


class PromptRegistry:
    def __init__(self, prompts: list[PromptVersion], default_version: str) -> None:
        self._prompts = {prompt.version: prompt for prompt in prompts}
        if len(self._prompts) != len(prompts):
            raise ValueError("Duplicate prompt versions in registry")
        if default_version not in self._prompts:
            raise UnknownPromptVersionError(default_version, self.versions())
        self.default_version = default_version

    @classmethod
    def load(cls, default_version: str, directory: Path = PROMPTS_DIR) -> PromptRegistry:
        prompts: list[PromptVersion] = []
        for path in sorted(directory.glob("*.yaml")):
            prompt = PromptVersion.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
            if prompt.version != path.stem:
                raise ValueError(f"{path.name}: version '{prompt.version}' must match file name")
            prompts.append(prompt)
        if not prompts:
            raise ValueError(f"No prompt files found in {directory}")
        return cls(prompts, default_version)

    def versions(self) -> list[str]:
        return sorted(self._prompts)

    def get(self, version: str | None = None) -> PromptVersion:
        key = version or self.default_version
        try:
            return self._prompts[key]
        except KeyError:
            raise UnknownPromptVersionError(key, self.versions()) from None

    def summary(self, prompt: PromptVersion) -> PromptSummary:
        return PromptSummary(
            version=prompt.version,
            description=prompt.description,
            created=prompt.created,
            sha=prompt.sha,
            is_default=prompt.version == self.default_version,
            sections=prompt.sections,
            approx_tokens=approx_token_count(prompt.system),
        )

    def detail(self, prompt: PromptVersion) -> PromptDetail:
        return PromptDetail(
            **self.summary(prompt).model_dump(),
            changelog=prompt.changelog,
            system=prompt.system,
            user_template=prompt.user_template,
        )

    def summaries(self) -> list[PromptSummary]:
        return [self.summary(self._prompts[version]) for version in self.versions()]
