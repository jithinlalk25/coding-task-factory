"""Cell picking, hazard rotation and the plan-timeout retry (no LLM)."""
from __future__ import annotations

import subprocess
from collections import Counter

import pytest

from task_factory.pipeline import plan


def test_named_cells_cycle_past_pool_size():
    pool = ["a", "b", "c"]
    got = plan.named_cells(pool, "", 7, seed=1)
    assert len(got) == 7 and set(got[:3]) == set(pool) and got[3:6] == got[:3]


def test_named_cells_seeded_and_explicit():
    pool = ["a", "b", "c", "d"]
    assert plan.named_cells(pool, "", 4, 3) == plan.named_cells(pool, "", 4, 3)
    assert plan.named_cells(pool, "b,d", 3, 1) == ["b", "d", "b"]


def test_hazard_focus_rotates_three_categories(factory):
    cats = factory.pack.hazard_categories
    assert plan.hazard_focus(0) == ", ".join(cats[:3])
    assert plan.hazard_focus(1).split(", ")[0] == cats[1]


def test_plan_timeout_retries_once_at_medium(monkeypatch):
    calls = []

    def fake_ask(stage, prompt, schema=None, effort=None, timeout=None, **kw):
        calls.append((effort, timeout))
        if len(calls) == 1:
            raise subprocess.TimeoutExpired("claude", timeout)
        return "ok"

    monkeypatch.setattr(plan.llm, "ask", fake_ask)
    assert plan.ask_plan("plan_composite", "p", {}) == "ok"
    assert calls == [(None, plan.PLAN_TIMEOUT), ("medium", plan.PLAN_TIMEOUT)]


def test_plan_other_errors_are_not_retried(monkeypatch):
    def boom(*a, **k):
        raise ValueError("bad")

    monkeypatch.setattr(plan.llm, "ask", boom)
    with pytest.raises(ValueError):
        plan.ask_plan("plan_composite", "p", {})


def test_slugify():
    assert plan.slugify(" Group Default_Sub Command! ") == "group-default-sub-command"


# ---------------------------------------------------------------- building blocks
def test_block_rule_lists_allowed_blocks_with_their_use(factory):
    text = plan.block_rule("runner_prompts", Counter({"runner_result": 2}))
    assert text.startswith("8. One building block") and "   - context_setting" not in text
    assert "Not in this area: context_setting (a new setting or mode stored on Context" in text
    assert "runner_result: " in text and "(already used by 2 earlier features)" in text
    inherit = plan.block_rule("context_config_inheritance", Counter())
    assert "   - context_setting: " in inherit and "Not in this area" not in inherit


def test_block_check_flags_a_repeat_only_while_unused_blocks_remain(factory):
    used = Counter({"param_type": 1})
    assert plan.block_check("value_help_completion", "param_type", used)["ok"] is False
    assert plan.block_check("value_help_completion", "completion", used)["ok"] is True
    everything = Counter({b.name: 1 for b in factory.pack.blocks})
    assert plan.block_check("value_help_completion", "param_type", everything)["ok"] is True


def test_plan_schema_limits_the_block_to_the_cell(factory):
    names = [b.name for b in factory.pack.blocks_for("runner_prompts")]
    s = plan.plan_schema(names)
    assert s["properties"]["building_block"]["enum"] == names and "building_block" in s["required"]
    assert plan.plan_schema([]) is plan.COMPOSITE_PLAN_SCHEMA


def _plan_stub(monkeypatch, answers):
    prompts, schemas = [], []

    class R:
        def __init__(self, data):
            self.data = data

    def fake_ask_plan(stage, prompt, schema):
        prompts.append(prompt)
        schemas.append(schema)
        return R(answers[len(prompts) - 1])

    monkeypatch.setattr(plan, "ask_plan", fake_ask_plan)
    monkeypatch.setattr(plan, "source_pack", lambda files: "SOURCE")
    return prompts, schemas


def _idea(block, files=("core.py", "termui.py", "testing.py")):
    return {"slug": "Some Idea", "title": "t", "summary": "s", "interactions": [], "difficulty_notes": "",
            "integration_points": [], "breakage_risks": [], "hazards": [], "building_block": block,
            "touched_files": [f"src/click/{f}" for f in files],
            "per_file": [{"file": f"src/click/{f}", "changes": "x"} for f in files]}


