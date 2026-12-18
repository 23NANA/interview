import pytest

from ..verify_docker import check_model


def test_reject_completed_fallback():
  report = {"passed": False}
  with pytest.raises(AssertionError, match="兜底"):
    check_model("分析过程中出现错误: HTTP 400 Arrearage", report)
  assert report["provider_error"] == "Arrearage"
  assert report["model_result"] == "fallback"
  assert not report["passed"]


def test_accept_normal_summary():
  report = {}
  check_model("项目经验描述较少，建议补充可验证的成果。", report)
  assert report["model_result"] == "analysis"
