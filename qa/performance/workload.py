"""只面向本机 Day 9 隔离容器。Locust 使用固定请求数，避免超预算。"""
from locust import HttpUser

import json
import secrets
import subprocess
from time import perf_counter

import gevent
import requests

from ..core.fault_checks import read
from ..core.resume_files import pdf
from ..verify_docker import GROUP, STREAM
from .metrics import check_batch, percentiles, summary


class User(HttpUser):
  host = "http://127.0.0.1:19081"

  def call(self, method, path, name=None, **kwargs):
    with self.client.request(method, path, name=name or path, timeout=12, catch_response=True,
                             allow_redirects=False, **kwargs) as res:
      try:
        if res.status_code != 200:
          raise ValueError(f"HTTP {res.status_code}")
        body = res.json()
        if body["code"] != 200:
          raise ValueError(f"code {body['code']}")
        return body["data"]
      except (ValueError, KeyError, TypeError) as exc:
        res.failure(str(exc))
        raise

  def prepare(self, account):
    self.client.trust_env = False
    data = self.call("POST", "/api/auth/login", json=dict(account=account["username"],
                                                         password=account["password"]))
    self.owner = data["id"]
    token = self.call("GET", "/api/auth/csrf")
    self.headers = {token["headerName"]: token["token"]}

  def upload(self, file):
    start = perf_counter()
    try:
      data = self.call("POST", "/api/resumes/upload", headers=self.headers, files={"file": file})
      key = data["resume"]["id"] if "resume" in data else data["storage"]["resumeId"]
      if type(key) is not int or type(data["duplicate"]) is not bool:
        raise ValueError("invalid upload")
      row = dict(id=key, duplicate=data["duplicate"])
    except (ValueError, TypeError, KeyError) as exc:
      row = dict(error=str(exc)[:60])
    return dict(row, ms=round((perf_counter() - start) * 1000, 2))

  def query_list(self, count):
    rows = []
    for i in range(count):
      start = perf_counter()
      try:
        if not isinstance(self.call("GET", "/api/resumes"), list):
          raise ValueError("invalid list")
        rows.append(dict(ms=round((perf_counter() - start) * 1000, 2)))
      except (ValueError, TypeError, KeyError) as exc:
        rows.append(dict(error=str(exc)[:60]))
        break
      if i + 1 < count:
        gevent.sleep(0.1)
    return rows

  def terminal(self, key, start):
    while perf_counter() - start < 30:
      detail = self.call("GET", f"/api/resumes/{key}/detail", name="detail")
      if detail["analyzeStatus"] in ("COMPLETED", "FAILED"):
        return dict(completed=detail["analyzeStatus"] == "COMPLETED",
                    end_ms=round((perf_counter() - start) * 1000, 2))
      gevent.sleep(0.15)
    return dict(completed=False, end_ms=None)


def parallel(func, args):
  tasks = [gevent.spawn(func, *arg) for arg in args]
  gevent.joinall(tasks, raise_error=True)
  return tasks


def group(data):
  row = next(g for g in data if g["name"] == GROUP)
  return [row["lag"], row["pending"]]


def redis(*args):
  return read("redis", "redis-cli", "--json", *args)


def fixture():
  subprocess.run(["docker", "exec", "interview-day9-app-1", "sh", "-c",
                  'test "$APP_AI_PROVIDERS_DASHSCOPE_BASEURL" = http://model:8080 && '
                  'test "$SPRING_AI_OPENAI_BASE_URL" = http://model:8080 && '
                  'test "$AI_BAILIAN_API_KEY" = fixture-only'], check=True, timeout=10)
  monitor = requests.Session()
  monitor.trust_env = False
  for _ in range(45):
    try:
      health = monitor.get(User.host + "/api/resumes/health", timeout=3)
      if health.status_code == 200 and health.json().get("code") == 200:
        break
    except (requests.RequestException, ValueError):
      pass
    gevent.sleep(2)
  else:
    raise RuntimeError("本机 Day 9 健康检查未通过")
  if observe(monitor, "timings", "0" * 16) != [] or group(redis("XINFO", "GROUPS", STREAM)) != [0, 0]:
    raise RuntimeError("计时接口未就绪或消费组存在积压")
  return monitor


def observe(monitor, kind, token):
  res = monitor.get(f"http://127.0.0.1:19089/{kind}/{token}", timeout=5)
  res.raise_for_status()
  return res.json()


