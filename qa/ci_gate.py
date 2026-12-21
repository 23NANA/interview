"""CI 只读取本轮结果。pytest 返回码由 run_report 单独保留。"""
import argparse
import json
import os
import time
from pathlib import Path
from xml.etree import ElementTree

import httpx
import yaml


ROOT = Path(__file__).resolve().parent


def required(mode):
  if mode == "day9":
    cases = yaml.safe_load((ROOT / "data/faults.yaml").read_text(encoding="utf-8"))
    return {f"test_fault_flow[{row['id']}]" for row in cases}
  if mode == "day8":
    return {"test_interview_flow"}
  if mode == "offline":
    return {"test_saved_outputs", "test_scenario_matrix", "test_compare", "test_duplicate",
            "test_expanded_contract", "test_expanded_rag_labels", "test_expanded_agent_contract",
            "test_expanded_replay", "test_expanded_budget", "test_expanded_end_to_end",
            "test_frozen_cross_document_inputs", "test_cross_document_gate"}
  raise ValueError("不支持的 CI 模式")


def check(run, mode):
  xml = run / "junit.xml"
  html = run / "html/index.html"
  if not xml.is_file() or not html.is_file() or not html.stat().st_size:
    print("缺少本轮 JUnit 或 Allure HTML")
    return False
  cases = ElementTree.parse(xml).findall(".//testcase")
  missing = required(mode) - {case.get("name") for case in cases}
  failed = sum(any(case.find(t) is not None for t in ("failure", "error")) for case in cases)
  skipped = sum(case.find("skipped") is not None for case in cases)
  reports = list((run / "results").glob("*-result.json"))
  passed = sum(json.loads(p.read_text(encoding="utf-8"))["status"] == "passed" for p in reports)
  ok = bool(cases and not (missing or failed or skipped) and passed == len(cases) == len(reports))
  line = (f"**{mode}** {'PASS' if ok else 'FAIL'} | JUnit {len(cases)} | "
          f"失败 {failed} | 跳过 {skipped} | 缺失 {len(missing)} | Allure 通过 {passed}")
  print(line)
  if missing:
    print("缺少必测项", sorted(missing))
  if os.getenv("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
      out.write(line + "\n\n")
  return ok


def day8_port():
  return int(os.getenv("QA_DAY8_PORT", "18081"))


def wait_ready(mode, seconds=180):
  port = day8_port() if mode == "day8" else 19081
  deadline = time.monotonic() + seconds
  with httpx.Client(timeout=3, trust_env=False) as client:
    while time.monotonic() < deadline:
      try:
        res = client.get(f"http://127.0.0.1:{port}/api/resumes/health")
        res.raise_for_status()
        body = res.json()
        if body["code"] == 200 and body["data"]["status"] == "UP":
          if mode == "day8":
            return
          mock = client.get("http://127.0.0.1:19089/events/0000000000000000")
          if mock.status_code == 200 and mock.json() == {"events": []}:
            return
      except (httpx.HTTPError, ValueError, TypeError, KeyError):
        pass
      time.sleep(2)
  raise SystemExit(f"{mode} 在 {seconds} 秒内未就绪")


if __name__ == "__main__":
  parser = argparse.ArgumentParser()
  parser.add_argument("mode", choices=["day8", "day9"])
  wait_ready(parser.parse_args().mode)