def test_repeated_block_triggers_one_replan_with_feedback(factory, monkeypatch):
    prompts, schemas = _plan_stub(monkeypatch, [_idea("runner_result"), _idea("terminal_io")])
    idea = plan.plan_composite("runner_prompts", [], 3, used_blocks=Counter({"runner_result": 1}))
    assert len(prompts) == 2 and "built on the building block runner_result" in prompts[1]
    assert idea["building_block"] == "terminal_io"
    assert idea["block_gate"] == {"block": "terminal_io", "used_before": 0, "ok": True,
                                  "unused": idea["block_gate"]["unused"], "tries": ["runner_result", "terminal_io"]}
    assert "context_setting" not in schemas[0]["properties"]["building_block"]["enum"]


def test_unused_block_plans_once(factory, monkeypatch):
    prompts, _ = _plan_stub(monkeypatch, [_idea("completion")])
    idea = plan.plan_composite("runner_prompts", [], 3, used_blocks=Counter({"runner_result": 1}))
    assert len(prompts) == 1 and idea["block_gate"]["ok"] and idea["block_gate"]["tries"] == ["completion"]


def test_repeat_after_the_replan_is_kept_with_a_failed_gate(factory, monkeypatch):
    _plan_stub(monkeypatch, [_idea("runner_result"), _idea("runner_result")])
    idea = plan.plan_composite("runner_prompts", [], 3, used_blocks=Counter({"runner_result": 1}))
    assert idea["block_gate"]["ok"] is False and idea["block_gate"]["tries"] == ["runner_result", "runner_result"]


def test_replan_that_loses_grounding_keeps_the_first_try(factory, monkeypatch):
    _plan_stub(monkeypatch, [_idea("runner_result"), _idea("terminal_io", files=("termui.py", "core.py"))])
    idea = plan.plan_composite("runner_prompts", [], 3, used_blocks=Counter({"runner_result": 1}))
    assert idea["building_block"] == "runner_result" and idea["plan_gate"]["ok"] is True
    assert idea["block_gate"]["ok"] is False and idea["block_gate"]["tries"] == ["runner_result", "terminal_io"]
    assert len(idea["plan_gate"]["tries"]) == 2


def test_block_counts_take_every_valid_earlier_task(tmp_path, factory):
    import json

    from task_factory.gates import dedupe

    for run, slug, block, status in (("r1", "a-idea", "runner_result", "valid"), ("r1", "b-idea", "param_type", "rejected"),
                                     ("r2", "a-idea", "runner_result", "valid"), ("r2", "c-idea", None, "valid"),
                                     ("r3", "d-idea", "completion", "valid")):
        d = tmp_path / run / "cand" / slug
        d.mkdir(parents=True)
        (d / "idea.json").write_text(json.dumps({"slug": slug, **({"building_block": block} if block else {})}))
        (d / "record.json").write_text(json.dumps({"status": status}))
    assert dedupe.block_counts(exclude_run="r3", runs_dir=tmp_path) == Counter({"runner_result": 2})
    reg = dedupe.registry(runs_dir=tmp_path)
    assert {p["slug"]: p["building_block"] for p in reg} == {"a-idea": "runner_result", "b-idea": "param_type",
                                                             "c-idea": None, "d-idea": "completion"}


# ---------------------------------------------------------------- the plan prompt
def _stage_stub(monkeypatch, answers: dict):
    seen = []

    class R:
        def __init__(self, data):
            self.data = data

    def fake_ask_plan(stage, prompt, schema):
        seen.append((stage, prompt, schema))
        return R(answers[stage].pop(0))

    monkeypatch.setattr(plan, "ask_plan", fake_ask_plan)
    monkeypatch.setattr(plan, "source_pack", lambda files: "SOURCE")
    return seen


def test_one_plan_call_per_try(factory, monkeypatch):
    seen = _stage_stub(monkeypatch, {"plan_composite": [_idea("completion", files=("core.py", "types.py", "formatting.py"))]})
    plan.plan_composite("value_help_completion", [], 3, used_blocks=Counter())
    assert [s for s, _, _ in seen] == ["plan_composite"] and "(none yet)\n\nRequirements:" in seen[0][1]


def test_plan_prompts_ask_for_features_maintainers_could_accept(factory, monkeypatch):
    seen = _stage_stub(monkeypatch, {"plan_composite": [_idea("completion", files=("core.py", "types.py", "formatting.py"))]})
    plan.plan_composite("value_help_completion", [], 3, used_blocks=Counter())
    prompt = seen[0][1]
    assert "never a bug fix" in prompt and "One main public object" in prompt
    assert "#740" in prompt and "#2710" in prompt and "{{" not in prompt  # the pack's declined ideas are filled in
