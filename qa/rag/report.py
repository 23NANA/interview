from ..evaluation.report import table


def render(folder, data):
  html = """<!doctype html><meta charset=utf-8><title>Day 15 · RAG</title>
  <style>body{font:15px system-ui;margin:4%;color:#19304a}div{overflow:auto}
  table{border-collapse:collapse;width:100%}td,th{padding:9px;border:1px solid #ccd}
  th{background:#164858;color:white}tr:nth-child(even){background:#eef7fa}</style>
  <h1>Day 15 · 知识库检索与回答</h1>
  <p>真实后端及 pgvector，合成语料，词哈希向量和规则回答替身。排名按模型上下文顺序。</p>
  <a href="result.json">下载逐题证据</a>"""
  html += "<h2>" + ("门禁通过" if data["passed"] else "未通过或运行中断") + "</h2>"
  html += table("专项检查 结果", data.get("checks", {}).items())
  html += table("文档 列表分块数 pgvector实际行数", [
    [tag, data["api_chunks"][tag], count] for tag, count in data.get("chunks", {}).items()])
  for k in ["1", "3"]:
    if k not in data:
      continue
    group = data[k]
    html += f"<h2>Top-{k}</h2>"
    html += table("分组 Recall Precision MRR 答对 拒答 无依据题数 平均毫秒", [
      [name, s["recall"], s["precision"], s["rr"], f'{s["correct"]}/{s["answerable"]}',
       f'{s["refusals"]}/{s["unknown"]}', s["unsupported"], s["mean_ms"]]
      for name, s in [("全部", group["stats"]), ("留出", group["holdout"])]])
    html += table("题号 问题 标注 实际顺序 事实或缺口 回答 正确 金标重放", [
      [str(r["n"]) + ("*" if r["holdout"] else ""), r["question"], r["expected"],
       r["docs"], r["facts"], r["answer"], r["correct"], r.get("replay", "")]
      for r in group["rows"]])
  (folder / "index.html").write_text(html, encoding="utf8")