def database(owner, prefix):
  # owner 为整数，prefix 仅由本地随机十六进制串生成。
  if type(owner) is not int or len(prefix) != 16 or not prefix.isalnum():
    raise ValueError("invalid scope")
  return read("postgres", "psql", "-U", "postgres", "-d", "interview_guide", "-Atc",
              f"""SELECT coalesce(json_agg(t),'[]') FROM (
                SELECT r.id, r.original_filename AS filename, r.analyze_status AS status,
                  count(a.id) AS analyses, max(a.overall_score) AS score
                FROM resumes r LEFT JOIN resume_analyses a ON a.resume_id=r.id
                WHERE owner_id={owner} AND r.original_filename LIKE 'day11-{prefix}-%'
                GROUP BY r.id) t""")


def objects(prefix):
  paths = subprocess.check_output(
    ["docker", "exec", "interview-day9-storage-1", "mc", "find",
     "qa/interview-guide", "--name", f"*day11-{prefix}-*.pdf"], timeout=15)
  return paths.decode().splitlines()


def run_batch(users, monitor, scenario, batch):
  prefix = secrets.token_hex(8)
  batch.update(scenario=scenario, concurrency=len(users), prefix=prefix, cleaned=[])
  mode = "slow" if scenario == "slow" else "load"
  tokens = [secrets.token_hex(8) for _ in range(1 if scenario == "duplicate" else len(users))]
  files = [(f"day11-{prefix}-{t}.pdf", pdf(f"day9-{mode}-{t}"), "application/pdf")
           for t in tokens]
  user = users[0]
  names = {f[0] for f in files}
  samples = ["docker", "exec", "interview-day9-redis-1", "redis-cli", "--json",
             "-r", "32", "-i", "0.1", "XINFO", "GROUPS", STREAM]
  try:
    with subprocess.Popen(samples, stdout=subprocess.PIPE) as sampler:
      initial = group(json.loads(sampler.stdout.readline()))
      start = perf_counter()
      attempts = parallel(User.upload, [(u, files[i % len(files)]) for i, u in enumerate(users)])
      rows = batch["uploads"] = [task.value for task in attempts]
      for i, row in enumerate(rows):
        row["token"] = tokens[i % len(tokens)]
      batch["http"] = summary(rows, perf_counter() - start)
      keys = sorted({row["id"] for row in rows if "id" in row})
      polls = parallel(User.terminal, [(users[i], k, start) for i, k in enumerate(keys)])
      terminal = dict(zip(keys, [task.value for task in polls]))
      end = perf_counter()
      samples = [initial] + [group(json.loads(line)) for line in sampler.stdout]
      if sampler.wait() or len(samples) != 32:
        raise RuntimeError("Redis 采样失败")
    if mode == "slow":
      gevent.sleep(max(0, start + 5.6 - perf_counter()))
    batch["queue"] = samples + [group(redis("XINFO", "GROUPS", STREAM))]
    batch["events"] = {t: observe(monitor, "events", t)["events"] for t in tokens}
    batch["timings"] = {t: observe(monitor, "timings", t) for t in tokens}
    messages = redis("XREVRANGE", STREAM, "+", "-", "COUNT", "200")
    jobs = batch["jobs"] = database(user.owner, prefix)
    batch["objects"] = objects(prefix)
    for job in jobs:
      job.update(terminal.get(job["id"], dict(completed=False, end_ms=None)))
      entries = [(mid, dict(zip(fields[::2], fields[1::2]))) for mid, fields in messages]
      matches = [(mid, row) for mid, row in reversed(entries)
                 if row.get("resumeId") == str(job["id"])]
      job["retries"] = [int(r["retryCount"]) for _, r in matches]
      token = job["filename"][-20:-4]
      times = batch["timings"][token]
      if matches and times and len(times) == len(batch["events"][token]):
        job["to_model_ms"] = min(t["start_ms"] for t in times) - int(matches[0][0].split("-")[0])
    done = [j["end_ms"] for j in jobs if j["completed"]]
    batch.update(completed=len(done), expected=5 if scenario == "limit" else len(tokens),
                 end=percentiles(done), duration_s=round(end - start, 4),
                 jobs_s=round(len(done) / (end - start), 2))
    batch["faults"] = check_batch(batch)
  finally:
    for job in database(user.owner, prefix):
      if job["filename"] in names and job["status"] in ("FAILED", "COMPLETED"):
        user.call("DELETE", f'/api/resumes/{job["id"]}', name="cleanup", headers=user.headers)
        batch["cleaned"].append(job["id"])
    if database(user.owner, prefix):
      batch.setdefault("faults", []).append("存在未清理记录")
    batch["remaining_objects"] = objects(prefix)
    if batch["remaining_objects"]:
      batch.setdefault("faults", []).append("对象存储存在残留")
