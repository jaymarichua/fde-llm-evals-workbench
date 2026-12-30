"""Golden dataset loading and validation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import ValidationError

from evals.models import Dataset, EvalCase

DATASETS_DIR = Path(__file__).parent / "datasets"
DEFAULT_DATASET = DATASETS_DIR / "golden_v1.jsonl"


class DatasetError(ValueError):
    pass


def load_dataset(path: Path = DEFAULT_DATASET) -> Dataset:
    """Load a JSONL dataset. The content hash ties every run to the exact cases it used."""
    if not path.is_file():
        raise DatasetError(f"Dataset not found: {path}")
    raw = path.read_bytes()
    cases: list[EvalCase] = []
    seen: set[str] = set()
    for line_number, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            case = EvalCase.model_validate(json.loads(line))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise DatasetError(f"{path.name}:{line_number}: {exc}") from exc
        if case.id in seen:
            raise DatasetError(f"{path.name}:{line_number}: duplicate case id '{case.id}'")
        seen.add(case.id)
        cases.append(case)
    if not cases:
        raise DatasetError(f"Dataset is empty: {path}")
    return Dataset(name=path.stem, sha=hashlib.sha256(raw).hexdigest()[:12], cases=cases)
