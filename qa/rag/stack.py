import json
import os
import secrets
import subprocess
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:21580"
MONITOR = "http://127.0.0.1:21589/trace"


class Stack:
  layers = ("qa", "day8", "day15")

  def __init__(self):
    self.project = "interview-day15-" + secrets.token_hex(5)
    self.env = dict(os.environ, POSTGRES_PASSWORD=secrets.token_hex(16),
                    APP_STORAGE_ACCESS_KEY="fixture", APP_STORAGE_SECRET_KEY=secrets.token_hex(16),
                    AI_BAILIAN_API_KEY="fixture-only", COMPOSE_DISABLE_ENV_FILE="1",
                    QA_APP_JAR="./app/build/day9/app.jar", QA_RAG_K="1")

  def compose(self, *args):
    files = [v for s in self.layers for v in ("-f", f"compose.{s}.yml")]
    subprocess.run(["docker", "compose", "-p", self.project, *files, *args],
                   cwd=ROOT, env=self.env, check=True, timeout=260)

  def start(self, k):
    if not (ROOT / self.env["QA_APP_JAR"]).is_file():
      raise FileNotFoundError("请先构建测试 JAR")
    self.env["QA_RAG_K"] = str(k)
    self.compose("up", "-d", "--wait", "--wait-timeout", "170", "app")
    with httpx.Client(timeout=3, trust_env=False) as client:
      for _ in range(100):
        try:
          health = client.get(BASE + "/api/resumes/health")
          if health.status_code == 200 and health.json()["data"]["status"] == "UP":
            client.get(MONITOR).raise_for_status()
            return
        except httpx.HTTPError:
          pass
        time.sleep(2)
    raise TimeoutError("Day 15 服务未就绪")

  def vectors(self):
    sql = """SELECT coalesce(json_agg(t), '[]') FROM
      (SELECT id, metadata->>'kb_id' AS kb, vector_dims(embedding) AS dim, content
      FROM vector_store ORDER BY id) t"""
    return json.loads(subprocess.check_output(
      ["docker", "exec", self.project + "-postgres-1", "psql", "-U", "postgres",
       "-d", "interview_guide", "-XqAt", "-v", "ON_ERROR_STOP=1", "-c", sql], timeout=15))

  def stop(self):
    self.compose("down", "--volumes", "--timeout", "10")
