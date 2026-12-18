from html import escape
from datetime import datetime, timezone

from ..evaluation.report import table


def timeline(series):
  if not series:
    return ""
  end = max(t for s in series for t, _ in s["values"])
  start = end - 60
  lanes = []
  for s in series:
    m = s["metric"]
    if m.get("alertstate", "firing") != "firing":
      continue
    title = m.get("alertname") or m["__name__"]
    if title not in ("rag_stream_pending", "rag_stream_lag", "VectorBacklog", "ModelFailure"):
      continue
    lanes.append((title, s["values"]))
  svg = [f'<svg viewBox="0 0 960 {60+len(lanes)*36}" style="width:100%;min-width:680px">']
  for i in range(0, 61, 10):
    tick = datetime.fromtimestamp(start+i, timezone.utc).strftime("%H:%M:%S")
    x = 186 + i*12
    svg.append(f'<text x="{x}" y="20" text-anchor="middle" fill="#64748b">{tick}</text>')
  for i, (name, values) in enumerate(sorted(lanes)):
    y = 40 + i*36
    color = "#c15228" if not name.startswith("rag_") else "#16776e"
    svg.append(f'<text x="0" y="{y+16}">{escape(name)}</text>')
    for t, v in values:
      if t >= start:
        shade = color if float(v) > 0 else "#e2e8f0"
        svg.append(f'<rect x="{186+(t-start)*12}" y="{y}" width="11" height="20" '
                   f'fill="{shade}"><title>{escape(str(v))}</title></rect>')
  return ("<h2>最近 60 秒 · UTC</h2><p>绿色为积压，橙色为告警触发，灰色为零，"
          "空白表示无样本。悬停查看数值。</p><div>" + "".join(svg) + "</svg></div>")


def render(folder, data):
  html = """<!doctype html><meta charset=utf-8><title>Day 19 · RAG 可观测性</title>
  <style>body{margin:4%;font:16px system-ui;color:#183748}table{width:100%;border-collapse:collapse}
  td,th{padding:9px;border:1px solid #cdd}th{background:#145467;color:white}
  tr:nth-child(even){background:#eff7fa}div{overflow:auto}</style>
  <h1>Day 19 · RAG 可观测性</h1><a href="result.json">事件和指标快照</a>
  <p>真实后端与 Redis 消费组，模拟模型。每百万输入、输出 token 分别按 2 元、8 元演算，不产生模型费用。
  HTTP 阶段记录传输状态，业务失败单独查看 model 阶段。</p>"""
  mode = "完整监控" if data["full"] else ("Prometheus" if data.get("prometheus") else "核心采集")
  html += "<h2>" + mode + (
    " · 通过" if data["passed"] else " · 未通过或中断") + "</h2>"
  checks = data["checks"]
  html += f"<p>通过 {sum(checks.values())} / {len(checks)} 项</p>"
  models = [e for e in data.get("events", []) if e["stage"] == "model"]
  if models:
    cost = next((line.split()[1] for line in data["metrics"].splitlines()
                 if line.startswith("rag_estimated_cny_total ")), "—")
    html += table("模型调用 成功 失败 平均毫秒 输入token 输出token 模拟费用（元）", [[
      len(models), sum(e["status"] == "ok" for e in models),
      sum(e["status"] == "error" for e in models),
      round(sum(e["ns"] for e in models)/len(models)/1e6, 2),
      sum(e["prompt"] for e in models), sum(e["completion"] for e in models), cost]])
  html += timeline(data.get("series"))
  if data.get("alerts"):
    html += "<h2>告警取证 · UTC</h2>" + table("告警 观察到触发 恢复检查", [
      [name, datetime.fromtimestamp(samples[0]["value"][0], timezone.utc).strftime("%H:%M:%S"),
       "通过" if checks.get(key) else "未确认"]
      for name, key in [("VectorBacklog", "积压告警恢复"), ("ModelFailure", "模型错误告警恢复"),
                        ("MonitorUnavailable", "采集器恢复且历史计数保留")]
      if (samples := data["alerts"].get(name))])
  html += table("检查 结果", [[k, "通过" if v else "失败"] for k, v in checks.items()])
  html += "<h2>Redis 消费组</h2>" + table("采样 未投递 待确认", [
    [label, data[key]["lag"], data[key]["pending"]]
    for key, label in [("peak", "积压"), ("drained", "恢复")] if key in data])
  html += "<h2>请求与异步阶段</h2>" + table("请求 TraceID 阶段 状态 毫秒 输入token 输出token", [
    [name, t, e["stage"], e["status"], round(e["ns"]/1e6, 3), e["prompt"], e["completion"]]
    for name, t in data["traces"].items() for e in data.get("events", []) if e["trace"] == t])
  if data.get("panels"):
    html += "<h2>Grafana 数据源快照</h2>" + table("面板 序列 值", [
      [title, " · ".join(str(v) for k, v in sample["metric"].items()
                         if k not in ("job", "instance", "alertstate")) or "汇总",
       sample["value"][1]]
      for title, samples in data["panels"].items() for sample in samples])
  (folder / "index.html").write_text(html, encoding="utf8")
