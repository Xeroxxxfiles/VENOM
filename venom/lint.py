"""Checks that hold every rendered output to its format spec and to the source brief."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from . import brief as brief_mod
from .formats import FormatSpec

# Words that mark a figure as a target or estimate rather than a measured result.
HEDGE = re.compile(
    r"\b(target(?:s|ed|ing)?|goal|aim(?:s|ing)?|expect(?:s|ed)?|estimate[sd]?|unverified|"
    r"not yet measured|unmeasured|hypothes[ie]s|claim(?:s|ed)?|projected|untested|to be measured)\b",
    re.IGNORECASE,
)

# A figure: optional currency, digits with separators, optional percent.
# The lookbehind skips digits glued to words or identifiers (claude-opus-5-5, v2, H2).
_FIGURE = re.compile(r"(?<![\w/.-])([$€£]?)(\d+(?:[.,]\d+)*)(%?)")
_LIST_MARKER = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)
_THREAD_POST = re.compile(r"^(\d+)/(\d+) ", re.MULTILINE)


@dataclass(frozen=True)
class Issue:
    format_id: str
    message: str

    def __str__(self) -> str:
        return f"[{self.format_id}] {self.message}"


def thread_posts(text: str) -> list[str]:
    """Split a rendered thread ('1/5 ...' blocks) into posts, numbering included."""
    starts = [m.start() for m in _THREAD_POST.finditer(text)]
    return [text[a:b].strip() for a, b in zip(starts, starts[1:] + [len(text)])]


def compose_thread(posts: list[str]) -> str:
    total = len(posts)
    return "\n\n".join(f"{i}/{total} {p.strip()}" for i, p in enumerate(posts, 1)) + "\n"


def lint(text: str, spec: FormatSpec, source: dict[str, Any]) -> list[Issue]:
    issues: list[Issue] = []
    add = lambda msg: issues.append(Issue(spec.id, msg))  # noqa: E731

    if not text.strip():
        return [Issue(spec.id, "output is empty")]

    # Units of meaning for the hedge check: posts for threads, paragraphs otherwise.
    if spec.kind == "thread":
        units = thread_posts(text)
        if len(units) != spec.posts:
            add(f"expected {spec.posts} posts, found {len(units)}")
        for i, post in enumerate(units, 1):
            if len(post) > spec.max_chars:
                add(f"post {i} is {len(post)} characters; the limit is {spec.max_chars}")
    else:
        units = [u for u in re.split(r"\n\s*\n", text) if u.strip()]
        if not text.lstrip().startswith("# "):
            add("must open with a level-1 heading")
        found = [line.strip() for line in text.splitlines() if line.startswith("## ")]
        missing = [h for h in spec.required_headings if h not in found]
        extra = [h for h in found if h not in spec.required_headings]
        if missing:
            add(f"missing required heading(s): {', '.join(missing)}")
        if extra:
            add(f"unexpected level-2 heading(s): {', '.join(extra)}")
        if not missing and [h for h in found if h in spec.required_headings] != list(spec.required_headings):
            add("required headings are out of order or repeated")
        if spec.max_words:
            words = len(re.findall(r"\S+", text))
            if words > spec.max_words:
                add(f"{words} words; the limit is {spec.max_words}")

    # Every figure in the output must come from the brief.
    allowed = brief_mod.numbers_in(source)
    unsourced = sorted({fig for fig in _figures(text, spec) if fig[1] not in allowed})
    for currency, number, percent in unsourced:
        add(f"figure {currency}{number}{percent} does not appear in the source brief")

    # Unverified metrics may appear only with a hedge in the same post or paragraph.
    for metric in brief_mod.unverified_metrics(source):
        pattern = re.compile(rf"(?<![\w.]){re.escape(metric)}(?![\w])")
        for unit in units:
            if pattern.search(unit) and not HEDGE.search(unit):
                snippet = " ".join(unit.split())[:90]
                add(f"unverified figure {metric} is stated as fact (no hedge in: \"{snippet}...\")")
    return issues


def _figures(text: str, spec: FormatSpec) -> list[tuple[str, str, str]]:
    if spec.kind == "thread":
        text = _THREAD_POST.sub("", text)
    else:
        text = _LIST_MARKER.sub("", text)
    out = []
    for currency, number, percent in _FIGURE.findall(text):
        number = number.replace(",", "")
        # Bare single digits ("step 3", "two of 3") are too noisy to police.
        if not currency and not percent and len(number) == 1:
            continue
        out.append((currency, number, percent))
    return out
