"""将两次 Day 14 证据对齐，保留原始报告。"""
import argparse
import json
from html import escape
from pathlib import Path


def compare(before, after):
  keys = [f"MQ-{i:02}" for i in range(1, 11)]
  if set(before) != set(keys) or set(after) != set(keys):
    raise ValueError("对比需要两份完整的十场景证据")
  parts = ["""<!doctype html><meta charset="utf-8"><title>Day 14 · 回归对比</title>
  <style>body{margin:4% auto;max-width:950px;font:16px/1.7 system-ui;color:#173351}
  table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:10px;
  border-bottom:1px solid #dde5ed}th{background:#173351;color:white}
  .ok{color:#08745f}.bad{color:#ae3320}pre{overflow:auto;background:#f2f6fa;padding:12px}
  summary{cursor:pointer}</style><h1>Day 14 · Redis Stream 回归对比</h1>
  <p>同一场景按编号对齐，展开可查看两轮原始记录。修复后额外检查主动重评与慢任务归属。</p>"""]
  totals = [sum(row["passed"] for row in run.values()) for run in (before, after)]
  parts.append(f"<h2>{totals[0]}/10 → {totals[1]}/10</h2>")
  parts.append("<table><tr><th>场景</th><th>修复前</th><th>修复后</th></tr>")
  for key in keys:
    parts.append(f"<tr><td>{key}　{escape(after[key]['title'])}</td>")
    for run in (before, after):
      ok = run[key]["passed"]
      text = escape(json.dumps(run[key], ensure_ascii=False, indent=2))
      parts.append('<td><details><summary class="{}">{}</summary><pre>{}</pre></details></td>'
                   .format("ok" if ok else "bad", "通过" if ok else "未通过", text))
    parts.append("</tr>")
  return "".join(parts) + "</table>"


if __name__ == "__main__":
  parser = argparse.ArgumentParser()
  parser.add_argument("before", type=Path)
  parser.add_argument("after", type=Path)
  args = parser.parse_args()
  html = compare(*(json.loads((p / "evidence.json").read_text(encoding="utf8"))
                   for p in (args.before, args.after)))
  (args.after / "comparison.html").write_text(html, encoding="utf8")
