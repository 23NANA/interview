"""按 resume-analysis-system.st 的输出格式检查原始模型 JSON。"""
import json
import os
from pathlib import Path

import pytest

from .evaluation.scoring import LIMITS, score_error


def check_scores(output):
  error = score_error(output)
  assert error is None, error


def test_full_marks():
  check_scores({"overallScore": 100, "scoreDetail": LIMITS})


@pytest.mark.parametrize("bad", [41, -1, True, "40", None])
def test_invalid_project_score(bad):
  detail = dict(LIMITS, projectScore=bad)
  with pytest.raises(AssertionError, match="projectScore"):
    check_scores({"overallScore": 100, "scoreDetail": detail})


def test_saved_outputs():
  location = os.getenv("QA_SCORE_JSONL")
  if not location:
    pytest.skip("未指定脱敏模型输出 QA_SCORE_JSONL")
  lines = Path(location).read_text(encoding="utf-8-sig").splitlines()
  assert lines, "模型输出文件为空"
  for number, line in enumerate(lines, 1):
    try:
      check_scores(json.loads(line))
    except (AssertionError, KeyError, ValueError, TypeError) as exc:
      pytest.fail(f"第 {number} 行评分格式或范围异常，{exc}", pytrace=False)
