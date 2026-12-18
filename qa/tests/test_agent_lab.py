import json

import pytest

from qa.agent_lab.__main__ import DATA, ROOT, evaluate, save


def choice(args):
  call = dict(type="function", id="c1", function=dict(name="Skill", arguments=args))
  return dict(finish_reason="tool_calls", message={"tool_calls": [call]})


def test_skill_catalog():
  names = {p.parent.name for p in (ROOT / "app/src/main/resources/skills").glob("*/SKILL.md")}
  assert names == set(DATA["skills"])
  assert len(DATA["cases"]) == 10
  assert all(name is None or name in names for _, name in DATA["cases"])


def test_route_and_duplicates():
  c = choice('{"command":"frontend"}')
  assert evaluate(c, "frontend")["ok"]
  assert not evaluate(c, None)["ok"]
  c["message"]["tool_calls"] *= 2
  assert not evaluate(c, "frontend")["ok"]


@pytest.mark.parametrize("args", ["{bad", "{}", '{"command":"frontend","extra":true}',
                                  '{"command":"algorithm"}'])
def test_invalid_tool_arguments(args):
  assert not evaluate(choice(args), "frontend")["ok"]


def test_no_tool_needs_text():
  c = dict(finish_reason="stop", message={"content": "请说明岗位"})
  assert evaluate(c, None)["ok"]
  c["message"]["content"] = ""
  assert not evaluate(c, None)["ok"]


def test_partial_live_is_failure(tmp_path):
  save(dict(paid=True, java_complete=True, gradle=0,
            java=[dict(name="x", ok=True, issues=[])], live=[]), tmp_path)
  assert not json.loads((tmp_path / "result.json").read_text(encoding="utf8"))["passed"]
