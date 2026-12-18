from contextlib import ExitStack
import json
from pathlib import Path
import time
from uuid import uuid4

import httpx
import pytest
import yaml

from ..api.auth_api import AuthApi
from ..api.resume_api import ResumeApi
from ..config.settings import Settings
from ..core.assertions import result
from ..core.base_client import BaseClient
from ..core.fault_checks import await_terminal, check_outcome, database, stream
from ..core.reporting import attach_summary, step
from ..core.resume_files import pdf
from ..verify_docker import login


ROOT = Path(__file__).resolve().parents[1]
CASES = yaml.safe_load((ROOT / "data/faults.yaml").read_text(encoding="utf-8"))
pytestmark = [pytest.mark.live, pytest.mark.day9]


def remove(api, key):
  with step("清理本轮合成简历"):
    result(api.delete_resume(key))
    result(api.get_resume_detail(key), 2001)


@pytest.mark.parametrize("scenario", CASES, ids=[c["id"] for c in CASES])
def test_fault_flow(scenario, settings, pytestconfig):
  token = uuid4().hex[:16]
  tag = f"day9-{scenario['id']}-{token}"
  with ExitStack() as cleanup:
    monitor = cleanup.enter_context(httpx.Client(base_url="http://127.0.0.1:19089",
                                                 timeout=5, trust_env=False))
    assert monitor.get(f"/events/{token}").json() == {"events": []}
    client = BaseClient(Settings("http://127.0.0.1:19081", 30, settings.log_level))
    cleanup.callback(client.close)
    api = ResumeApi(client)
    with step("登录隔离环境并上传带场景标记的合成 PDF"):
      login(client, ROOT / "day9-account.json")
      cleanup.callback(lambda: result(AuthApi(client).logout()))
      before = {row["id"] for row in result(api.get_resume_list())}
      file = (tag + ".pdf", pdf(tag), "application/pdf")
      started = time.monotonic()
      data = result(api.upload_resume({"file": file}))
      key = data["resume"]["id"]
      assert type(key) is int and key > 0 and key not in before
      assert data["duplicate"] is False and data["resume"]["filename"] == file[0]
      cleanup.callback(remove, api, key)

    with step("等待异步任务进入成功或失败终态"):
      detail, states = await_terminal(api, key)
      elapsed = round(time.monotonic() - started, 2)
    with step("按简历 ID 核对模型请求、消息重试和落库记录"):
      analyses = detail["analyses"] or []
      row = analyses[0] if analyses else {}
      summary = row.get("summary") or ""
      evidence = dict(scenario=scenario["id"], resume_id=key, states=states,
                      elapsed_s=elapsed, rows=len(analyses), score=row.get("overallScore"),
                      error=bool(detail.get("analyzeError")),
                      fallback=summary.startswith("分析过程中出现错误"),
                      valid_summary=summary == "QA fixture resume",
                      events=monitor.get(f"/events/{token}").json()["events"],
                      db=database(key), stream=stream(key))
      evidence["expected"] = scenario
      attach_summary("重试证据", **evidence)
      print(json.dumps(evidence))
      results = pytestconfig.getoption("allure_report_dir", default=None)
      if results:
        output = Path(results).parent / "evidence.jsonl"
        with output.open("a", encoding="utf-8") as handle:
          handle.write(json.dumps(evidence) + "\n")
      check_outcome(scenario, evidence)
