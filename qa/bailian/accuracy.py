"""离线复算 LLM-04。每次都校验原始实验参数及样本。"""
import argparse
import json
from pathlib import Path
from html import escape

from ..evaluation.report import table, ratio
from ..evaluation.runner import dataset, fingerprint
from ..evaluation.scoring import evaluate, invalid, average, LIMITS


def batch(folder, data, calculate=False):
  rows = [json.loads(line) for line in (folder / "outputs.jsonl").read_text(
      encoding="utf8").splitlines()]
  digest = fingerprint()
  params = dict(model="qwen-plus", temperature=0.2, enable_thinking=False,
                response_format={"type": "json_object"}, max_tokens=2600)
  if len(rows) != 30 or len({r["prompt_sha256"] for r in rows}) != 1:
    raise ValueError("需要同一模板的完整 30 条记录")
  for r in rows:
    if (r["dataset_sha256"] != digest or r["parameters"] != params or
        (r.get("status") == 200 and r.get("served_model") != params["model"])):
      raise ValueError("数据、模型或采样参数不一致")
  if calculate:
    for row in rows:
      output = row.get("output")
      if not row.get("error") and not invalid(output):
        output["overallScore"] = sum(output["scoreDetail"][k] for k in LIMITS)
  (version, stats), = evaluate(data, rows, 3).items()
  valid = {(r["id"], r["repeat"]): r["output"] for r in rows
           if not r.get("error") and not invalid(r["output"])}
  stats.update(version=version, prompt=rows[0]["prompt_sha256"],
               tokens=sum(r.get("usage", {}).get("total_tokens", 0) for r in rows),
               inconsistent=sum(o["overallScore"] != sum(o["scoreDetail"][k] for k in LIMITS)
                                for o in valid.values()))
  return stats, valid


def checks(m):
  return {"区间命中 ≥ 24/30": m["hits"] >= 24, "契约有效 ≥ 27/30": m["valid"] >= 27,
          "有效评分 MAE ≤ 8": m["mae"] is not None and m["mae"] <= 8,
          "五组配对全部通过": len(m["pairs"]) == 5 and all(p["passed"] for p in m["pairs"])}


