"""Day 17. Real Spring AI callbacks locally, optional paid routing probes."""
import argparse
import json
import os
import subprocess
import time
import xml.etree.ElementTree as ET
from datetime import datetime

import httpx
import yaml

from ..quality.runner import ROOT, URL, config
from ..evaluation.report import table

DATA = yaml.safe_load((ROOT / "qa/data/day17.yaml").read_text(encoding="utf8"))
SYSTEM = """你是面试助手。用户明确要求出题且岗位能匹配目录时，调用一次 Skill，
command 必须为最具体的匹配名称。闲聊、不要求出题、岗位缺失或目录不支持时，
直接用中文简短回应或澄清，不调用工具。"""
FUNCTION = dict(name="Skill", description="加载面试技能。可选名称 " + ", ".join(DATA["skills"]),
                parameters=dict(type="object", properties={"command": {"type": "string"}},
                                required=["command"], additionalProperties=False))


def evaluate(choice, expected):
  msg = choice["message"]
  calls = msg.get("tool_calls") or []
  actual = []
  for call in calls:
    fn = call["function"]
    try:
      args = json.loads(fn["arguments"])
    except (TypeError, ValueError):
      args = None
    actual.append(dict(id=call.get("id"), type=call.get("type"), name=fn["name"], args=args))
  if expected is None:
    ok = not actual and choice["finish_reason"] == "stop" and bool((msg.get("content") or "").strip())
  else:
    ok = (len(actual) == 1 and choice["finish_reason"] == "tool_calls"
          and bool(actual[0]["id"]) and actual[0]["type"] == "function"
          and actual[0]["name"] == "Skill" and actual[0]["args"] == {"command": expected})
  return dict(ok=ok, actual=actual, text=msg.get("content"), finish=choice["finish_reason"])


def java(report):
  wrapper = ROOT / ("gradlew.bat" if os.name == "nt" else "gradlew")
  xml = ROOT / "app/build/day17/xml/TEST-interview.guide.common.ai.AgentToolTest.xml"
  previous = xml.stat().st_mtime_ns if xml.exists() else None
  ret = subprocess.run([str(wrapper), "--offline", "-I", "qa/day17.init.gradle",
                        ":app:test", "--tests", "*AgentToolTest"], cwd=ROOT, timeout=240)
  if not xml.exists() or xml.stat().st_mtime_ns == previous:
    raise RuntimeError("本次构建未生成新的 AgentToolTest 结果")
  report["gradle"] = ret.returncode
  for t in ET.parse(xml).iter("testcase"):
    issues = [e.get("message", e.tag)[:300] for e in t if e.tag in ("failure", "error", "skipped")]
    report["java"].append(dict(name=t.get("name"), ok=not issues, issues=issues))
  if len(report["java"]) < 26 + 60 * 3:
    raise ValueError("Java 场景未执行完整")
  report["java_complete"] = True


def live(report):
  key, model = config()
  report.update(model=model, system=SYSTEM, function=FUNCTION, max_tokens=400)
  if len(DATA["cases"]) != 10:
    raise ValueError("付费评测限定十条")
  with httpx.Client(timeout=35, trust_env=False,
                    headers={"Authorization": "Bearer " + key}) as c:
    for question, expected in DATA["cases"]:
      payload = dict(model=model, temperature=0, enable_thinking=False, max_tokens=report["max_tokens"],
                     tools=[dict(type="function", function=FUNCTION)], tool_choice="auto",
                     messages=[dict(role="system", content=SYSTEM),
                               dict(role="user", content=question)])
      start = time.monotonic()
      res = c.post(URL, json=payload)
      res.raise_for_status()
      body = res.json()
      row = evaluate(body["choices"][0], expected)
      row.update(question=question, expected=expected, usage=body["usage"], model=body["model"],
                 ms=round((time.monotonic()-start)*1000))
      report["live"].append(row)
      print(len(report["live"]), expected, row["ok"], flush=True)


def save(report, folder):
  j, r = report["java"], report["live"]
  jp, rp = [sum(x["ok"] for x in rows) for rows in (j, r)]
  count = 10 if report["paid"] else 0
  report["passed"] = (report.get("java_complete", False) and report["gradle"] == 0
                      and jp == len(j) and rp == len(r) == count)
  tokens = sum(x["usage"]["total_tokens"] for x in r)
  report["tokens"] = tokens
  (folder / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding="utf8")
  html = """<!doctype html><meta charset=utf-8><title>Day 17 · 工具调用</title>
  <style>body{margin:4%;font:15px system-ui;color:#173047}table{border-collapse:collapse;
  width:100%}td,th{padding:10px;border:1px solid #cdd;overflow-wrap:anywhere}
  th{background:#135457;color:white}tr:nth-child(even){background:#eef7fa}</style>
  <h1>Day 17 · Agent 工具调用</h1><a href="result.json">逐项证据</a>"""
  html += "<h2>" + ("通过" if report["passed"] else "失败或未完成") + "</h2>"
  html += f"<h2>Spring AI · {jp}/{len(j)}</h2><p>真实注册表及技能回调，模型由本机 HTTP 脚本模拟。</p>"
  html += table("场景 通过 异常", [[x["name"], x["ok"], x["issues"] or ""] for x in j])
  if count:
    html += f"<h2>真实模型路由 · {rp}/10 · {tokens} tokens</h2>"
    html += "<p>合成路由提示词。只记录首轮选择，不执行模型返回的指令。</p>"
    html += table("问题 期望 调用或回复 通过 毫秒", [[x["question"], x["expected"] or "不调用",
                  x["actual"] or x["text"], x["ok"], x["ms"]] for x in r])
  (folder / "index.html").write_text(html, encoding="utf8")
  print(folder, jp, len(j), rp, count, tokens, flush=True)


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument("--live", action="store_true", help="附加十次真实模型请求，可能计费")
  report = dict(paid=parser.parse_args().live, java=[], live=[])
  folder = ROOT / "qa/reports" / datetime.now().strftime("day17-%Y%m%d-%H%M%S-%f")
  folder.mkdir(parents=True)
  try:
    java(report)
    if report["paid"]:
      live(report)
  finally:
    save(report, folder)
  if not report["passed"]:
    raise SystemExit(1)


if __name__ == "__main__":
  main()
