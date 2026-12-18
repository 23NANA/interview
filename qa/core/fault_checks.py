"""Day 9 仅查询隔离项目的容器，不打印任务正文。"""
import json
import subprocess
import time

from .assertions import result


def read(service, *args):
  raw = subprocess.check_output(["docker", "exec", f"interview-day9-{service}-1", *args],
                                timeout=12)
  return json.loads(raw)


def database(key):
  assert type(key) is int and key > 0
  return read("postgres", "psql", "-U", "postgres", "-d", "interview_guide", "-Atc",
              f"""SELECT json_build_object('status',r.analyze_status,'rows',count(a.id),
                    'score',max(a.overall_score)) FROM resumes r
                  LEFT JOIN resume_analyses a ON a.resume_id=r.id
                  WHERE r.id={key} GROUP BY r.analyze_status""")


def stream(key):
  def redis(*args):
    return read("redis", "redis-cli", "--json", *args)

  name = "resume:analyze:stream"
  entries = redis("XREVRANGE", name, "+", "-", "COUNT", "200")
  messages = []
  for mid, fields in reversed(entries):
    values = dict(zip(fields[::2], fields[1::2]))
    if values.get("resumeId") == str(key):
      messages.append((mid, int(values["retryCount"])))
  assert messages, "未找到本轮 Stream 消息"
  groups = redis("XINFO", "GROUPS", name)
  group = next(g for g in groups if g["name"] == "analyze-group")
  return dict(retries=[x[1] for x in messages], ids=[x[0] for x in messages],
              pending=group["pending"], lag=group["lag"])


def await_terminal(api, key, timeout=45):
  deadline = time.monotonic() + timeout
  states = []
  while True:
    detail = result(api.get_resume_detail(key))
    status = detail["analyzeStatus"]
    if not states or states[-1] != status:
      states.append(status)
    if status in ("COMPLETED", "FAILED"):
      return detail, states
    if time.monotonic() >= deadline:
      raise TimeoutError(f"未到达终态 {states}")
    time.sleep(0.4)


def check_outcome(case, evidence):
  queue = evidence["stream"]
  assert queue["pending"] == queue["lag"] == 0
  db = evidence["db"]
  assert db["status"] == evidence["states"][-1]
  assert db["rows"] == evidence["rows"]
  assert db["score"] == evidence["score"]
  errors = []
  if evidence["events"] != case["events"]:
    errors.append(f"模型调用序列预期 {case['events']}，实际 {evidence['events']}")
  if queue["retries"] != case["retries"]:
    errors.append(f"Redis 重试序列预期 {case['retries']}，实际 {queue['retries']}")
  if case["state"] == "FAILED":
    if db["status"] != "FAILED":
      errors.append("持续失败的任务不应标记为成功")
    if db["rows"] or not evidence.get("error"):
      errors.append(f"应有失败原因且无评分，实际落库 {db['rows']} 条，分数 {db['score']}")
  else:
    assert db["status"] == "COMPLETED"
    assert db["rows"] == 1 and db["score"] == 80
    assert evidence["valid_summary"] and not evidence["error"]
  if errors:
    raise AssertionError("；".join(errors))
