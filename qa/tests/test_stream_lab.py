"""无 Docker 的 Day 14 采证与清理回归。"""
import json
from unittest.mock import Mock

import pytest

from qa.fixtures.model_stub import FaultLog
from qa.stream_lab.__main__ import write
from qa.stream_lab.lab import Lab, wait


def test_day14_timeout_is_persistent():
  log = FaultLog()
  assert [log.take("slow", "slow") for _ in range(2)] == ["delay", "ok"]
  assert [log.take("always", "timeout") for _ in range(4)] == ["delay"] * 4


def test_day14_snapshot_filters_and_redacts():
  lab = Lab.__new__(Lab)
  lab.redis = Mock(return_value=[
    ["1-0", ["resumeId", "3", "retryCount", "0", "content", "private"]],
    ["2-0", ["resumeId", "33", "retryCount", "0"]],
    ["3-0", ["retryCount", "1", "resumeId", "3"]],
  ])
  lab.db = Mock(return_value=["COMPLETED", 1, 80])
  lab.events = Mock(return_value=["ok"])
  proof = lab.snapshot((3, "token", "private"))
  assert proof["ids"] == ["1-0", "3-0"]
  assert proof["retries"] == [0, 1]
  assert "private" not in json.dumps(proof)


@pytest.mark.parametrize("name", ["redis", "postgres", "app"])
def test_day14_unpause_on_exception(name):
  lab = Lab.__new__(Lab)
  lab.control = Mock()
  with pytest.raises(TimeoutError):
    with lab.paused(name):
      wait(lambda: False, limit=0)
  assert [c.args for c in lab.control.call_args_list] == [("pause", name), ("unpause", name)]


def test_day14_failed_report_preserved(tmp_path):
  rows = {"MQ-01": dict(title="重复投递", passed=False, events=["<mock>"])}
  write(tmp_path, rows)
  assert json.loads((tmp_path / "evidence.json").read_text(encoding="utf8")) == rows
  html = (tmp_path / "index.html").read_text(encoding="utf8")
  assert "未通过" in html and "&lt;mock&gt;" in html
