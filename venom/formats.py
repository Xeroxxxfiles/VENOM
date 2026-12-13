"""The presentation layer: format specs are Markdown files with TOML front matter."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

FORMATS_DIR = Path(__file__).parent / "formats"

KINDS = {"markdown", "thread"}


@dataclass(frozen=True)
class FormatSpec:
    id: str
    title: str
    audience: str
    default_persona: str
    filename: str
    kind: str
    instructions: str
    effort: str = "high"
    required_headings: tuple[str, ...] = ()
    max_words: int | None = None
    posts: int | None = None
    max_chars: int | None = None
    source: Path | None = field(default=None, compare=False)


def parse(text: str, source: Path | None = None) -> FormatSpec:
    if not text.startswith("+++\n"):
        raise ValueError(f"{source or 'format spec'}: must start with a '+++' TOML front-matter block")
    front, sep, body = text[4:].partition("\n+++\n")
    if not sep:
        raise ValueError(f"{source or 'format spec'}: front matter is not closed with '+++'")
    meta = tomllib.loads(front)
    kind = meta.get("kind")
    if kind not in KINDS:
        raise ValueError(f"{source or 'format spec'}: kind must be one of {sorted(KINDS)}, got {kind!r}")
    if kind == "thread" and not (meta.get("posts") and meta.get("max_chars")):
        raise ValueError(f"{source or 'format spec'}: thread formats need posts and max_chars")
    meta["required_headings"] = tuple(meta.get("required_headings", ()))
    return FormatSpec(**meta, instructions=body.strip(), source=source)


def load_all(directory: Path = FORMATS_DIR) -> dict[str, FormatSpec]:
    specs = {}
    for path in sorted(directory.glob("*.md")):
        spec = parse(path.read_text(encoding="utf-8"), source=path)
        specs[spec.id] = spec
    return specs


def select(ids: list[str] | None, directory: Path = FORMATS_DIR) -> list[FormatSpec]:
    specs = load_all(directory)
    if not ids:
        return list(specs.values())
    unknown = [i for i in ids if i not in specs]
    if unknown:
        raise ValueError(f"unknown format(s): {', '.join(unknown)}; available: {', '.join(specs)}")
    return [specs[i] for i in ids]
