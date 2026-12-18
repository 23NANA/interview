from ..evaluation.report import table, cell


def render(report):
  state = "通过" if report["passed"] else "未通过或中断"
  parts = ["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Day 11 · 并发测试</title><style>
body{max-width:1150px;margin:4vw auto;padding:0 16px;color:#19334f;
background:#f2f6fa;font:15px/1.7 system-ui,sans-serif;font-variant-numeric:tabular-nums}
h2{margin-top:36px}div{overflow:auto}table{border-collapse:collapse;width:100%;
white-space:nowrap;background:white}td,th{text-align:left;padding:10px;border-bottom:1px solid #dae5ef}
th{background:#183752;color:white}b{color:#096e69}p{color:#536782}
</style><main><b>DAY 11　/　LOCUST　·　LOCAL DOCKER</b>""",
           f"<h1>并发与异步分析　·　{state}</h1>",
           "<p>同账号独立会话，合成 PDF，本地模型替身。耗时单位为毫秒。"
           "小样本高分位可能等于最大值。TPS 按成功请求数除以本阶段耗时计算。</p>"]
  batches = report["batches"]
  rows = [("列表", r["concurrency"], r) for r in report["reads"]]
  rows += [(b["scenario"], b["concurrency"], b["http"]) for b in batches if "http" in b]
  parts.append(table("场景 并发 请求数 耗时(s) 失败数 错误率(%) TPS P50 P95 P99",
                     [(name, count, *[s[k] for k in ("requests", "seconds", "errors",
                       "error_pct", "tps", "p50", "p95", "p99")]) for name, count, s in rows]))
  parts.append("<h2>异步任务与消费组</h2><p>完成耗时从整批开始至轮询观察到成功。"
               "入队至模型包含后端处理时间。Lag 和 Pending 展示采样峰值。</p>")
  rows = []
  for b in batches:
    if "end" not in b:
      continue
    times = [t["duration_ms"] for group in b["timings"].values() for t in group]
    waits = [j["to_model_ms"] for j in b["jobs"] if "to_model_ms" in j]
    rows.append((b["scenario"], b["concurrency"], f'{b["completed"]}/{b["expected"]}',
                 b["end"]["p95"], b["end"]["p99"], b["jobs_s"], max(waits, default=None),
                 max(times, default=None), *map(max, zip(*b["queue"])), len(b["cleaned"])))
    if b["faults"]:
      parts.append(f'<b>{cell(b["scenario"])}　{cell("、".join(b["faults"]))}</b>')
  parts.append(table("场景 并发 完成/预期 P95 P99 任务/s 入队至模型最大 模拟耗时最大 Lag Pending 已清理",
                     rows))
  proof = []
  for b in batches:
    if "jobs" not in b:
      continue
    results = [r.get("error") or ("复用 " if r["duplicate"] else "新建 ") + str(r["id"])
               for r in b["uploads"]]
    proof.append((b["scenario"], b["concurrency"], " · ".join(results),
                  len(b["jobs"]), len(b.get("objects", [])),
                  sum(len(j["retries"]) for j in b["jobs"]),
                  sum(j["analyses"] for j in b["jobs"]),
                  sum(len(e) for e in b["events"].values()),
                  len(b["remaining_objects"]) if "remaining_objects" in b else None))
  parts.append("<h2>上传与清理核对</h2>")
  parts.append(table("场景 并发 响应及简历ID 简历 对象 消息 分析 模型调用 残留对象", proof))
  parts.append("<p>unique 为不同文件，slow 为超时重试，duplicate 为同文件首传竞争。"
               "limit 单独验证 8 次请求中有 3 次返回 8001，错误率仍计入这 3 次拒绝。"
               "各上传阶段均为单批突发，结果不能用于估算持续容量。详见同目录 metrics.json。</p>")
  return "".join(parts) + "</main></html>"
