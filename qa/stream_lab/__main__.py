import json
import tempfile
import time
from datetime import datetime
from html import escape
from pathlib import Path

from .lab import Lab, ROOT, wait
from ..api.auth_api import AuthApi
from ..core.assertions import result

NAMES = ["重复投递", "处理中退出", "落库后未确认", "删除后迟到", "持续超时",
         "消费积压恢复", "双消费者", "数据库短暂停止响应", "Redis 短暂停止响应", "重试耗尽"]
OK = ["COMPLETED", 1, 80]
FAIL = ["FAILED", 0, None]


def main():
  lab = Lab()
  dest = ROOT / "qa/reports" / datetime.now().strftime("day14-%Y%m%d-%H%M%S-%f")
  dest.mkdir()
  print(dest, lab.project, flush=True)
  rows = {}

  def save(n, passed, **proof):
    rows[f"MQ-{n:02}"] = dict(title=NAMES[n-1], passed=passed, **proof)
    print(n, passed, proof, flush=True)
    write(dest, rows)

  try:
    with tempfile.TemporaryDirectory() as tmp:
      lab.start(Path(tmp))
      run(lab, save)
  finally:
    lab.http.close()
    lab.compose("down", "--volumes", "--timeout", "10")
  return len(rows) == 10 and all(r["passed"] for r in rows.values())


def write(dest, rows):
  data = json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True)
  (dest / "evidence.json").write_text(data, encoding="utf8")
  html = """<!doctype html><meta charset=utf-8><title>Day 14 · Redis Stream</title>
  <style>body{margin:4% auto;max-width:960px;background:#f4f7fa;color:#193455;
  font:16px/1.7 system-ui}details{padding:16px;background:white;margin:8px}
  summary{cursor:pointer}b{float:right}pre{overflow:auto}</style>
  <h1>Day 14 · Redis Stream 可靠性</h1>
  <p>隔离 Docker · 合成消息 · 模型替身。点击查看证据。db 依次为状态、分析数、最高分。
  queue 为未投递数与待确认数。</p>"""
  html += f"<h2>通过 {sum(v['passed'] for v in rows.values())} / 10</h2>"
  for key, r in sorted(rows.items()):
    color, label = ("#087963", "通过") if r["passed"] else ("#bd3722", "未通过")
    proof = escape(json.dumps(r, ensure_ascii=False, indent=2))
    html += (f'<details><summary><b style="color:{color}">{label}</b>'
             f'{key}　{r["title"]}</summary><pre>{proof}</pre></details>')
  (dest / "index.html").write_text(html, encoding="utf8")


def run(lab, save):
  def finish(job):
    lab.idle()
    return lab.snapshot(job)

  job = lab.seed()
  lab.send(job)
  before = finish(job)
  lab.send(job)
  after = finish(job)
  result(lab.http.post(f"/api/resumes/{job[0]}/reanalyze",
                       headers=AuthApi(lab.http).csrf_headers()))
  manual = finish(job)
  lab.send(job)
  stale = finish(job)
  save(1, before["db"] == after["db"] == OK and after["events"] == ["ok"]
       and after["retries"] == [0, 0] and manual["db"] == stale["db"] == ["COMPLETED", 2, 80]
       and manual["events"] == stale["events"] == ["ok", "ok"],
       before=before, after=after, manual=manual, stale=stale)

  deleted = lab.seed()
  lab.sql(f"DELETE FROM resumes WHERE id={deleted[0]}")
  lab.send(deleted)
  r = finish(deleted)
  save(4, r["db"] == [None, 0, None] and not r["events"] and r["retries"] == [0], **r)

  # Spring AI 传输层每轮两次，结构化调用最多两轮。Stream 不再重投。
  for n, mode, events, retries in [(5, "timeout", ["delay"] * 4, [0]),
                                   (10, "unwritable", ["db-reject"] * 4, [0, 1, 2, 3])]:
    job = lab.seed(mode)
    lab.send(job)
    r = finish(job)
    save(n, r["db"] == FAIL and r["events"] == events and r["retries"] == retries, **r)

  for n, service in ((8, "postgres"), (9, "redis")):
    job = lab.seed("slow")
    lab.send(job)
    wait(lambda: lab.events(job))
    with lab.paused(service):
      time.sleep(6)
    time.sleep(2)
    try:
      lab.idle()
    except TimeoutError:
      pass
    r = lab.snapshot(job)
    queue = lab.group()
    save(n, r["db"] == OK and queue == [0, 0], queue=queue, pause_s=6, **r)

  lab.compose("up", "-d", "--no-recreate", "--scale", "app=2", "app")
  wait(lambda: "Started App " in lab.docker("logs", f"{lab.project}-app-2"), 160, 2)
  slow = lab.seed("timeout")
  slow_id = lab.send(slow)
  wait(lambda: lab.events(slow))
  owner = dict(lab.pending()).get(slow_id)
  time.sleep(3)
  current = dict(lab.pending()).get(slow_id)
  long_run = finish(slow)
  jobs = [lab.seed("slow") for _ in range(2)]
  for job in jobs:
    lab.send(job)
    wait(lambda: lab.events(job), 150)
  owners = lab.pending()
  lab.idle()
  saved = [lab.snapshot(job) for job in jobs]
  save(7, owner is not None and owner == current and long_run["events"] == ["delay"] * 4
       and long_run["retries"] == [0] and len({x[1] for x in owners}) == 2 and
       all(r["db"] == OK and r["ids"][0] in dict(owners) for r in saved),
       consumers=owners, tasks=saved, slow=long_run, slow_owners=[owner, current])

  lab.compose("up", "-d", "--no-recreate", "--scale", "app=1", "app")
  lab.ready()
  committed = lab.seed()
  interrupted = lab.seed("slow")
  try:
    lab.redis("ACL", "SETUSER", "default", "-xack")
    first = lab.send(committed)
    wait(lambda: lab.db(committed) == OK)
    second = lab.send(interrupted)
    wait(lambda: lab.events(interrupted))
    lab.control("kill", "app")
    old = lab.pending()
    frozen = {job[0]: lab.db(job) for job in (committed, interrupted)}
  finally:
    lab.redis("ACL", "SETUSER", "default", "+xack")
  # 进程已退出，没有阻塞读。单独核对新增积压与原有 PEL，避免混淆两类消息。
  backlog = [lab.seed("load") for _ in range(4)]
  for job in backlog:
    lab.send(job)
  time.sleep(4)
  queued = lab.group()
  lab.control("start", "app")
  lab.ready()
  probe = lab.seed()
  lab.send(probe)
  wait(lambda: lab.db(probe) == OK)
  time.sleep(15)
  left = lab.pending()
  saved = [lab.snapshot(job) for job in backlog]
  queue = lab.group()
  save(6, queued[0] == 4 and queue[0] == 0 and
       all(r["db"] == OK and r["events"] == ["wait"] and
           not set(r["ids"]).intersection(dict(left)) for r in saved),
       stopped=queued, queue=queue, tasks=saved)
  for n, job, mid in [(2, interrupted, second), (3, committed, first)]:
    r = lab.snapshot(job)
    at_exit = frozen[job[0]]
    valid = at_exit == (OK if n == 3 else ["PROCESSING", 0, None])
    save(n, valid and r["db"] == OK and mid in dict(old) and mid not in dict(left)
         and (n != 3 or r["events"] == ["ok"]),
         message=mid, before=old, pending=left, observation_s=15, at_exit=at_exit,
         probe=lab.db(probe), **r)


if __name__ == "__main__":
  raise SystemExit(0 if main() else 1)
