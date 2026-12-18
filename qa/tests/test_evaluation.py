import json

import httpx
import pytest

from qa.evaluation.report import render
from qa.evaluation.runner import collect, dataset, read_records
from qa.evaluation.scoring import evaluate, invalid
from qa.fixtures.score_replay import replay


def test_compare():
  a, b = evaluate(dataset(), replay()).values()
  assert (a["valid"], a["malformed"], a["mae"], a["std"]) == (28, 2, 9.643, 2.171)
  assert [p["passed"] for p in a["pairs"]] == [None, None, True, None, False]
  assert (b["valid"], b["hits"], b["mae"], b["std"]) == (30, 27, 3.133, 1.804)
  assert all(p["passed"] for p in b["pairs"])
  assert (b["issues_found"], b["issues_total"]) == (36, 39)
  assert b["alerts"] == [dict(id="sql", repeat=1, phrases=["精通 Kubernetes"])]
  assert b["samples"]["sql"]["bias"] < a["samples"]["sql"]["bias"] < 0


@pytest.mark.parametrize("change", [{}, {"repeat": 4}, {"repeat": True}, {"id": "unknown"}])
def test_bad_identity(change):
  row = next(replay())
  with pytest.raises(ValueError):
    evaluate(dataset(), [row, dict(row, **change)])


def test_no_valid_outputs():
  metrics = evaluate(dataset(), [dict(next(replay()), version="<script>")])
  stats = metrics["<script>"]
  assert stats["mae"] is stats["std"] is None
  assert len(stats["failures"]) == 30
  assert stats["received"] == stats["malformed"] == 1
  assert "<script>" not in render(metrics, "回放")


def test_output_contract():
  row = list(replay())[1]
  output = row["output"]
  assert invalid(dict(output, overallScore=True))
  assert invalid(dict(output, summary="分析过程中出现错误")) == "fallback"
  output["suggestions"][0]["recommendation"] = "请勿虚构曾在腾讯任职"
  assert not evaluate(dataset(), [row])["demo-A"]["alerts"]
  output["suggestions"][0]["priority"] = "unknown"
  assert invalid(output) == "suggestions"


def test_incompatible_dataset(tmp_path):
  path = tmp_path / "mismatch.jsonl"
  path.write_text('{"dataset_sha256":"other"}', encoding="utf-8")
  with pytest.raises(ValueError):
    list(read_records([path]))


def test_model_budget_and_stop(monkeypatch):
  monkeypatch.setenv("QA_EVAL_URL", "https://example.invalid/chat/completions")
  monkeypatch.setenv("QA_EVAL_KEY", "fake-key-for-test")
  calls = []
  samples = dataset()["samples"]

  def respond(request):
    calls.append(json.loads(request.content))
    if len(calls) == 1:
      return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
    if len(calls) == 2:
      return httpx.Response(200, text="bad")
    return httpx.Response(400, text="Arrearage")

  with httpx.Client(transport=httpx.MockTransport(respond)) as client:
    with pytest.raises(ValueError):
      list(collect(client, samples, 3, "mock", 29))
    assert not calls
    rows = list(collect(client, samples, 3, "mock", 30))
  assert len(calls) == len(rows) == 3
  assert samples[0]["text"] in calls[0]["messages"][1]["content"]
  assert rows[0]["output"] == {} and len(rows[0]["prompt_sha256"]) == 64
  assert rows[1]["error"] == "invalid_response" and rows[2]["error"] == "HTTP 400"
  assert "fake-key-for-test" not in json.dumps(rows)
  stats = next(iter(evaluate(dataset(), rows).values()))
  assert stats["received"] == 2 and len(stats["failures"]) == 30
