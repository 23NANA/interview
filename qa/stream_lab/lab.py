"""Day 14. All lifecycle operations target a fresh, randomly named Compose project."""
import json
import os
import secrets
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

from ..verify_docker import GROUP, STREAM, login

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:21481"


def wait(fn, limit=35, interval=.25):
  end = time.monotonic() + limit
  while time.monotonic() < end:
    value = fn()
    if value:
      return value
    time.sleep(interval)
  raise TimeoutError("未在观察窗口内达到预期状态")


class Lab:
  def __init__(self):
    self.project = "interview-day14-" + secrets.token_hex(5)
    self.env = dict(os.environ, POSTGRES_PASSWORD=secrets.token_hex(16),
                    APP_STORAGE_ACCESS_KEY="fixture", APP_STORAGE_SECRET_KEY=secrets.token_hex(16),
                    AI_BAILIAN_API_KEY="fixture-only", COMPOSE_DISABLE_ENV_FILE="1",
                    QA_APP_JAR="./app/build/day9/app.jar")
    self.http = httpx.Client(base_url=BASE, timeout=10, trust_env=False)
    self.owner = None

  def docker(self, *args, timeout=20):
    return subprocess.check_output(["docker", *args], cwd=ROOT, timeout=timeout,
                                   env=self.env).decode().strip()

  def compose(self, *args):
    files = [v for s in ("qa", "day8", "day9", "day14") for v in ("-f", f"compose.{s}.yml")]
    self.docker("compose", "-p", self.project, *files, *args, timeout=250)

  def container(self, name):
    return f"{self.project}-{name}-1"

  def control(self, action, name):
    self.docker(action, self.container(name))

  @contextmanager
  def paused(self, name):
    self.control("pause", name)
    try:
      yield
    finally:
      self.control("unpause", name)

  def start(self, tmp):
    if not (ROOT / "app/build/day9/app.jar").is_file():
      raise FileNotFoundError("请先构建 Day 9 JAR")
    self.compose("up", "-d", "--wait", "--wait-timeout", "170")
    self.ready()
    self.owner = login(self.http, tmp / "account.json")
    assert type(self.owner) is int
    self.idle()

  def ready(self):
    def check():
      try:
        r = self.http.get("/api/resumes/health", timeout=3)
        return r.status_code == 200 and r.json()["data"]["status"] == "UP"
      except httpx.HTTPError:
        return False
    wait(check, 180)

  def redis(self, *args):
    return json.loads(self.docker("exec", self.container("redis"), "redis-cli", "--json", *args))

  def group(self):
    g = next(r for r in self.redis("XINFO", "GROUPS", STREAM) if r["name"] == GROUP)
    return [g["lag"], g["pending"]]

  def idle(self):
    wait(lambda: self.group() == [0, 0], 25)

  def sql(self, query):
    return self.docker("exec", self.container("postgres"), "psql", "-U", "postgres",
                       "-d", "interview_guide", "-XqAt", "-v", "ON_ERROR_STOP=1", "-c", query)

  def seed(self, mode="normal"):
    token = secrets.token_hex(8)
    text = f"day9-{mode}-{token} Python SQL automated testing"
    key = int(self.sql(f"""INSERT INTO resumes(owner_id,file_hash,original_filename,
      resume_text,uploaded_at,analyze_status,access_count)
      VALUES({self.owner},'{secrets.token_hex(32)}','day14-{token}.pdf',
      '{text}',now(),'PENDING',0) RETURNING id"""))
    return key, token, text

  def send(self, job):
    return self.redis("XADD", STREAM, "*", "resumeId", str(job[0]), "content", job[2],
                      "retryCount", "0")

  def events(self, job):
    return self.http.get("http://127.0.0.1:21489/events/" + job[1]).json()["events"]

  def db(self, job):
    return json.loads(self.sql(f"""SELECT json_build_array(
      (SELECT analyze_status FROM resumes WHERE id={job[0]}),
      count(*), max(overall_score)) FROM resume_analyses WHERE resume_id={job[0]}"""))

  def snapshot(self, job):
    messages = self.redis("XRANGE", STREAM, "-", "+")
    ids, retries = [], []
    for mid, fields in messages:
      row = dict(zip(fields[::2], fields[1::2]))
      if row.get("resumeId") == str(job[0]):
        ids.append(mid)
        retries.append(int(row["retryCount"]))
    return dict(id=job[0], db=self.db(job), events=self.events(job), ids=ids, retries=retries)

  def pending(self):
    return [r[:2] for r in self.redis("XPENDING", STREAM, GROUP, "-", "+", "100")]
