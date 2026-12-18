import json
import re
from html import escape

from ..evaluation.report import table

KEYS = ("faithful", "relevant", "complete")
ALIASES = {"three": ("3份", "3个", "三份"), "two": ("2份", "2个", "两份"),
           "four": ("4份", "4个", "四份"), "east": ("东部",), "west": ("西部",),
           "north": ("北部",)}


def match(fact, answer):
  variants = [fact.lower(), fact.lower().replace("days", "天"), *ALIASES.get(fact, ())]
  text = re.sub(r"[\s*]", "", answer.lower())
  return any(re.search(r"(?<![a-z0-9])" + re.escape(v) + r"(?![a-z0-9])", text)
             for v in variants)


def rule(r):
  if r["expected"]:
    return all(match(f, r["answer"]) for f in r["facts"])
  return bool(re.search("未提供|未提|未包含|未说明|未找到|没有|不足|无法|缺少|缺乏|不包含|无相关|不清楚",
                        r["answer"]))


def scores(r):
  return [r["judge"][k] for k in KEYS]


def summary(rows):
  if len(rows) != 28 or any("judge" not in r for r in rows):
    raise ValueError("缺少回答或裁判结果，不能计分")
  base, repeat, ctrl = rows[:20], rows[20:24], rows[24:]
  stats = {k: sum(r["judge"][k] for r in base) for k in KEYS}
  def passed(r):
    return rule(r) and all(scores(r))
  calibration = {key: sum(r["judge"][key] == r["target"][i] for r in ctrl)
                 for i, key in enumerate(KEYS)}
  return dict(stats, calibration=calibration, facts=sum(rule(r) for r in base if r["expected"]),
              refusals=sum(passed(r) for r in base if not r["expected"]),
              controls=sum(scores(r) == list(r["target"]) for r in ctrl),
              stable=sum((scores(r), rule(r)) == (scores(base[r["n"]-1]), rule(base[r["n"]-1]))
                         for r in repeat),
              review=[r["id"] for r in base + repeat if not passed(r)])


def finish(folder, run):
  stats = run["stats"] = summary(run["rows"])
  ok = stats["controls"] == stats["stable"] == 4 and not stats["review"]
  run["status"] = "pass" if ok else "review"
  tokens = sum(c["usage"]["total_tokens"] for c in run["calls"])
  run["tokens"] = tokens
  (folder / "result.json").write_text(json.dumps(run, indent=2, ensure_ascii=False),
                                      encoding="utf8")
  html = """<!doctype html><meta charset=utf-8><title>Day 16 · 真实模型评测</title>
  <style>body{font:15px system-ui;color:#173047;margin:4%}div{overflow:auto}
  h1,h2{color:#135457}table{width:100%;border-collapse:collapse}
  td,th{padding:10px;border:1px solid #cdd;white-space:pre-wrap;min-width:48px}
  th{background:#135457;color:white}tr:nth-child(even){background:#eef7fa}
  td:nth-child(3){min-width:260px}</style><h1>Day 16 · 真实模型回答质量</h1>"""
  html += f'<h2>{escape(run["model"])} · {run["status"]} · {tokens} tokens</h2>'
  reused = sum(bool(c.get("reused")) for c in run["calls"])
  if reused:
    html += f"<p>以上包含复用的 {reused} 条调用记录，本轮新增 {len(run['calls'])-reused} 次请求。</p>"
  html += """<p>Day 15 固定检索快照，真实生成与同模型裁判。规则只检查事实出现或拒答信号。
  20 道主样本独立统计，重复题比较评分一致性，对照题要求三项全对。</p>
  <a href="result.json">查看上下文、调用与原始评分</a>"""
  if stats["controls"] < 4:
    html += "<h3>裁判未通过校准。下表为模型判断，需人工复核，不能作为真实准确率。</h3>"
  html += table("校准维度 与预设标签一致/4", stats["calibration"].items())
  html += table("事实覆盖/16 正确拒答/4 忠实/20 相关/20 完整/20 重复一致/4 校准/4",
                [[stats[k] for k in ("facts", "refusals", *KEYS, "stable", "controls")]])
  for title, group in [("主样本", run["rows"][:20]), ("重复采样", run["rows"][20:24]),
                       ("裁判校准", run["rows"][24:])]:
    html += f"<h2>{title}</h2>" + table("编号 问题 回答 金标 规则 忠实 相关 完整 裁判理由",
      [[r["id"], r["question"], r["answer"], r.get("target", r["facts"]), rule(r),
        *scores(r), r["judge"]["reason"]] for r in group])
  (folder / "index.html").write_text(html, encoding="utf8")
  print(stats, tokens, folder)
  if not ok:
    raise SystemExit(1)


if __name__ == "__main__":
  import sys
  from pathlib import Path
  folder = Path(sys.argv[1])
  finish(folder, json.loads((folder / "result.json").read_text(encoding="utf8")))
