import argparse
import json
import os
import secrets
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

import httpx

from ..core.assertions import result
from ..quality.report import rule
from ..quality.runner import config
from ..rag.__main__ import DATA, ingest, query
from ..rag.stack import BASE, ROOT, Stack
from ..verify_docker import login, verify
from .bridge import Bridge


class LiveStack(Stack):
  layers = Stack.layers + ("bailian",)

  def __init__(self, model):
    super().__init__()
    self.project = "interview-live-" + secrets.token_hex(6)
    self.env.update(AI_MODEL=model, QA_RELAY=secrets.token_hex(24), QA_LIVE_AGENT="1")

  def exec(self, service, *args):
    return subprocess.check_output(["docker", "exec", self.project + "-" + service + "-1",
                                    *args], timeout=30)


def agent(lab, calls):
  wrapper = "gradlew.bat" if os.name == "nt" else "gradlew"
  subprocess.run([str(ROOT / wrapper), "--offline", "-I", "qa/bailian.init.gradle",
                  ":app:test", "--tests", "*BailianSkillLiveTest"], cwd=ROOT,
                 env=lab.env, timeout=240, check=True)
  turns = [e for e in calls if e["phase"] == "agent"]
  assert len(turns) == 2
  before, after = turns
  assert before["finish"] == "tool_calls" and before["count"] == 1
  assert before["tool"] == "Skill" and before["args"] == {"command": "test-development"}
  assert before["call_id"] and after["returned"] == before["call_id"] and after["skill_body"]
  assert after["finish"] == "stop" and after["answer"]


def rag(c, lab, calls, data, save):
  ids, chunks, api = ingest(c, lab)
  data.update(ids=ids, chunks=chunks, api=api, rows=[])
  if chunks != api:
    raise AssertionError("分块数不一致")
  ids.pop("LONG")
  for i, (question, docs, facts) in enumerate(DATA["cases"], 1):
    offset = len(calls)
    answer = result(query(c, list(ids.values()), question))["answer"]
    events = calls[offset:]
    assert any(e["kind"] == "embedding" and e.get("status") == 200 for e in events)
    chat = [e for e in events if e["kind"] == "chat"]
    if not chat:
      assert "未检索到相关信息" in answer
    else:
      assert len(chat) == 1 and chat[0]["finish"] == "stop"
    hits = chat[0]["docs"] if chat else []
    assert len(hits) <= 3 and all(d in ids for d in hits)
    row = dict(n=i, question=question, expected=docs, facts=facts, answer=answer, docs=hits,
               recall=len(set(hits) & set(docs))/len(docs) if docs else None)
    row["hit"] = rule(row)
    data["rows"].append(row)
    save()
  known = [r for r in data["rows"] if r["expected"]]
  data.update(recall=sum(r["recall"] for r in known)/len(known),
              facts=sum(r["hit"] for r in known),
              refusals=sum(r["hit"] for r in data["rows"] if not r["expected"]))


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument("--live", required=True, action="store_true")
  parser.add_argument("--only", choices=["resume", "rag", "agent"])
  args = parser.parse_args()
  key, model = config()
  folder = ROOT / "qa/reports" / datetime.now().strftime("bailian-%Y%m%d-%H%M%S-%f")
  folder.mkdir(parents=True)
  lab = LiveStack(model)
  print(folder, lab.project, flush=True)
  data = dict(calls=[], checks={}, model=model, passed=False)
  worker = Bridge(lab.env["QA_RELAY"], key, model, data["calls"])

  def save():
    (folder / "result.json").write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                        encoding="utf8")

  try:
    if args.only == "agent":
      lab.compose("up", "-d", "model")
    else:
      lab.start(3)
    worker.start()
    with tempfile.TemporaryDirectory() as tmp, httpx.Client(
        base_url=BASE, timeout=130, trust_env=False) as c:
      account = Path(tmp) / "account.json"
      for phase in ([args.only] if args.only else ["resume", "agent", "rag"]):
        worker.phase = phase
        try:
          if phase == "resume":
            data["resume"] = dict(states=[], passed=False)
            verify(c, None, data["resume"], run=lab.exec, account=account)
            assert any(e.get("score") == data["resume"]["analysis"]["score"]
                       for e in data["calls"] if e["phase"] == "resume")
          elif phase == "agent":
            agent(lab, data["calls"])
          else:
            login(c, account)
            data["rag"] = {}
            rag(c, lab, data["calls"], data["rag"], save)
          data["checks"][phase] = "pass"
        except Exception as exc:
          import traceback
          line = traceback.extract_tb(exc.__traceback__)[-1]
          data["checks"][phase] = f"{type(exc).__name__} {Path(line.filename).name}:{line.lineno}"
        print(data["checks"], flush=True)
        save()
    data["passed"] = all(s == "pass" for s in data["checks"].values())
  finally:
    worker.stop.set()
    if worker.is_alive():
      worker.join(3)
    save()
    lab.stop()
    from .report import render
    render(folder, data)
  if not data["passed"]:
    raise SystemExit(1)


if __name__ == "__main__":
  main()
