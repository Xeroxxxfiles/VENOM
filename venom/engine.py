"""The chain: extract (report -> brief), render (brief -> every format in parallel), lint, repair."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any

from . import brief as brief_mod
from .formats import FormatSpec
from .lint import Issue, compose_thread, lint

MODEL = "claude-opus-5-5"
MAX_TOKENS = 64000
# Server-side refusal fallback: a declined request is re-run on Anthropic's
# recommended fallback model inside the same call instead of failing.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

THREAD_SCHEMA = {
    "type": "object",
    "properties": {"posts": {"type": "array", "items": {"type": "string"}}},
    "required": ["posts"],
    "additionalProperties": False,
}

RENDER_RULES = """\
You are the rendering stage of a single-source content pipeline. One source brief feeds several \
deliverables, each written for a different reader. The brief below is the only source of truth \
for this request.

Rules that apply to every deliverable:
- Use only facts that are in the brief. Do not add numbers, dates, names, customers, tools or \
results that it does not contain. If the format would normally include something the brief \
lacks, leave it out rather than filling the gap.
- Each entry in "claims" has a status. A verified claim may be stated as fact. An unverified \
claim is a target or an assertion nobody has measured: if you use it, say so in the same \
sentence (for example "the target is..." or "not yet measured"). Never present it as a result.
- Write for the audience and in the structure the format spec gives. The same fact can be \
framed differently for different readers; it cannot change.
- Output only the deliverable itself: no preamble, no notes to the editor, no code fence around \
the whole thing."""

EXTRACT_RULES = """\
You turn a finished technical document (a report, post-mortem, design doc or blog draft) into a \
source brief: the structured, presentation-free record that every later deliverable is rendered \
from. Accuracy matters more than completeness, because whatever you write here will be repeated \
to engineers, executives and the public.

