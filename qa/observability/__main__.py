import argparse
import getpass
import json
import re
import secrets
import tempfile
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import httpx

from ..core.assertions import result
from ..rag.__main__ import API, client, login, query, upload
from ..rag.stack import ROOT, Stack

EX = "http://127.0.0.1:21991"
PROM = "http://127.0.0.1:21990"
GF = "http://127.0.0.1:21930"


class Lab(Stack):
  layers = Stack.layers + ("day19",)

  def __init__(self):
    super().__init__()
    self.project = "interview-day19-" + secrets.token_hex(5)
    self.env["QA_GRAFANA_PASSWORD"] = secrets.token_hex(16)


def wait(check, timeout=40):
  until = time.monotonic() + timeout
  while time.monotonic() < until:
    try:
      val = check()
      if val:
        return val
    except httpx.HTTPError:
      pass
    time.sleep(.5)
  raise TimeoutError("等待监控状态超时")


def get(c, url, **kwargs):
  res = c.get(url, **kwargs)
  res.raise_for_status()
  return res.json()


def run(lab, c, data):
  def verify(name, ok):
    data["checks"][name] = bool(ok)
    print(name, bool(ok), flush=True)

  def queue():
    text = c.get(EX + "/metrics").text
    return {k: int(v) for k, v in re.findall(r"^rag_stream_(\w+) (\d+)$", text, re.M)}

  def sample(expr):
    return get(c, PROM + "/api/v1/query", params={"query": expr})["data"]["result"]

  def firing(name):
    alerts = sample('ALERTS{alertname="' + name + '",alertstate="firing"}')
    if alerts:
      data.setdefault("alerts", {})[name] = alerts
    return bool(alerts)

  def resolved(name):
    return (sample('up{job="day19"} == 1') and sample('rag_stream_available == 1')
            and name in data.get("alerts", {}) and not firing(name))

  def capture(name, res):
    data["traces"][name] = res.headers.get("X-Trace-Id", "")
    return res

  full = data["prometheus"]
  if full:
    wait(lambda: sample('up{job="day19"} == 1'))
    if data["full"]:
      auth = ("admin", lab.env["QA_GRAFANA_PASSWORD"])
      board = wait(lambda: get(c, GF + "/api/dashboards/uid/day19", auth=auth))["dashboard"]
      verify("Grafana 六个面板加载", len(board["panels"]) == 6)
    time.sleep(2)
  ids = []
  for tag, text in [("DOC01", "Atlas quota: 80GB. QA19WAIT"), ("DOC02", "Atlas region: west.")]:
    res = capture(tag, upload(c, tag, "txt", tag + " " + text))
    ids.append(result(res)["knowledgeBase"]["id"])
  data["peak"] = wait(lambda: (q if (q := queue()).get("pending", 0) and q.get("lag") else None), 10)
  verify("消费组同时存在 lag 和 pending", data["peak"]["available"] == 1)
  if full:
    verify("积压告警触发", wait(lambda: firing("VectorBacklog"), 12))

  def ready():
    states = result(c.get(API + "/list"))
    return len(states) == 2 and all(r["vectorStatus"] == "COMPLETED" for r in states)

  wait(ready, 80)
  wait(lambda: queue() == dict(available=1, lag=0, pending=0))
  data["drained"] = queue()
  verify("向量已落库且消费组清空", len(lab.vectors()) == 2)
  if full:
    verify("积压告警恢复", wait(lambda: resolved("VectorBacklog")))
  for name in ("success", "failure", "recovery"):
    q = "Atlas quota 是多少？" + (" QA19FAIL" if name == "failure" else "")
    res = capture(name, query(c, ids, q))
    if name == "failure":
      result(res, 6004)
      verify("模型失败返回安全错误", "QA19FAIL" not in res.text and "fixture rejection" not in res.text)
    else:
      verify(name + " 正常回答", "80GB" in result(res)["answer"])
  events = data["events"] = get(c, EX + "/events")
  traces = data["traces"]
  verify("独立请求标识", len(set(traces.values())) == 5 and all(
    re.fullmatch("[a-f0-9]{32}", t) for t in traces.values()))
  for name, trace in traces.items():
    part = [r for r in events if r["trace"] == trace]
    stages = {"upload", "publish", "vectorize"} if name.startswith("DOC") else {
      "query", "retrieve", "model"}
    verify(name + " 阶段关联", {r["stage"] for r in part} == stages and all(
      r["ns"] > 0 and (r["status"] == "error") == (name == "failure" and r["stage"] == "model")
      for r in part))
  metrics = data["metrics"] = c.get(EX + "/metrics").text
  verify("指标无原文或请求标识", all(t not in metrics for t in [*traces.values(), "Atlas", "QA19"]))
  verify("模型调用及错误计数", 'rag_calls_total{stage="model",status="ok"} 2\n' in metrics
         and 'rag_calls_total{stage="model",status="error"} 1\n' in metrics)
  cost = re.search(r"^rag_estimated_cny_total (\S+)$", metrics, re.M)
  verify("输入输出用量与模拟费用", all(f'rag_tokens_total{{kind="{k}"}} 2\n' in metrics
         for k in ("prompt", "completion")) and cost and Decimal(cost[1]) == Decimal("0.00002"))
  if full:
    verify("模型错误告警触发", wait(lambda: firing("ModelFailure")))
    verify("Prometheus 采集与本地计数一致", wait(lambda: sample(
      'rag_calls_total{stage="model",status="ok"} == 2')))
    if data["full"]:
      data["panels"] = {}
      for panel in reversed(board["panels"]):
        res = get(c, GF + "/api/datasources/proxy/uid/day19/api/v1/query",
                  auth=auth, params={"query": panel["targets"][0]["expr"]})
        verify("Grafana 查询 " + panel["title"], res["data"]["result"])
        data["panels"][panel["title"]] = res["data"]["result"]
    verify("模型错误告警恢复", wait(lambda: resolved("ModelFailure")))
    end = int(time.time())
    data["series"] = get(c, PROM + "/api/v1/query_range", params=dict(
      query='{__name__=~"rag_stream_lag|rag_stream_pending|ALERTS",job="day19"}',
      start=end-60, end=end, step="1s"))["data"]["result"]
    verify("Prometheus 保存两种积压峰值", all(
      any(s["metric"]["__name__"] == key and any(float(v) > 0 for _, v in s["values"])
          for s in data["series"]) for key in ["rag_stream_pending", "rag_stream_lag"]))
    verify("故障前采集健康", not firing("MonitorUnavailable") and bool(sample('up{job="day19"} == 1')))
    lab.compose("stop", "-t", "1", "exporter")
    try:
      verify("采集器离线告警触发", wait(lambda: firing("MonitorUnavailable"), 45))
    finally:
      lab.compose("start", "exporter")
    verify("采集器恢复且历史计数保留", wait(lambda: resolved("MonitorUnavailable")
           and sample('rag_calls_total{stage="model",status="ok"} == 2')))


