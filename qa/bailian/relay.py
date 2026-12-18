"""Container side, no provider credentials or generated responses."""
import json
import os
import queue
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

jobs = queue.Queue(16)
pending = {}


class Relay(BaseHTTPRequestHandler):
  def log_message(self, *args):
    pass

  def reply(self, code, data):
    raw = json.dumps(data).encode()
    self.send_response(code)
    self.send_header("Content-Type", "application/json")
    self.send_header("Content-Length", str(len(raw)))
    self.end_headers()
    self.wfile.write(raw)

  def allowed(self):
    return secrets.compare_digest(self.headers.get("Authorization", ""),
                                  "Bearer " + os.environ["QA_RELAY"])

  def do_GET(self):
    if self.path == "/trace":
      return self.reply(200, [])
    if self.path != "/next" or not self.allowed():
      return self.reply(403, {})
    try:
      self.reply(200, jobs.get(timeout=.5))
    except queue.Empty:
      self.reply(200, None)

  def body(self):
    if self.headers.get("Transfer-Encoding", "").lower() != "chunked":
      return json.loads(self.rfile.read(int(self.headers["Content-Length"])))
    buf = bytearray()
    while True:
      size = int(self.rfile.readline().split(b";")[0], 16)
      if not size:
        self.rfile.readline()
        return json.loads(buf)
      buf.extend(self.rfile.read(size))
      self.rfile.read(2)

  def do_POST(self):
    if not self.allowed():
      return self.reply(403, {})
    if self.path == "/done":
      reply = self.body()
      target = pending.get(reply["id"])
      if target:
        target.put(reply)
      return self.reply(200, {})
    if self.path not in ("/v1/chat/completions", "/v1/embeddings"):
      return self.reply(404, {})
    body = self.body()
    token = secrets.token_hex(12)
    target = pending[token] = queue.Queue()
    try:
      jobs.put(dict(id=token, path=self.path, body=body), timeout=2)
      res = target.get(timeout=135)
      self.reply(res["status"], res["body"])
    except (queue.Empty, queue.Full):
      self.reply(504, {})
    finally:
      pending.pop(token, None)


if __name__ == "__main__":
  ThreadingHTTPServer(("0.0.0.0", 8080), Relay).serve_forever()
