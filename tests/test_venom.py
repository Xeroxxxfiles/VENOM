import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from venom import brief as brief_mod
from venom import cli, engine, formats
from venom.lint import compose_thread, lint, thread_posts

ROOT = Path(__file__).resolve().parents[1]
BRIEF_PATH = ROOT / "briefs" / "multi-format-loop.json"
EXAMPLES = ROOT / "examples" / "multi-format-loop"


@pytest.fixture
def source():
    return brief_mod.load(BRIEF_PATH)


@pytest.fixture
def specs():
    return formats.load_all()


# --- content layer -----------------------------------------------------------

def test_example_brief_is_valid(source):
    assert brief_mod.validate(source) == []


def test_verified_claim_needs_evidence(source):
    bad = copy.deepcopy(source)
    bad["claims"][0]["status"] = "verified"
    assert any("no evidence" in p for p in brief_mod.validate(bad))


def test_schema_violations_are_reported(source):
    bad = copy.deepcopy(source)
    del bad["problem"]
    bad["claims"][0]["status"] = "probably"
    problems = brief_mod.validate(bad)
    assert any("'problem' is a required property" in p for p in problems)
    assert any(p.startswith("claims/0/status") for p in problems)


def test_api_schema_drops_unsupported_keywords():
    sent = json.dumps(brief_mod.api_schema())
    for keyword in ("minLength", "minItems", "$schema", "$id"):
        assert keyword not in sent
    assert '"additionalProperties": false' in sent


# --- presentation layer ------------------------------------------------------

def test_three_formats_ship(specs):
    assert set(specs) == {"playbook", "exec-brief", "thread"}
    assert specs["thread"].posts == 5 and specs["thread"].max_chars == 280


def test_format_spec_rejects_unknown_kind():
    with pytest.raises(ValueError, match="kind"):
        formats.parse('+++\nid = "x"\nkind = "slides"\n+++\nbody')


def test_select_rejects_unknown_format():
    with pytest.raises(ValueError, match="unknown format"):
        formats.select(["podcast"])


# --- lint ----------------------------------------------------------------------

def test_reference_examples_pass_lint(source, specs):
    for spec in specs.values():
        text = (EXAMPLES / spec.filename).read_text(encoding="utf-8")
        assert lint(text, spec, source) == [], spec.id


def test_thread_post_count_and_length(source, specs):
    spec = specs["thread"]
    text = compose_thread(["short"] * 4)
    assert any("expected 5 posts" in i.message for i in lint(text, spec, source))
    text = compose_thread(["x" * 300] + ["fine"] * 4)
    assert any("post 1 is" in i.message for i in lint(text, spec, source))


def test_figure_not_in_brief_is_flagged(source, specs):
    spec = specs["thread"]
    text = compose_thread(["Teams cut docs time by 45% and saved $12,000."] + ["fine"] * 4)
    messages = [i.message for i in lint(text, spec, source)]
    assert any("45%" in m for m in messages)
    assert any("$12000" in m for m in messages)


def test_identifiers_and_list_markers_are_not_figures(source, specs):
    spec = specs["playbook"]
    text = (EXAMPLES / "playbook.md").read_text() + "\nUses claude-opus-5-5 and H2 headings.\n"
    assert lint(text, spec, source) == []


def test_unverified_metric_needs_hedge(source, specs):
    spec = specs["thread"]
    bare = compose_thread(["We cut documentation overhead by 70%."] + ["fine"] * 4)
    assert any("stated as fact" in i.message for i in lint(bare, spec, source))
    hedged = compose_thread(["The target: 70% less documentation overhead."] + ["fine"] * 4)
    assert not any("stated as fact" in i.message for i in lint(hedged, spec, source))


def test_markdown_structure(source, specs):
    spec = specs["exec-brief"]
    good = (EXAMPLES / "exec-brief.md").read_text()
    no_title = good.split("\n", 1)[1]
    assert any("level-1 heading" in i.message for i in lint(no_title, spec, source))
    missing = good.replace("## Cost and risk", "## Costs")
    messages = [i.message for i in lint(missing, spec, source)]
    assert any("missing required heading" in m for m in messages)
    assert any("unexpected level-2 heading" in m for m in messages)
    long = good + ("word " * 400)
    assert any("words; the limit is 350" in i.message for i in lint(long, spec, source))


