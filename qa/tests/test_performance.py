import pytest

from qa.performance.metrics import check_batch, percentiles, summary
from qa.fixtures.model_stub import FaultLog


def test_distribution():
  assert percentiles([])["p95"] is None
  assert percentiles(range(100, 0, -1)) == dict(p50=50, p95=95, p99=99)
  data = summary([dict(ms=15), dict(error="timeout")], 2)
  assert (data["tps"], data["error_pct"], data["p99"]) == (0.5, 50, 15)


def batch():
  return dict(scenario="duplicate", expected=1,
              uploads=[dict(id=1, duplicate=d) for d in (False, True)],
              jobs=[dict(id=1, completed=True, status="COMPLETED", analyses=1, score=80,
                         retries=[0])], events={"abc": ["wait"]}, queue=[[0, 1], [0, 0]],
              objects=["one.pdf"], timings={"abc": [dict(action="wait")]})


def test_duplicate():
  data = batch()
  assert not check_batch(data)
  data["uploads"][1] = dict(id=2, duplicate=False)
  assert check_batch(data)


@pytest.mark.parametrize("change", [dict(analyses=2), dict(status="FAILED"), dict(retries=[]),
                                    dict(completed=False), dict(score=0)])
def test_task_failure(change):
  data = batch()
  data["jobs"][0].update(change)
  assert check_batch(data)


def test_pending_or_double_call():
  data = batch()
  data["queue"].append([0, 1])
  data["events"]["abc"].append("wait")
  assert len(check_batch(data)) == 3


def test_model_timing_isolation():
  log = FaultLog()
  log.record("a", "delay", 123, 5000)
  assert log.timing("a")[0]["duration_ms"] == 5000
  assert log.timing("b") == []


def test_rate_limit_is_separate_from_upload_errors():
  data = batch()
  data.update(scenario="limit", expected=5, objects=list(range(5)),
              jobs=[dict(data["jobs"][0], id=i) for i in range(5)],
              uploads=[dict(id=i, duplicate=False, token=i) for i in range(5)] +
                      [dict(token=i, error="code 8001") for i in range(5, 8)],
              events={i: ["wait"] if i < 5 else [] for i in range(8)},
              timings={i: [dict(action="wait")] if i < 5 else [] for i in range(8)})
  assert not check_batch(data)
  data["uploads"][-1]["error"] = "code 2003"
  assert check_batch(data)
  data["uploads"][-1]["error"] = "code 8001"
  data["events"][7] = ["wait"]
  assert "被限流请求触发模型" in check_batch(data)
