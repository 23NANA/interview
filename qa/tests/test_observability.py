from io import BytesIO
from decimal import Decimal

from qa.observability.exporter import events, metrics, read_resp


def test_private_event_allowlist(tmp_path):
  trace = "f"*32
  path = tmp_path / "events"
  path.write_text(f"{trace} model ok 1000000 3 2\n{trace} personal ok 1 1 1\n"
                  "question=private\n", encoding="utf8")
  rows = events(path)
  assert len(rows) == 1 and rows[0]["trace"] == trace
  text = metrics(rows, (2, 1))
  assert trace not in text and "private" not in text
  assert 'rag_duration_seconds_total{stage="model",status="ok"} 0.001\n' in text
  assert "rag_stream_pending 1\n" in text and "rag_stream_lag 2\n" in text


def test_unknown_is_not_zero():
  text = metrics([], None)
  assert "rag_stream_available 0" in text
  assert "rag_stream_lag" not in text and "rag_stream_pending" not in text
  assert read_resp(BytesIO(b"*2\r\n$3\r\nlag\r\n$-1\r\n")) == ["lag", None]


def test_simulated_price(monkeypatch):
  monkeypatch.setenv("QA_PROMPT_PER_MILLION", "2")
  monkeypatch.setenv("QA_COMPLETION_PER_MILLION", "8")
  rows = [dict(stage="model", status="ok", ns=1, prompt=1, completion=1)] * 2
  samples = dict(line.split() for line in metrics(rows, (0, 0)).splitlines())
  assert Decimal(samples["rag_estimated_cny_total"]) == Decimal("0.00002")


def test_timeline_only_shows_firing_alerts():
  from qa.observability.report import timeline

  samples = [dict(metric={"__name__": "ALERTS", "alertname": name, "alertstate": state},
                  values=[[100, "1"]]) for name, state in
             [("ModelFailure", "firing"), ("VectorBacklog", "pending")]]
  html = timeline(samples)
  assert "ModelFailure" in html and "VectorBacklog" not in html


def test_incomplete_report_is_not_green(tmp_path):
  from qa.observability.report import render

  render(tmp_path, dict(full=True, passed=False, checks={"partial": True}, traces={}))
  assert "未通过" in (tmp_path / "index.html").read_text(encoding="utf8")