def test_thread_round_trip():
    posts = ["one", "two", "three"]
    assert thread_posts(compose_thread(posts)) == ["1/3 one", "2/3 two", "3/3 three"]


# --- engine (fake client, no network) ---------------------------------------------

class FakeStream:
    def __init__(self, message):
        self.message = message

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get_final_message(self):
        return self.message


class FakeClient:
    """Stands in for anthropic.AsyncAnthropic: replays canned texts, records requests."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kwargs):
        self.requests.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, SimpleNamespace):
            return FakeStream(reply)
        content = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=reply)]
        return FakeStream(SimpleNamespace(content=content, stop_reason="end_turn", stop_details=None))


def test_render_repairs_once_then_passes(source, specs):
    bad = json.dumps({"posts": ["We cut documentation overhead by 70%."] + ["fine"] * 4})
    good = json.dumps({"posts": ["The target: 70% less documentation overhead."] + ["fine"] * 4})
    client = FakeClient([bad, good])

    result = asyncio.run(engine.render_one(client, source, specs["thread"], max_repairs=1))

    assert result.issues == [] and result.attempts == 2
    first, repair = client.requests
    assert first["model"] == "claude-opus-5-5"
    assert first["fallbacks"] == "default" and first["betas"] == [engine.FALLBACK_BETA]
    assert first["output_config"]["format"]["schema"] == engine.THREAD_SCHEMA
    assert first["system"] == repair["system"]  # shared prefix across attempts and formats
    repair_text = repair["messages"][0]["content"]
    assert "<failed_checks>" in repair_text and "stated as fact" in repair_text


def test_render_reports_issues_when_repairs_run_out(source, specs):
    bad = json.dumps({"posts": ["We cut documentation overhead by 70%."] + ["fine"] * 4})
    client = FakeClient([bad, bad])
    result = asyncio.run(engine.render_one(client, source, specs["thread"], max_repairs=1))
    assert result.attempts == 2 and result.issues


def test_render_all_shares_system_prompt(source, specs):
    replies = {
        "playbook": (EXAMPLES / "playbook.md").read_text(),
        "exec-brief": "```markdown\n" + (EXAMPLES / "exec-brief.md").read_text() + "```",
        "thread": json.dumps({"posts": [p.split(" ", 1)[1] for p in thread_posts((EXAMPLES / "thread.md").read_text())]}),
    }
    ordered = list(specs.values())
    client = FakeClient([replies[s.id] for s in ordered])
    results = asyncio.run(engine.render_all(client, source, ordered))
    assert all(r.issues == [] and r.attempts == 1 for r in results)
    assert len({r["system"] for r in client.requests}) == 1
    assert results[[s.id for s in ordered].index("exec-brief")].text.startswith("# ")  # fence stripped


def test_fallback_block_supersedes_partial_output():
    message = SimpleNamespace(content=[
        SimpleNamespace(type="text", text="partial from declined model"),
        SimpleNamespace(type="fallback"),
        SimpleNamespace(type="text", text="final"),
    ])
    assert engine._text(message) == "final"


def test_refusal_raises(source, specs):
    refusal = SimpleNamespace(content=[], stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"))
    client = FakeClient([refusal])
    with pytest.raises(engine.EngineError, match="declined"):
        asyncio.run(engine.render_one(client, source, specs["playbook"]))


def test_extract_validates_against_full_schema(source):
    client = FakeClient([json.dumps(source)])
    assert asyncio.run(engine.extract(client, "report text")) == source
    assert client.requests[0]["output_config"]["format"]["schema"] == brief_mod.api_schema()

    incomplete = {k: v for k, v in source.items() if k != "summary"}
    with pytest.raises(engine.EngineError, match="failed validation"):
        asyncio.run(engine.extract(FakeClient([json.dumps(incomplete)]), "report text"))


# --- CLI ----------------------------------------------------------------------

def test_cli_dry_run_needs_no_credentials(capsys, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert cli.main(["render", str(BRIEF_PATH), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert out.count("=== user:") == 3 and "<source_brief>" in out


def test_cli_lint_exit_codes(tmp_path, capsys):
    assert cli.main(["lint", str(BRIEF_PATH), str(EXAMPLES)]) == 0
    (tmp_path / "thread.md").write_text(compose_thread(["We cut overhead by 70%."] * 5))
    assert cli.main(["lint", str(BRIEF_PATH), str(tmp_path)]) == 1
    assert "stated as fact" in capsys.readouterr().out
