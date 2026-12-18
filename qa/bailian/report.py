import json
from collections import defaultdict
from pathlib import Path

from ..evaluation.report import table


def usage(calls):
  totals = defaultdict(lambda: [0, 0, 0, 0])
  for event in calls:
    row = totals[event["phase"], event["model"]]
    row[0] += 1
    for i, field in enumerate(("prompt_tokens", "completion_tokens", "total_tokens"), 1):
      row[i] += event.get("tokens", {}).get(field, 0)
  return [[phase, model, *row] for (phase, model), row in totals.items()]


def render(folder, data):
  html = """<!doctype html><meta charset=utf-8><title>百炼真实链路验收</title>
  <style>body{margin:4%;font:16px system-ui;color:#173047}div{overflow:auto}
  table{width:100%;border-collapse:collapse}td,th{padding:10px;border:1px solid #cdd}
  td{white-space:pre-wrap;overflow-wrap:anywhere}th{background:#135457;color:white}
  tr:nth-child(even){background:#eef7fa}</style>
  <h1>百炼 · 真实链路验收</h1><a href="result.json">脱敏调用记录</a>
  <p>仅使用合成资料。通过表示调用和落库等工程断言成立。回答质量按下表单独判断。</p>"""
  html += "<h2>" + ("本次所选链路通过" if data["passed"] else "未通过或中断") + "</h2>"
  html += table("链路 状态", data["checks"].items())
  html += table("阶段 模型 请求 输入 输出 合计", usage(data["calls"]))
  if "resume" in data:
    d = data["resume"]
    html += "<h2>简历评分</h2>" + table("检查 结果", [
      (k, d.get(k)) for k in ["states", "postgres", "minio", "redis", "analysis", "model_result"]])
  agent = [e for e in data["calls"] if e["phase"] == "agent"]
  if agent:
    html += "<h2>真实工具回合</h2>" + table("结束原因 调用编号 回传编号 参数 技能正文命中 最终回答", [
      [e.get(k) for k in ("finish", "call_id", "returned", "args", "skill_body", "answer")]
      for e in agent])
  if "rag" in data:
    d = data["rag"]
    html += "<h2>知识库 · Top-3</h2>"
    html += table("宏召回 事实出现/16 拒答信号/4", [[d.get(k) for k in ["recall","facts","refusals"]]])
    html += table("编号 问题 相关文档 实际顺序 预期 回答 规则命中", [
      [r[k] for k in ("n", "question", "expected", "docs", "facts", "answer", "hit")]
      for r in d.get("rows", [])])
  (folder / "index.html").write_text(html, encoding="utf8")


if __name__ == "__main__":
  import sys
  dest = Path(sys.argv[1])
  render(dest, json.loads((dest / "result.json").read_text(encoding="utf8")))
