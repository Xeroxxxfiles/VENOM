"""The content layer: load, validate and serialise a source brief."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import jsonschema

SCHEMA_PATH = Path(__file__).parent / "source-brief.schema.json"

# Keywords the structured-outputs endpoint does not accept. They stay in the
# local schema and are enforced by jsonschema after the model answers.
_UNSUPPORTED_FOR_API = {
    "$schema", "$id", "minLength", "maxLength", "pattern",
    "minItems", "maxItems", "uniqueItems", "minimum", "maximum",
    "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
}

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


class BriefError(ValueError):
    """The brief does not satisfy the schema or the semantic rules."""


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def api_schema() -> dict[str, Any]:
    """The schema as sent to output_config.format (unsupported keywords removed)."""

    def strip(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k not in _UNSUPPORTED_FOR_API}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    return strip(copy.deepcopy(load_schema()))


def validate(brief: dict[str, Any]) -> list[str]:
    """Return a list of problems; empty means the brief is usable."""
    validator = jsonschema.Draft202012Validator(load_schema())
    problems = [
        f"{'/'.join(str(p) for p in err.absolute_path) or '<root>'}: {err.message}"
        for err in sorted(validator.iter_errors(brief), key=lambda e: list(e.absolute_path))
    ]
    if problems:
        return problems

    for i, claim in enumerate(brief.get("claims", [])):
        if claim["status"] == "verified" and not claim.get("evidence", "").strip():
            problems.append(f"claims/{i}: verified claim has no evidence; mark it unverified or cite the source")
    return problems


def load(path: str | Path) -> dict[str, Any]:
    brief = json.loads(Path(path).read_text(encoding="utf-8"))
    problems = validate(brief)
    if problems:
        raise BriefError(f"{path} is not a valid source brief:\n  " + "\n  ".join(problems))
    return brief


def to_prompt(brief: dict[str, Any]) -> str:
    """Deterministic serialisation, so identical briefs give identical prompt prefixes."""
    return json.dumps(brief, indent=2, ensure_ascii=False)


def numbers_in(brief: dict[str, Any]) -> set[str]:
    """Every number that appears anywhere in the brief, normalised (no thousands separators)."""
    return {_normalise_number(m) for m in _NUMBER.findall(to_prompt(brief))}


def _normalise_number(raw: str) -> str:
    return raw.replace(",", "")


def unverified_metrics(brief: dict[str, Any]) -> list[str]:
    return [c["metric"] for c in brief.get("claims", []) if c["status"] == "unverified" and c.get("metric")]


def audience(brief: dict[str, Any], audience_id: str) -> dict[str, Any] | None:
    return next((a for a in brief.get("audiences", []) if a["id"] == audience_id), None)
