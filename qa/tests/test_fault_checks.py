from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yaml

from ..core.fault_checks import check_outcome
from ..fixtures.model_stub import FaultLog, PLANS


def test_scenario_matrix():
  path = Path(__file__).resolve().parents[1] / "data" / "faults.yaml"
  rows = yaml.safe_load(path.read_text(encoding="utf-8"))
  assert len(rows) == len(PLANS)
  assert {row["id"] for row in rows} == set(PLANS)
  for row in rows:
    log = FaultLog()
    for _ in row["events"]:
      log.take("sample", row["id"])
    assert log.read("sample") == row["events"]


def test_parallel_attempts_isolated():
  log = FaultLog()
  with ThreadPoolExecutor(max_workers=4) as pool:
    actions = list(pool.map(lambda _: log.take("one", "server"), range(8)))
  assert actions.count("500") == 1
  assert actions.count("ok") == 7
  assert log.take("two", "server") == "500"
  assert log.read("unused") == []


def test_reject_zero_score_fallback():
  case = dict(events=["500", "500"], retries=[0], state="FAILED")
  evidence = dict(events=case["events"], states=["COMPLETED"], rows=1, score=0,
                  db=dict(rows=1, score=0, status="COMPLETED"),
                  stream=dict(pending=0, lag=0, retries=[0]))
  with pytest.raises(AssertionError, match="不应标记为成功"):
    check_outcome(case, evidence)


@pytest.mark.parametrize("key,wrong", [
  ("pending", 1), ("lag", 1), ("retries", [0, 1, 2, 3, 4]),
])
def test_reject_retry_mismatch(key, wrong):
  case = dict(events=["db-reject"] * 4, retries=[0, 1, 2, 3], state="FAILED")
  evidence = dict(events=case["events"], states=["FAILED"], rows=0, score=None, error=True,
                  db=dict(rows=0, score=None, status="FAILED"),
                  stream=dict(pending=0, lag=0, retries=case["retries"]))
  check_outcome(case, evidence)
  evidence["stream"][key] = wrong
  with pytest.raises(AssertionError):
    check_outcome(case, evidence)
