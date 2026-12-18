import json

import pytest

from qa.quality.report import match, summary
from qa.quality.runner import cases, parse


def test_frozen_inputs():
  rows = cases()
  assert sum(r["holdout"] for r in rows) == 4
  assert sum(not r["expected"] for r in rows) == 4
  for r in rows:
    assert all(d in r["context"] for d in r["docs"])
    assert 1 <= len(r["docs"]) <= 3


def test_normalized_facts():
  assert match("80GB", "配额 **80 GB**")
  assert match("14days", "保留14天")
  assert not match("80GB", "180GB")
  assert not match("east", "northeast")


def test_judge_rejects_misaligned_or_string_scores():
  row = dict(id="1", faithful=True, relevant=True, complete=True, reason="一致")
  raw = json.dumps(dict(rows=[row]))
  assert parse(raw, ["1"]) == [row]
  with pytest.raises(ValueError):
    parse(raw, ["2"])
  row["faithful"] = "false"
  with pytest.raises(ValueError):
    parse(json.dumps(dict(rows=[row])), ["1"])


def test_incomplete_run_cannot_pass():
  with pytest.raises(ValueError):
    summary(cases())


def test_dimension_inputs_are_blind():
  from qa.quality.runner import judge_input
  row = dict(cases()[1], id="test", answer="80GB", target=[True]*3)
  assert set(judge_input(row, "faithful")) == {"id", "answer", "context"}
  assert set(judge_input(row, "relevant")) == {"id", "answer", "question"}
  assert set(judge_input(row, "complete")) == {"id", "answer", "question", "context"}


def test_dimension_reason_is_required():
  raw = json.dumps({"rows": [{"id": "x", "ok": False, "reason": ""}]})
  with pytest.raises(ValueError):
    parse(raw, ["x"], ("ok",))


def test_cross_product_scope():
  from qa.quality.compare import scoped
  answer = "Cedar region — east（DOC06）\nAtlas quota — 80GB（DOC01）"
  r = dict(cases()[15], answer=answer)
  assert scoped(r)
  assert not scoped(dict(r, answer=answer + "\nCedar quota — 64GB（DOC05）"))
  assert not scoped(dict(r, answer=answer.replace("DOC01", "DOC03")))


def test_calibration_failures_are_separate_from_main_scores(tmp_path):
  from qa.quality.report import finish
  from qa.quality.runner import CONTROLS

  data = cases()
  rows = []
  for r in data + [r for r in data if r["holdout"]]:
    answer = "，".join(r["facts"]) if r["expected"] else "未提供"
    rows.append(dict(r, id=str(len(rows)), answer=answer,
                     judge=dict(faithful=True, relevant=True, complete=True, reason="测试")))
  for n, answer, target in CONTROLS:
    rows.append(dict(rows[n-1], answer=answer, target=target))
  run = dict(model="offline", rows=rows, calls=[])
  with pytest.raises(SystemExit) as error:
    finish(tmp_path, run)
  assert error.value.code == 1 and run["status"] == "review"
  assert run["stats"]["facts"] == 16 and run["stats"]["controls"] == 1
  assert run["stats"]["complete"] == 20 and run["stats"]["stable"] == 4
