"""独立替身，只读取实际请求，不访问评测标注。"""
import hashlib
import os
import time
import json
import re
import struct
import base64
from http.server import ThreadingHTTPServer

if __package__:
  from ..fixtures.model_stub import Handler
else:
  from stub import Handler

REPLAY = None
if os.getenv("QA_RAG_EMBEDDINGS"):
  with open(os.environ["QA_RAG_EMBEDDINGS"], encoding="utf8") as stream:
    REPLAY = json.load(stream)


def embed(text):
  if REPLAY is not None:
    return REPLAY[text.strip()]
  vec = [0.0] * 1024
  for word in set(re.findall("[a-z]+", text.lower())):
    idx = int(hashlib.sha256(word.encode()).hexdigest(), 16) % len(vec)
    vec[idx] += 1
  if not any(vec):
    vec[0] = 1
  return vec


def extract(context, question):
  matches = []
  for key, val in re.findall(r"([A-Za-z]+ [A-Za-z]+): ([\w-]+)", context):
    if key.lower() in question.lower():
      matches.append(val)
  return " ".join(matches) or "没有找到相关信息"


class RagHandler(Handler):
  traces = []

  def do_GET(self):
    if self.path == "/trace":
      return self.send_json(200, self.traces[-100:])
    self.send_error(404)

  def do_POST(self):
    body = json.loads(self.read_body())
    if os.getenv("QA_DAY19") == "1":
      if self.path == "/v1/embeddings" and "QA19WAIT" in str(body.get("input")):
        time.sleep(14)
      if self.path == "/v1/chat/completions" and "QA19FAIL" in str(body.get("messages")):
        return self.send_json(400, {"error": {"message": "fixture rejection", "type": "qa"}})
    usage = dict(prompt_tokens=1, total_tokens=2, completion_tokens=1)
    if self.path == "/v1/embeddings":
      inputs = body["input"]
      if isinstance(inputs, str):
        inputs = [inputs]
      items = []
      for i, text in enumerate(inputs):
        try:
          value = embed(text)
        except KeyError:
          print("unmatched replay input", len(text), hashlib.sha256(text.encode()).hexdigest()[:12],
                "kb_id" in text, flush=True)
          return self.send_json(400, {"error": {"message": "unknown replay input", "type": "qa"}})
        if body.get("encoding_format") == "base64":
          value = base64.b64encode(struct.pack("<1024f", *value)).decode()
        items.append(dict(index=i, object="embedding", embedding=value))
      return self.send_json(200, dict(object="list", data=items, usage=usage, model="fixture"))
    if self.path != "/v1/chat/completions":
      return self.send_error(404)
    prompt = body["messages"][-1]["content"]
    if "---文档内容开始---" not in prompt:
      return self.send_error(422)
    context = prompt.split("---文档内容开始---")[1].split("---文档内容结束---")[0]
    question = prompt.split("## 用户问题")[1].split("## 回答要求")[0].strip()
    self.traces.append(dict(question=question, context=context,
                            docs=re.findall(r"DOC[0-9]{2}", context)))
    answer = extract(context, question)
    self.send_json(200, dict(id="fixture", object="chat.completion", model="fixture",
                            created=1700000000, usage=usage, choices=[dict(index=0,
                            finish_reason="stop", message=dict(role="assistant", content=answer))]))


if __name__ == "__main__":
  ThreadingHTTPServer(("0.0.0.0", 8080), RagHandler).serve_forever()
