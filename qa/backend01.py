"""Run the complete Gradle suite including the opt-in Redis, replay and paid Agent cases."""
import argparse
import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from .bailian.__main__ import LiveStack
from .bailian.bridge import Bridge
from .quality.runner import config
from .rag.stack import ROOT


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument("--live", action="store_true", required=True)
  parser.parse_args()
  reports = ROOT / "qa/reports"
  old = reports / "day10-live-20261218-111159-605783"
  new = reports / "day10-live-20261218-115329-683761"
  for file in (old/"metrics.json", new/"accuracy.json", old/"outputs.jsonl", new/"outputs.jsonl"):
    if not file.is_file():
      raise FileNotFoundError(file)
  key, model = config()
  lab = LiveStack(model)
  worker = Bridge(lab.env["QA_RELAY"], key, model, [])
  worker.phase = "agent"
  redis = subprocess.check_output(["docker", "run", "-d", "--rm", "-p", "127.0.0.1::6379",
                                   "redis:7"], text=True).strip()
  try:
    addr = subprocess.check_output(["docker", "port", redis, "6379/tcp"], text=True).strip()
    lab.env.update(QA_RATE_REDIS_PORT=addr.split(":")[-1], QA_SCORE_REPLAY=str(old),
                   QA_ACCURACY_REPLAY=str(new))
    lab.compose("up", "-d", "model")
    worker.start()
    wrapper = ROOT / ("gradlew.bat" if os.name == "nt" else "gradlew")
    subprocess.run([str(wrapper), "--offline", "--console=plain", "test", "build",
                    "--rerun-tasks", "--continue"], cwd=ROOT, env=lab.env, check=True)
    suites = [ET.parse(p).getroot() for p in (ROOT/"app/build/test-results/test").glob("TEST-*.xml")]
    totals = {k: sum(int(s.get(k, 0)) for s in suites) for k in ("tests","failures","errors","skipped")}
    print(totals)
    if not totals["tests"] or any(totals[k] for k in ("failures","errors","skipped")):
      raise SystemExit(1)
    first, last = worker.calls
    if (first.get("tool") != "Skill" or first.get("args") != {"command":"test-development"}
        or not first.get("call_id") or first["call_id"] != last.get("returned")
        or not last.get("skill_body") or last.get("finish") != "stop"):
      raise RuntimeError("Unexpected Agent exchange")
  finally:
    worker.stop.set()
    if worker.is_alive():
      worker.join(3)
    print("Agent requests",len(worker.calls),"tokens",
          sum(e.get("tokens",{}).get("total_tokens",0) for e in worker.calls))
    subprocess.run(["docker","stop",redis], check=False)
    lab.stop()


if __name__ == "__main__":
  main()