- Copy facts; do not improve them. Keep commands, file names, settings and figures exactly as \
the document gives them.
- Put every result, metric or outcome the document asserts into "claims". Mark a claim verified \
only when the document says where the figure comes from (a measurement, dashboard, incident, \
study) and put that source in "evidence". Everything else is unverified, however confident the \
wording.
- "procedure" lists the steps someone must follow to apply the solution, in order. If the \
document describes no procedure, give the smallest honest set of steps it implies and nothing \
more.
- Record risks, open questions and limits the document states or plainly implies. Leave optional \
fields empty rather than guessing.
- "audiences" describes who will read the deliverables in this case. Use the ids operators, \
executives and public unless the document makes other readers obvious."""


class EngineError(RuntimeError):
    pass


@dataclass
class Rendered:
    spec: FormatSpec
    text: str
    issues: list[Issue]
    attempts: int


# ---------------------------------------------------------------------------
# Prompt assembly (pure functions; --dry-run prints these)
# ---------------------------------------------------------------------------

def render_system(source: dict[str, Any]) -> str:
    # Identical for every format, so the three requests share one cacheable prefix.
    return f"{RENDER_RULES}\n\n<source_brief>\n{brief_mod.to_prompt(source)}\n</source_brief>"


def format_request(source: dict[str, Any], spec: FormatSpec) -> str:
    reader = brief_mod.audience(source, spec.audience)
    persona = f"{reader['who']}. They care about: {reader['cares_about']}" if reader else spec.default_persona
    limits = []
    if spec.kind == "thread":
        room = spec.max_chars - len(f"{spec.posts}/{spec.posts} ")
        limits.append(
            f'Return JSON {{"posts": [...]}} with exactly {spec.posts} posts, each at most {room} '
            "characters (a numbering prefix is added afterwards)."
        )
    else:
        limits.append("Return Markdown.")
        if spec.required_headings:
            limits.append("Required level-2 headings, in order: " + " | ".join(spec.required_headings))
        if spec.max_words:
            limits.append(f"At most {spec.max_words} words in total.")
    return (
        f"Write the {spec.title}.\n\n"
        f"<reader>\n{persona}\n</reader>\n\n"
        f"<format_spec>\n{spec.instructions}\n</format_spec>\n\n"
        f"<limits>\n" + "\n".join(limits) + "\n</limits>"
    )


def repair_request(source: dict[str, Any], spec: FormatSpec, draft: str, issues: list[Issue]) -> str:
    failed = "\n".join(f"- {i.message}" for i in issues)
    return (
        format_request(source, spec)
        + f"\n\nA previous draft failed automated checks.\n\n<draft>\n{draft}</draft>\n\n"
        f"<failed_checks>\n{failed}\n</failed_checks>\n\n"
        "Return the complete corrected deliverable. Fix what the checks name; keep the rest of the "
        "draft unless a fix requires changing it. If a figure is not in the brief, remove it rather "
        "than rewording it."
    )


# ---------------------------------------------------------------------------
# API calls
# ---------------------------------------------------------------------------

async def _call(client: Any, *, model: str, system: str, user: str, output_config: dict[str, Any]) -> Any:
    async with client.beta.messages.stream(
        model=model,
        max_tokens=MAX_TOKENS,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config=output_config,
    ) as stream:
        message = await stream.get_final_message()
    if message.stop_reason == "refusal":
        category = getattr(message.stop_details, "category", None)
        raise EngineError(f"the model declined the request (category: {category})")
    if message.stop_reason == "max_tokens":
        raise EngineError(f"output hit max_tokens ({MAX_TOKENS}) before finishing")
    return message


def _text(message: Any) -> str:
    parts: list[str] = []
    for block in message.content:
        if block.type == "fallback":
            parts = []  # what follows a fallback block supersedes the declined model's partial output
        elif block.type == "text":
            parts.append(block.text)
    return "".join(parts)


_FENCE = re.compile(r"^```[\w-]*\n(.*)\n```\s*$", re.DOTALL)


def _deliverable(raw: str, spec: FormatSpec) -> str:
    if spec.kind == "thread":
        try:
            posts = json.loads(raw)["posts"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise EngineError(f"{spec.id}: expected JSON with a 'posts' list, got: {raw[:200]!r}") from exc
        return compose_thread([str(p) for p in posts])
    raw = raw.strip()
    match = _FENCE.match(raw)
    return (match.group(1) if match else raw).strip() + "\n"


async def render_one(
    client: Any,
    source: dict[str, Any],
    spec: FormatSpec,
    *,
    model: str = MODEL,
    effort: str | None = None,
    max_repairs: int = 1,
) -> Rendered:
    output_config: dict[str, Any] = {"effort": effort or spec.effort}
    if spec.kind == "thread":
        output_config["format"] = {"type": "json_schema", "schema": THREAD_SCHEMA}

    system = render_system(source)
    user = format_request(source, spec)
    attempts = 0
    while True:
        attempts += 1
        message = await _call(client, model=model, system=system, user=user, output_config=output_config)
        text = _deliverable(_text(message), spec)
        issues = lint(text, spec, source)
        if not issues or attempts > max_repairs:
            return Rendered(spec, text, issues, attempts)
        user = repair_request(source, spec, text, issues)


async def render_all(client: Any, source: dict[str, Any], specs: list[FormatSpec], **kwargs: Any) -> list[Rendered]:
    return list(await asyncio.gather(*(render_one(client, source, s, **kwargs) for s in specs)))


async def extract(client: Any, document: str, *, model: str = MODEL, effort: str = "high") -> dict[str, Any]:
    message = await _call(
        client,
        model=model,
        system=EXTRACT_RULES,
        user=f"<document>\n{document}\n</document>\n\nProduce the source brief.",
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": brief_mod.api_schema()}},
    )
    raw = _text(message)
    try:
        source = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise EngineError(f"extraction did not return JSON: {raw[:200]!r}") from exc
    problems = brief_mod.validate(source)
    if problems:
        raise EngineError("extracted brief failed validation:\n  " + "\n  ".join(problems))
    return source
