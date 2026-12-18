"""默认提供 Day 8 固定响应；Day 9 在独立容器启用按样本隔离的故障。"""
import json
import os
import re
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock


PLANS = {
  "normal": ("ok",),
  "rate": ("429", "ok"),
  "server": ("500", "ok"),
  "invalid": ("invalid", "ok"),
  "slow": ("delay", "ok"),
  "down": ("500",),
  "limited": ("429",),
  "arrearage": ("400",),
  "broken": ("invalid",),
  "write": ("db-reject", "ok"),
  "unwritable": ("db-reject",),
}


SCENARIOS = {**PLANS, "load": ("wait",), "timeout": ("delay",)}


class FaultLog:
  def __init__(self):
    self.events = OrderedDict()
    self.timings = OrderedDict()
    self.lock = Lock()

  def take(self, key, scenario):
    plan = SCENARIOS[scenario]
    with self.lock:
      history = self.events.setdefault(key, [])
      action = plan[min(len(history), len(plan) - 1)]
      history.append(action)
      if len(self.events) > 512:
        self.events.popitem(last=False)
      return action

  def read(self, key):
    with self.lock:
      return list(self.events.get(key, []))

  def record(self, key, action, started, elapsed):
    with self.lock:
      self.timings.setdefault(key, []).append(
        dict(action=action, start_ms=started, duration_ms=elapsed))
      if len(self.timings) > 512:
        self.timings.popitem(last=False)

  def timing(self, key):
    with self.lock:
      return list(self.timings.get(key, []))


FAULTS = FaultLog()
ENABLED = os.getenv("QA_FAULTS") == "1"


QUESTIONS = [
  "QA1: How do you isolate API tests?",
  "QA2: How do you validate asynchronous jobs?",
  "QA3: How would you index a SQL query?",
]


def generate(prompt):
  if "scoreDetail" in prompt:
    return "resume", dict(
      overallScore=80, summary="QA fixture resume", strengths=["API testing"],
      suggestions=[dict(category="技能", priority="中", issue="Indexing", recommendation="Add metrics")],
      scoreDetail=dict(projectScore=32, skillMatchScore=16, contentScore=12,
                       structureScore=12, expressionScore=8),
    )
  if "questionEvaluations" in prompt:
    return "evaluation", dict(
      overallScore=81, overallFeedback="QA fixture evaluation",
      strengths=["Testing"], improvements=["Examples"],
      questionEvaluations=[
        dict(questionIndex=i, score=80 + i, feedback=f"feedback-{i}",
             referenceAnswer=f"reference-{i}", keyPoints=["example"])
        for i in range(3)
      ],
    )
  if "overallFeedback" in prompt and "improvements" in prompt:
    return "summary", dict(overallFeedback="QA fixture summary",
                           strengths=["Testing"], improvements=["Examples"])
  if "questions" in prompt and "topicSummary" in prompt:
    resume = "专注于项目经历" in prompt
    selected = QUESTIONS[:2] if resume else QUESTIONS[2:]
    return "resume_questions" if resume else "skill_questions", dict(questions=[
      dict(question=q, type="PROJECT" if resume else "MYSQL",
           category="Project" if resume else "MySQL", topicSummary=q, followUps=[])
      for q in selected
    ])
  raise ValueError("unexpected prompt")


class Handler(BaseHTTPRequestHandler):
  def send_json(self, status, obj):
    payload = json.dumps(obj).encode()
    self.send_response(status)
    self.send_header("Content-Type", "application/json")
    self.send_header("Content-Length", str(len(payload)))
    self.end_headers()
    try:
      self.wfile.write(payload)
    except (BrokenPipeError, ConnectionResetError):
      pass  # 延时场景下客户端已按预期超时

  def do_GET(self):
    if ENABLED and re.fullmatch(r"/timings/[a-f0-9]{16}", self.path):
      return self.send_json(200, FAULTS.timing(self.path.split("/")[-1]))
    if ENABLED and re.fullmatch(r"/events/[a-f0-9]{16}", self.path):
      return self.send_json(200, {"events": FAULTS.read(self.path.split("/")[-1])})
    self.send_error(404)

  def read_body(self):
    if self.headers.get("Transfer-Encoding", "").lower() != "chunked":
      return self.rfile.read(int(self.headers["Content-Length"]))
    data = bytearray()
    while True:
      size = int(self.rfile.readline().split(b";", 1)[0], 16)
      if not size:
        self.rfile.readline()
        return data
      data.extend(self.rfile.read(size))
      if self.rfile.read(2) != b"\r\n":
        raise ValueError("invalid chunk")

  def do_POST(self):
    if self.path != "/v1/chat/completions":
      return self.send_error(404)
    body = json.loads(self.read_body())
    try:
      prompt = "\n".join(str(m["content"]) for m in body["messages"])
      stage, data = generate(prompt)
    except ValueError:
      return self.send_error(422, "unexpected prompt")
    print("fixture:", stage)
    action = "ok"
    if ENABLED and stage == "resume":
      tag = re.search(r"day9-([a-z]+)-([a-f0-9]{16})", prompt)
      if not tag or tag[1] not in SCENARIOS:
        return self.send_error(422, "unknown fixture")
      action = FAULTS.take(tag[2], tag[1])
      started = time.time_ns() // 1000000
      timer = time.perf_counter()
      if action == "wait":
        time.sleep(0.35)
      if action in ("400", "429", "500"):
        code = "Arrearage" if action == "400" else action
        return self.send_json(int(action), {"error": {"code": code, "message": "QA fault"}})
      if action == "delay":
        time.sleep(5)
        data["summary"] = "late response"
      if action == "db-reject":
        # JSON 可表示空字符，PostgreSQL text 列不能保存该字符。
        data["summary"] = "QA\u0000fixture"
    content = '{"incomplete":' if action == "invalid" else json.dumps(data, ensure_ascii=False)
    if ENABLED and stage == "resume":
      elapsed = round((time.perf_counter() - timer) * 1000, 2)
      FAULTS.record(tag[2], action, started, elapsed)
    self.send_json(200, dict(
      id="chatcmpl-" + stage, object="chat.completion", created=1700000000,
      model="qa-fixture", choices=[dict(index=0, finish_reason="stop",
        message=dict(role="assistant", content=content))],
      usage=dict(prompt_tokens=1, completion_tokens=1, total_tokens=2),
    ))


if __name__ == "__main__":
  ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