def compare(before, trial, interim, after):
  data = dataset()
  a, x = batch(before, data)
  t, _ = batch(trial, data)
  u, _ = batch(interim, data)
  raw, z = batch(after, data)
  b, y = batch(after, data, calculate=True)
  if len({a["prompt"],t["prompt"],u["prompt"],b["prompt"]}) != 4:
    raise ValueError("模板版本相同")
  common = x.keys() & y.keys()
  target = {s["id"]: s["target"] for s in data["samples"]}
  for m, outputs in [(a, x), (raw,z), (b, y)]:
    m["paired_mae"] = average([abs(outputs[k]["overallScore"]-target[k[0]]) for k in common])
  passed = all(checks(b).values())
  report = dict(before=a, trial=t, interim=u, raw=raw, after=b, common=len(common), gates=checks(b),
                raw_gates=checks(raw), passed=passed,
                dataset_sha256=fingerprint())
  html = """<!doctype html><html lang="zh-CN"><meta charset=utf-8>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LLM-04 · 百炼简历评分回归</title><style>
body{max-width:1120px;margin:4% auto;padding:0 18px;background:#f3f7fa;color:#153450;
font:16px/1.65 system-ui;font-variant-numeric:tabular-nums}
div{overflow:auto}table{width:100%;background:white;border-collapse:collapse}
td,th{padding:10px;border-bottom:1px solid #dae4eb;text-align:left;white-space:nowrap}
th{background:#123855;color:white}a,b{color:#006e68}h2{margin-top:36px}
</style><b>LLM-04　/　百炼 qwen-plus　/　真实调用</b><h1>简历评分回归 · """
  html += ("通过" if passed else "未通过") + "</h1>"
  html += """<p>10 份合成简历，每份 3 次。温度 0.2，关闭思考，最多输出 2600 Token。
  每批直连百炼，未经过 Java 重试。新版按岗位、贡献和验证证据分档。首轮仍有加法错误，第二轮先生成分项但有数组格式异常，终版增加具名 JSON 示例。
  验收与下方逐例表对比原版和终版业务分。业务分按后端规则从同一批终版响应重算，没有额外请求。</p>"""
  html += table("阶段 区间命中/计划 有效/计划 MAE 配对MAE 波动 问题召回 分项和异常 Token",
      [[name, ratio(m["hits"],30), ratio(m["valid"],30), m["mae"], m.get("paired_mae"),
        m["std"],ratio(m["issues_found"],m["issues_total"]),m["inconsistent"],m["tokens"] if m is not b else "复用"]
       for name,m in [("基线原始",a),("首轮原始",t),("第二轮原始",u),("终版原始",raw),("终版业务分",b)]])
  html += f"""<p>命中率以全部计划为分母，含区间端点。MAE 仅统计有效输出，配对 MAE 只取两轮均有效的
  {len(common)} 个样本与轮次组合。波动为完整三次样本的平均总体标准差。问题召回依据建议中的关键词。
  分项和异常单列。标签未经人工终审，调优使用了本集，结论仅适用于回归集。</p>"""
  html += table("预先约定的工程标准 终版原始 终版业务分",
                [(k,"通过" if checks(raw)[k] else "未通过","通过" if v else "未通过") for k,v in checks(b).items()])
  if a["issues_total"] and b["issues_total"] and (
      b["issues_found"]/b["issues_total"] < a["issues_found"]/a["issues_total"]):
    html += """<p><strong>回退提醒</strong> 建议中的预设问题关键词召回下降。终版限制为两条建议。
    关键词规则可能漏掉同义表达，需人工复核。评分通过只覆盖 LLM-04。</p>"""
  html += "<h2>终版偏差明细</h2>" + table("样本 轮次 区间 原始总分 分项合计 业务分命中", [
      [k,i,b["samples"][k]["band"],z[k,i]["overallScore"],o["overallScore"],
       "是" if b["samples"][k]["band"][0] <= o["overallScore"] <= b["samples"][k]["band"][1] else "否"]
      for (k,i),o in sorted(y.items())
      if z[k,i]["overallScore"] != o["overallScore"] or
      not b["samples"][k]["band"][0] <= o["overallScore"] <= b["samples"][k]["band"][1]])
  html += "<h2>逐份简历</h2>" + table("样本 参考分 区间 原有效评分 新有效评分 原偏差 新偏差",
      [[s["title"], s["target"], s["band"], a["samples"][k]["scores"], s["scores"],
        a["samples"][k]["bias"],s["bias"]] for k,s in b["samples"].items()])
  html += "<h2>配对变化 · 变体均分减原样本均分</h2>"
  def state(p):
    return {None:"数据不足",True:"通过",False:"未通过"}[p["passed"]]
  html += table("场景 规则 阈值 原差值 原结果 新差值 新结果",
      [[q["title"],q["rule"],q["threshold"],p["diff"],state(p),q["diff"],state(q)]
       for p,q in zip(a["pairs"],b["pairs"])])
  html += "<h2>原始记录</h2>"
  for f,m in [(before,a),(trial,t),(interim,u),(after,raw)]:
    html += f'<p><a href="../{escape(f.name)}/index.html">{escape(f.name)}</a> · 无效 {len(m["failures"])} 次 · 禁止短语疑点 {len(m["alerts"])} 次</p>'
  html += '<a href="accuracy.json">完整指标与模板指纹</a></html>'
  (after/"accuracy.html").write_text(html,encoding="utf8")
  (after/"accuracy.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
  return report


if __name__ == "__main__":
  parser = argparse.ArgumentParser()
  parser.add_argument("before", type=Path)
  parser.add_argument("trial", type=Path)
  parser.add_argument("interim", type=Path)
  parser.add_argument("after", type=Path)
  args = parser.parse_args()
  result = compare(args.before, args.trial, args.interim, args.after)
  print(result["gates"])
  raise SystemExit(0 if result["passed"] else 1)
