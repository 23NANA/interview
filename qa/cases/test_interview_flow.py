"""真实 Docker 后端 + 确定性模型服务。仅访问独立的本机 Day 8 栈。"""
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest

from ..api.auth_api import AuthApi
from ..api.interview_api import InterviewApi
from ..api.resume_api import ResumeApi
from ..ci_gate import day8_port
from ..config.settings import Settings
from ..core.assertions import result
from ..core.base_client import BaseClient
from ..core.polling import wait_completed
from ..core.reporting import attach_summary, step
from ..core.resume_files import pdf
from ..verify_docker import login


pytestmark = [pytest.mark.live, pytest.mark.day8]
ROOT = Path(__file__).resolve().parents[1]
ANSWERS = (
  "Use isolated accounts, unique records and teardown.",
  "Poll until a terminal state with a deadline.",
  "Inspect EXPLAIN and index predicates by selectivity.",
)


def remove_session(api, sid):
  with step("删除本轮面试并确认列表已更新"):
    result(api.delete(sid))
    assert all(s["sessionId"] != sid for s in result(api.sessions()))


def remove_resume(api, key):
  with step("删除本轮简历并确认详情不可见"):
    result(api.delete_resume(key))
    result(api.get_resume_detail(key), 2001)


def test_interview_flow(settings, pytestconfig):
  """上传合成 PDF → 三题面试 → 异步评估 → 核对报告与 PDF → 清理"""
  with ExitStack() as cleanup:
    port = day8_port()
    client = BaseClient(Settings(f"http://127.0.0.1:{port}", settings.timeout, settings.log_level))
    cleanup.callback(client.close)
    with step("登录独立的 Day 8 测试账号"):
      account = "day8-account.json" if port == 18081 else f"day8-{port}-account.json"
      login(client, ROOT / account)
      cleanup.callback(lambda: result(AuthApi(client).logout()))
    resumes = ResumeApi(client)
    api = InterviewApi(client)
    name = "day8-" + uuid4().hex[:12]
    with step("上传合成 PDF，等待简历评分落库"):
      before = {r["id"] for r in result(resumes.get_resume_list())}
      file = (name + ".pdf", pdf(name), "application/pdf")
      data = result(resumes.upload_resume({"file": file}))
      assert data["duplicate"] is False
      key = data["resume"]["id"]
      assert type(key) is int and key > 0 and key not in before
      assert data["resume"]["filename"] == file[0]
      cleanup.callback(remove_resume, resumes, key)
      resume = wait_completed(lambda: result(resumes.get_resume_detail(key)), "analyzeStatus")
      assert name in resume["resumeText"]
      assert resume["analyses"][0]["summary"] == "QA fixture resume"
      assert resume["analyses"][0]["overallScore"] == 80

    with step("创建三题面试并验证简历关联"):
      existing = {s["sessionId"] for s in result(api.sessions())}
      session = result(api.create(key, resume["resumeText"]))
      sid = session["sessionId"]
      assert sid and sid not in existing
      linked = next(s for s in result(api.sessions()) if s["sessionId"] == sid)
      assert linked["resumeId"] == key
      cleanup.callback(remove_session, api, sid)
      assert session["totalQuestions"] == len(session["questions"]) == len(ANSWERS)
      assert session["currentQuestionIndex"] == 0
      with step("未完成会话应复用原 ID"):
        resumed = result(api.create(key, resume["resumeText"]))
        assert resumed["sessionId"] == sid

    for index, answer in enumerate(ANSWERS):
      with step(f"获取并提交第 {index + 1} 题"):
        current = result(api.question(sid))
        assert current["completed"] is False
        q = current["question"]
        assert q["questionIndex"] == index
        assert q["question"] == session["questions"][index]["question"]
        assert q["question"].startswith(f"QA{index + 1}:")
        sent = result(api.answer(sid, index, answer))
        assert sent["currentIndex"] == index + 1
        assert sent["hasNextQuestion"] is (index + 1 < len(ANSWERS))

    with step("末题自动交卷，等待消费者保存评估结果"):
      assert result(api.question(sid))["completed"] is True
      report = wait_completed(lambda: result(api.details(sid)), "evaluateStatus")
      assert report["sessionId"] == sid
      assert report["overallScore"] == 81
      assert report["overallFeedback"] == "QA fixture summary"
      assert len(report["answers"]) == 3
      for i, row in enumerate(sorted(report["answers"], key=lambda r: r["questionIndex"])):
        assert row["questionIndex"] == i and row["userAnswer"] == ANSWERS[i]
        assert row["score"] == 80 + i
        assert row["feedback"] == f"feedback-{i}"
      attach_summary("固定样本评分", total=report["overallScore"], answers=3)

    with step("导出并解析 PDF，核对三题内容"):
      response = api.export(sid)
      assert response.status_code == 200
      assert response.headers["content-type"].startswith("application/pdf")
      assert response.content.startswith(b"%PDF-")
      with pymupdf.open(stream=response.content, filetype="pdf") as doc:
        text = "".join(page.get_text() for page in doc)
        assert all(f"QA{i}:" in text for i in range(1, 4))
        attach_summary("PDF 信息", pages=len(doc), bytes=len(response.content))
      results = pytestconfig.getoption("allure_report_dir", default=None)
      if results:
        (Path(results).parent / "sample-interview.pdf").write_bytes(response.content)
