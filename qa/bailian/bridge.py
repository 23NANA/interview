import json
import re
import threading
import time

import httpx

from ..quality.runner import URL

LOCAL = "http://127.0.0.1:21589"
EMBED = "/v1/embeddings"
CHAT = "/v1/chat/completions"


class Bridge(threading.Thread):
  def __init__(self, token, key, model, calls):
    super().__init__(daemon=True)
    self.token, self.key, self.model = token, key, model
    self.calls = calls
    self.stop = threading.Event()
    self.phase = "resume"

  def forward(self, remote, job):
    path, body = job["path"], job["body"]
    if len(self.calls) >= 60 or path not in (CHAT, EMBED):
      return 400, {"error": {"message": "QA request limit"}}
    kind = "embedding" if path == EMBED else "chat"
    if self.phase == "agent" and sum(e.get("phase") == "agent" for e in self.calls) >= 2:
      return 400, {"error": {"message": "QA single skill budget exceeded"}}
    if body["model"] != ("text-embedding-v3" if path == EMBED else self.model):
      return 400, {"error": {"message": "QA model mismatch"}}
    event = dict(kind=kind, phase=self.phase, model=body["model"])
    self.calls.append(event)
    if path == CHAT:
      body.update(enable_thinking=False, max_tokens=2600 if self.phase == "resume" else 450)
      for msg in body["messages"]:
        if msg["role"] == "tool":
          event.update(returned=msg.get("tool_call_id"), skill_body="质量意识" in msg["content"])
        if msg["role"] == "user" and self.phase == "rag":
          prompt = msg["content"]
          context = prompt.split("---文档内容开始---")[-1].split("---文档内容结束---")[0]
          event["docs"] = re.findall(r"DOC[0-9]{2}", context)
    start = time.monotonic()
    res = remote.post(URL if path == CHAT else URL.replace("chat/completions", "embeddings"),
                      json=body)
    event.update(status=res.status_code, ms=round((time.monotonic()-start)*1000))
    if res.status_code != 200:
      return res.status_code, {"error": {"message": "Bailian request failed"}}
    data = res.json()
    event["tokens"] = {k: v for k, v in data["usage"].items() if type(v) is int}
    if path == EMBED:
      event["vectors"] = len(data["data"])
    else:
      choice = data["choices"][0]
      event["finish"] = choice["finish_reason"]
      msg = choice["message"]
      if self.phase == "agent":
        tools = msg.get("tool_calls") or []
        if tools:
          event.update(call_id=tools[0]["id"], tool=tools[0]["function"]["name"],
                       args=json.loads(tools[0]["function"]["arguments"]), count=len(tools))
        else:
          event["answer"] = msg.get("content")
      if self.phase == "resume":
        try:
          from ..evaluation.scoring import LIMITS
          output = json.loads(msg["content"])
          event["raw_score"] = output["overallScore"]
          event["score"] = sum(output["scoreDetail"][key] for key in LIMITS)
        except (KeyError, ValueError, TypeError):
          pass
    print(len(self.calls), event["phase"], kind, event["status"], flush=True)
    return 200, data

  def run(self):
    with httpx.Client(base_url=LOCAL, timeout=5, trust_env=False,
                      headers={"Authorization": "Bearer " + self.token}) as local, \
         httpx.Client(timeout=115, trust_env=False,
                      headers={"Authorization": "Bearer " + self.key}) as remote:
      while not self.stop.is_set():
        try:
          job = local.get("/next").raise_for_status().json()
          if not job:
            continue
          try:
            status, body = self.forward(remote, job)
          except Exception as exc:
            print("bridge", type(exc).__name__, flush=True)
            status, body = 400, {"error": {"message": "QA forwarding failed"}}
          local.post("/done", json=dict(id=job["id"], status=status, body=body)).raise_for_status()
        except httpx.HTTPError:
          time.sleep(.3)
