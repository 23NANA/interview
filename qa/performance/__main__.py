from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".venv/load"))

from locust.env import Environment
import argparse
from datetime import datetime
import json
from time import perf_counter

from ..config.settings import Settings
from ..core.base_client import BaseClient
from ..verify_docker import login
from .metrics import summary
from .workload import User, fixture, parallel, run_batch
from .report import render


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument("--users", type=int, choices=[2, 4, 8], default=4)
  parser.add_argument("--reads", type=int, choices=range(5, 51), default=20)
  args = parser.parse_args()
  dest = ROOT / "reports" / datetime.now().strftime("day11-%Y%m%d-%H%M%S-%f")
  dest.mkdir(parents=True)
  print(dest, flush=True)
  report = dict(host=User.host, reads=[], batches=[], passed=False)
  monitor = fixture()
  path = ROOT / "day9-account.json"
  if not path.exists():
    client = BaseClient(Settings(User.host, 12, "WARNING"))
    try:
      login(client, path)
    finally:
      client.close()
  account = json.loads(path.read_text(encoding="utf-8"))
  env = Environment(user_classes=[User])
  runner = env.create_local_runner()
  users = [User(env) for _ in range(args.users)]
  try:
    for user in users:
      user.prepare(account)
    levels = [n for n in (1, 2, 4, 8) if n <= args.users]
    for count in levels:
      start = perf_counter()
      tasks = parallel(User.query_list, [(u, args.reads) for u in users[:count]])
      rows = [r for task in tasks for r in task.value]
      stats = summary(rows, perf_counter() - start)
      report["reads"].append(dict(stats, concurrency=count))
      print("list", count, stats, flush=True)
      if stats["errors"] or stats["p95"] > 2000:
        return False
    plan = [("unique", n) for n in levels if n <= 4]
    plan.extend([("slow", 1), ("duplicate", min(4, args.users))])
    if args.users == 8:
      plan.append(("limit", 8))
    for mode, count in plan:
      batch = {}
      report["batches"].append(batch)
      run_batch(users[:count], monitor, mode, batch)
      print(mode, count, batch["http"], batch["faults"], flush=True)
      if batch["faults"] or batch["http"]["p95"] > 5000:
        return False
    report["passed"] = True
  finally:
    for user in users:
      try:
        user.call("POST", "/api/auth/logout")
      except Exception:
        report["passed"] = False
      user.client.close()
    runner.quit()
    monitor.close()
    report["locust"] = {entry.name: dict(count=entry.num_requests, errors=entry.num_failures)
                        for entry in env.stats.entries.values()}
    (dest / "metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    (dest / "index.html").write_text(render(report), encoding="utf-8")
    print(dest / "index.html", flush=True)
  return report["passed"]


if __name__ == "__main__":
  raise SystemExit(0 if main() else 1)
