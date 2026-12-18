from html import escape


def cell(value):
  return "—" if value is None else escape(str(value))


def table(headers, rows):
  head = "".join(f"<th>{text}</th>" for text in headers.split())
  body = "".join("<tr>" + "".join(f"<td>{cell(v)}</td>" for v in row) + "</tr>"
                 for row in rows)
  return f"<div><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def ratio(n, total):
  return f"{n}/{total} ({n/total:.1%})" if total else None


def render(metrics, label):
  parts = ["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Day 10 · 简历评分评测</title>
<style>
body{max-width:1120px;margin:4vw auto;padding:0 20px;background:#f4f7fb;
color:#142d46;font:15px/1.65 system-ui,sans-serif;font-variant-numeric:tabular-nums}
h2{margin-top:44px;border-top:2px solid #128077;padding-top:16px}
b{color:#08776d}div{overflow:auto;border-radius:10px;background:white}
table{border-collapse:collapse;width:100%;white-space:nowrap}
td,th{text-align:left;padding:10px 14px;border-bottom:1px solid #e0e8ef}
th{background:#163752;color:white}p{color:#435d74}tr:hover{background:#ecfaf6}
</style><main><b>DAY 10　/　""", cell(label), """</b><h1>简历评分评测</h1>
<p>参考分和区间待人工校准。先核对覆盖率，再比较有效输出的平均绝对误差和命中率。
波动为完整样本的平均总体标准差。疑点按响应计数，需人工核实。</p>"""]
  parts.append(table("版本 有效/计划 输出异常 区间命中 MAE 波动 完整样本 问题召回 疑点",
                     [(v, ratio(s["valid"], s["planned"]), ratio(s["malformed"], s["received"]),
                       ratio(s["hits"], s["valid"]),
                       s["mae"], s["std"], s["complete"],
                       ratio(s["issues_found"], s["issues_total"]), len(s["alerts"]))
                      for v, s in metrics.items()]))
  rules = {"increase": "≥ ", "decrease": "≤ −", "stable": "绝对值 ≤ "}
  for v, s in metrics.items():
    parts.append(f"<h2>{cell(v)}</h2>")
    rows = sorted(s["samples"].items(), key=lambda item: abs(item[1]["bias"])
                  if item[1]["bias"] is not None else -1, reverse=True)
    top = [f'{cell(k)} 均分偏差 {r["bias"]:+.2f}' for k, r in rows[:2]
           if r["bias"] is not None]
    if top:
      parts.append("<p>优先复核　" + "　·　".join(top) + "</p>")
    parts.append(table("样本 场景 参考分 区间 有效得分 均分 偏差 标准差",
                       [(k, r["title"], r["target"], r["band"], r["scores"], r["mean"],
                         r["bias"], r["deviation"]) for k, r in rows]))
    parts.append("<h3>对照实验 · 变体均分减去原始均分</h3>")
    parts.append(table("变更 原始 变体 预期 实际差值 结果", [
      (p["title"], p["base"], p["variant"], rules[p["rule"]] + str(p["threshold"]),
       p["diff"], {True: "通过", False: "未通过", None: "数据不足"}[p["passed"]])
      for p in s["pairs"]]))
    details = [(r["id"], r["repeat"], "无效或缺失", r["reason"]) for r in s["failures"]]
    details += [(r["id"], r["repeat"], "事实待核实", "、".join(r["phrases"]))
                for r in s["alerts"]]
    if details:
      parts.extend(["<h3>复核清单</h3>", table("样本 轮次 类型 原因或命中短语", details)])
  return "".join(parts) + "</main></html>"