def main():
  parser = argparse.ArgumentParser()
  mode = parser.add_mutually_exclusive_group()
  mode.add_argument("--core", action="store_true", help="跳过 Prometheus 和 Grafana")
  mode.add_argument("--prom-only", action="store_true", help="跳过 Grafana")
  mode.add_argument("--demo", action="store_true", help="验证后保留本机看板十分钟")
  args = parser.parse_args()
  full = not args.core and not args.prom_only
  folder = ROOT / "qa/reports" / datetime.now().strftime("day19-%Y%m%d-%H%M%S-%f")
  folder.mkdir(parents=True)
  data = dict(checks={}, traces={}, full=full, prometheus=not args.core, passed=False)
  lab = Lab()
  if args.demo and full:
    password = getpass.getpass("为本次 Grafana 演示设置临时密码（至少 12 位）：")
    if len(password) < 12:
      parser.error("密码太短")
    lab.env["QA_GRAFANA_PASSWORD"] = password
  print(folder, lab.project, flush=True)
  try:
    services = [] if args.core else ["prometheus"]
    if full:
      services.append("grafana")
    lab.start(3)
    lab.compose("up", "-d", "exporter", *services)
    with tempfile.TemporaryDirectory() as tmp, client() as c:
      login(c, Path(tmp) / "account.json")
      run(lab, c, data)
    data["passed"] = all(data["checks"].values())
  finally:
    (folder / "result.json").write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                        encoding="utf8")
    try:
      if args.demo and full and data["passed"]:
        print(GF + "/d/day19", "admin", flush=True)
        time.sleep(600)
    finally:
      lab.stop()
    from .report import render
    render(folder, data)
  if not data["passed"]:
    raise SystemExit(1)


if __name__ == "__main__":
  main()
