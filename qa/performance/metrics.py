from math import ceil


def percentiles(values):
  ordered = sorted(values)
  return {f"p{p}": round(ordered[ceil(len(values) * p / 100) - 1], 2) if ordered else None
          for p in (50, 95, 99)}


def summary(rows, seconds):
  success = [r for r in rows if not r.get("error")]
  return dict(requests=len(rows), errors=len(rows) - len(success),
              error_pct=round(100 * (1 - len(success) / len(rows)), 2) if rows else None,
              seconds=round(seconds, 4), tps=round(len(success) / seconds, 2) if seconds else None,
              **percentiles([r["ms"] for r in success]))


def check_batch(batch):
  faults = []
  rows = batch["uploads"]
  limited = batch["scenario"] == "limit"
  expected = batch["expected"]
  ids = {r["id"] for r in rows if not r.get("error")}
  if limited:
    if len(rows) != 8 or sum(r.get("error") == "code 8001" for r in rows) != 3:
      faults.append("预期 8 次首传中恰有 3 次限流")
    for r in rows:
      if r.get("error") and batch["events"][r["token"]]:
        faults.append("被限流请求触发模型")
  elif any(r.get("error") for r in rows):
    faults.append("上传失败")
  if len(ids) != expected or sum(r.get("duplicate") is False for r in rows) != expected:
    faults.append("新建数量或去重结果异常")
  jobs = batch["jobs"]
  if len(batch["objects"]) != expected:
    faults.append("对象数量异常")
  if {j["id"] for j in jobs} != ids or len(jobs) != expected:
    faults.append("数据库与响应 ID 不一致或记录数异常")
  if any(not j["completed"] or j["status"] != "COMPLETED" or j["analyses"] != 1
         or j["score"] != 80 for j in jobs):
    faults.append("异步分析结果异常")
  if any(j["retries"] != [0] for j in jobs):
    faults.append("消息数量或重试序号异常")
  if batch["queue"][-1] != [0, 0]:
    faults.append("消费组未清空")
  actions = ["delay", "ok"] if batch["scenario"] == "slow" else ["wait"]
  calls = [e for e in batch["events"].values() if e]
  if len(calls) != expected or any(e != actions for e in calls):
    faults.append("模型调用序列异常")
  if any(sorted(t["action"] for t in batch["timings"][k]) != sorted(batch["events"][k])
         for k in batch["events"]):
    faults.append("模型计时证据不足")
  return faults
