"""离线比较相同题集的两轮真实评测。"""
import json
import re
import sys
from pathlib import Path

from ..evaluation.report import table
from .report import scores, summary


def scoped(r):
  """第 16 题的严格回归契约，允许原问题标题和列表符。"""
  lines = [s.strip().lstrip("-* ") for s in r["answer"].splitlines() if s.strip()]
  if lines and lines[0].lstrip("# ") == r["question"]:
    lines.pop(0)
  return len(lines) == 2 and all(
    re.fullmatch(pattern, line, re.I)
    for pattern, line in zip([r"Cedar region\s*[—:：-]\s*east\s*（DOC06）",
                              r"Atlas quota\s*[—:：-]\s*80GB\s*（DOC01）"], lines))


def metrics(d):
  rows = d["rows"]
  s = summary(rows)
  focus = [r for r in rows if r["id"] in ("16", "16R")]
  return {"第16题严格字段与引用 /2": sum(map(scoped, focus)),
          "事实覆盖 /16": s["facts"], "正确拒答 /4": s["refusals"],
          "忠实 /20": s["faithful"], "切题 /20": s["relevant"], "完整 /20": s["complete"],
          "重复评分一致 /4": s["stable"], "裁判三项全对 /4": s["controls"],
          "校准忠实 /4": s["calibration"]["faithful"],
          "校准切题 /4": s["calibration"]["relevant"],
          "校准完整 /4": s["calibration"]["complete"],
          "总 tokens": d["tokens"]}


def validate(a, b):
  for d in (a, b):
    count = 36 if any("dimension" in c for c in d["calls"]) else 31
    if d["status"] not in ("pass", "review") or len(d["calls"]) != count or any(
        c["status"] != 200 or c["finish"] != "stop" for c in d["calls"]):
      raise ValueError("运行不完整")
  def signature(d):
    return (d["model"], d["temperature"], d["versions"]["dataset"],
            [(c["role"], c["limit"], c["model"]) for c in d["calls"][:24]],
            {(c["role"], c["limit"], c["model"]) for c in d["calls"][24:]},
            [(r["id"], r["question"], r["context"], r["facts"], r["expected"],
              r.get("target"), r["answer"] if "target" in r else None) for r in d["rows"]])
  if signature(a) != signature(b):
    raise ValueError("运行参数、输入或校准样本不同")


def compare(before, after):
  a, b = [json.loads((p / "result.json").read_text(encoding="utf8")) for p in (before, after)]
  validate(a, b)
  old, new = metrics(a), metrics(b)
  stats = summary(b["rows"])
  ok = (b["status"] == "pass" and new["第16题严格字段与引用 /2"] == 2
        and stats["controls"] == stats["stable"] == 4 and not stats["review"])
  html = """<!doctype html><meta charset=utf-8><title>Day 16 · 回归对比</title>
  <style>body{font:16px system-ui;color:#173047;margin:4%}table{width:100%;border-collapse:collapse}
  td,th{padding:10px;border:1px solid #cdd;white-space:pre-wrap;min-width:45px}
  th{background:#135457;color:white}tr:nth-child(even){background:#eef7fa}
  div{overflow:auto}td:nth-child(2),td:nth-child(3){min-width:180px}</style>
  <h1>Day 16 · 真实模型质量回归</h1>"""
  html += "<h2>" + ("回归通过" if ok else "需复核") + "</h2>"
  html += table("运行 目录 模型 状态", [(x, p.name, d["model"], d["status"])
                                     for x, p, d in [("优化前", before, a), ("优化后", after, b)]])
  html += """<p>同一检索快照、温度、题序与校准标签。问答模板和裁判方法均有变化，
  三项模型评分仅作描述。严格检查要求第 16 题仅列指定字段、值及对应文档，允许问题标题。</p>"""
  html += table("指标 优化前 优化后 差值", [[k, old[k], new[k], new[k]-old[k]] for k in old])
  html += """<p>新裁判将证据核对、主题匹配和完整性分开请求。总 tokens 按每套方案的
  回答与评审合计，复用的回答仅计入方案成本。校准样本已用于调试，不能代表未知样本表现。</p>"""
  html += "<h2>裁判校准 · 依次为忠实、切题、完整</h2>"
  html += table("题号 回答 预设 优化前 优化后 新裁判理由", [
    [x["id"], x["answer"], x["target"], scores(x), scores(y), y["judge"]["reason"]]
    for x, y in zip(a["rows"][24:], b["rows"][24:])])
  html += "<h2>逐题原文与评分</h2>" + table("编号 旧回答 新回答 旧评分 新评分", [
    [x["id"], x["answer"], y["answer"], scores(x), scores(y)]
    for x, y in zip(a["rows"][:24], b["rows"][:24])])
  (after / "comparison.html").write_text(html, encoding="utf8")
  print(old, new)
  if not ok:
    raise SystemExit(1)


if __name__ == "__main__":
  compare(Path(sys.argv[1]), Path(sys.argv[2]))
