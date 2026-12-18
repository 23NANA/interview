"""真实 Docker 集成检查。默认保留专用账号和合成简历以便复核。"""
import argparse
import hashlib
import json
import re
import secrets
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from .api.auth_api import AuthApi
from .api.resume_api import ResumeApi
from .config.settings import Settings
from .core.assertions import result
from .core.base_client import BaseClient
from .core.resume_files import pdf


ROOT = Path(__file__).resolve().parent
STREAM = "resume:analyze:stream"
GROUP = "analyze-group"


def check_model(summary, report):
  # 兼容旧版本已落库的零分错误记录，避免历史数据被误判为有效评分。
  if not summary or summary.startswith("分析过程中出现错误"):
    report["model_result"] = "fallback"
    if summary and "Arrearage" in summary:
      report["provider_error"] = "Arrearage"
      match = re.search(r'"request_id"\s*:\s*"([a-f0-9-]{36})"', summary)
      if match:
        report["request_id"] = match.group(1)
    raise AssertionError("模型没有生成有效分析，拒绝把兜底记录计为成功")
  report["model_result"] = "analysis"


def execute(service, *command):
  return subprocess.check_output(
    ["docker", "compose", "-f", "compose.qa.yml", "exec", "-T", service, *command],
    cwd=ROOT.parent, timeout=25,
  )


def query(sql, run=execute):
  raw = run("postgres", "psql", "-U", "postgres", "-d", "interview_guide",
                "-At", "-v", "ON_ERROR_STOP=1", "-c", sql)
  return json.loads(raw)


def redis(*args, run=execute):
  return json.loads(run("redis", "redis-cli", "--json", *args))


def login(client, path=ROOT / "docker-account.json"):
  if not path.exists():
    user = "qa_" + secrets.token_hex(6)
    account = dict(username=user, email=user + "@example.test", password=secrets.token_hex(16))
    result(client.post("/api/auth/register", json=account))
    with path.open("x", encoding="utf-8") as out:
      json.dump(account, out)
  account = json.loads(path.read_text(encoding="utf-8"))
  return result(AuthApi(client).login(account["username"], account["password"]))["id"]


def verify(client, existing, report, *, run=execute, account=ROOT / "docker-account.json"):
  api = ResumeApi(client)
  owner = login(client, account)
  assert type(owner) is int
  report["user_id"] = owner
  if existing is not None:
    key = existing
    name = result(api.get_resume_detail(key))["filename"]
    assert name.startswith("qa-real-")
  else:
    name = "qa-real-" + secrets.token_hex(6) + ".pdf"
  content = pdf(name[:-4])
  if not existing:
    data = result(api.upload_resume({"file": (name, content, "application/pdf")}))
    assert data["duplicate"] is False
    key = data["resume"]["id"]
    report["states"].append(data["resume"]["analyzeStatus"])
  assert type(key) is int and key > 0
  report["resume_id"] = key
  print("resume_id", key, flush=True)
  row = query(f"""SELECT row_to_json(r) FROM
    (SELECT owner_id, file_size, file_hash, storage_key, original_filename,
    analyze_status FROM resumes WHERE id={key}) r""", run)
  assert row["owner_id"] == owner and row["original_filename"] == name
  assert row["file_size"] == len(content)
  digest = hashlib.sha256(content).hexdigest()
  assert row["file_hash"].lower() == digest
  report["postgres"] = {"bytes": len(content), "sha256": digest, "owner_match": True}
  stored = run("storage", "mc", "cat", "qa/interview-guide/" + row["storage_key"])
  assert hashlib.sha256(stored).hexdigest() == digest
  report["minio"] = {"bucket": "interview-guide", "sha256_match": True}
  print("PostgreSQL + MinIO SHA-256 OK", flush=True)
  start = time.monotonic()
  while True:
    detail = result(api.get_resume_detail(key))
    state = detail["analyzeStatus"]
    if not report["states"] or state != report["states"][-1]:
      report["states"].append(state)
      print("state", state, flush=True)
    if state in ("COMPLETED", "FAILED") or time.monotonic() - start >= 180:
      break
    time.sleep(2)

  entries = redis("XREVRANGE", STREAM, "+", "-", "COUNT", "200", run=run)
  ids = [mid for mid, fields in entries
         if dict(zip(fields[::2], fields[1::2])).get("resumeId") == str(key)]
  assert ids, "Stream 中未找到对应 resumeId"
  for _ in range(6):
    group = next(g for g in redis("XINFO", "GROUPS", STREAM, run=run) if g["name"] == GROUP)
    pending = redis("XPENDING", STREAM, GROUP, min(ids), max(ids), "200", run=run)
    if not any(p[0] in ids for p in pending) and group["lag"] == 0:
      break
    time.sleep(1)
  report["redis"] = dict(stream=STREAM, group=GROUP, ids=ids, lag=group["lag"],
                         pending=group["pending"], delivered=group["last-delivered-id"])
  assert group["lag"] == 0 and not any(p[0] in ids for p in pending)
  db = query(f"""SELECT row_to_json(r) FROM (SELECT analyze_status, count(a.id) AS analyses,
    max(a.overall_score) AS score, max(length(a.summary)) AS summary_length
    FROM resumes s LEFT JOIN resume_analyses a ON s.id=a.resume_id
    WHERE s.id={key} GROUP BY analyze_status) r""", run)
  report["analysis"] = db
  report["configured_model"] = run("app", "printenv", "AI_MODEL").decode().strip()
  assert state == db["analyze_status"] == "COMPLETED", "任务未成功完成"
  assert db["analyses"] == len(detail["analyses"]) == 1
  assert 0 <= db["score"] <= 100 and db["score"] == detail["analyses"][0]["overallScore"]
  assert db["summary_length"] > 0 and name[:-4] in detail["resumeText"]
  check_model(detail["analyses"][0]["summary"], report)
  report["passed"] = True


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument("--existing", type=int, help="只复核已有 ID，不重新上传")
  args = parser.parse_args()
  if args.existing is not None and args.existing <= 0:
    parser.error("--existing 必须是正整数")
  client = BaseClient(Settings("http://127.0.0.1:8081", 30, "INFO"))
  now = datetime.now(timezone.utc)
  report = dict(started=now.isoformat(), states=[], passed=False)
  path = ROOT / "reports" / f"docker-{now:%Y%m%d-%H%M%S}.json"
  path.parent.mkdir(exist_ok=True)
  try:
    verify(client, args.existing, report)
  finally:
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(path, json.dumps(report), flush=True)
    try:
      if "user_id" in report:
        result(client.post("/api/auth/logout"))
    finally:
      client.close()


if __name__ == "__main__":
  main()
