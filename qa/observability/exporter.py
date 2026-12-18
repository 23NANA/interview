"""Short-lived QA exporter. Only the dedicated, structured event file is mounted."""
import json
import os
import re
import socket
from collections import defaultdict
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

EVENT = re.compile(r"([0-9a-f]{32}) (upload|publish|vectorize|query|retrieve|model) "
                   r"(ok|error) (\d+) (\d+) (\d+)")


def events(path=Path("/events/rag.log")):
  if not path.exists():
    return []
  rows = []
  for line in path.read_text(encoding="utf8").splitlines():
    match = EVENT.fullmatch(line)
    if match:
      trace, stage, status, ns, inp, out = match.groups()
      rows.append(dict(trace=trace, stage=stage, status=status, ns=int(ns),
                       prompt=int(inp), completion=int(out)))
  return rows


def read_resp(f):
  line = f.readline(4096)
  kind, value = line[:1], line[1:-2]
  if kind == b"*":
    return [read_resp(f) for _ in range(int(value))]
  if kind == b":":
    return int(value)
  if kind == b"$":
    size = int(value)
    return f.read(size+2)[:-2].decode() if size >= 0 else None
  raise ValueError("Redis group unavailable")


def backlog():
  with socket.create_connection(("redis", 6379), timeout=2) as s:
    s.sendall(b"XINFO GROUPS knowledgebase:vectorize:stream\r\n")
    with s.makefile("rb") as f:
      groups = read_resp(f)
  for values in groups:
    group = dict(zip(values[::2], values[1::2]))
    if group["name"] == "vectorize-group" and group.get("lag") is not None:
      return int(group["lag"]), int(group["pending"])
  raise ValueError("missing group or lag")


def metrics(rows, queue):
  totals = defaultdict(int)
  for stage in ("upload", "publish", "vectorize", "query", "retrieve", "model"):
    for status in ("ok", "error"):
      labels = f'{{stage="{stage}",status="{status}"}}'
      part = [r for r in rows if r["stage"] == stage and r["status"] == status]
      totals["rag_calls_total" + labels] = len(part)
      totals["rag_duration_seconds_total" + labels] = sum(r["ns"] for r in part) / 1e9
  cost = Decimal(0)
  for kind in ("prompt", "completion"):
    count = sum(r[kind] for r in rows if r["stage"] == "model")
    totals[f'rag_tokens_total{{kind="{kind}"}}'] = count
    cost += count * Decimal(os.environ.get("QA_" + kind.upper() + "_PER_MILLION", "0")) / 1000000
  totals["rag_estimated_cny_total"] = cost
  totals["rag_stream_available"] = int(queue is not None)
  if queue is not None:
    totals["rag_stream_lag"], totals["rag_stream_pending"] = queue
  return "".join(f"{key} {val}\n" for key, val in totals.items())


class Handler(BaseHTTPRequestHandler):
  def do_GET(self):
    if self.path not in ("/metrics", "/events"):
      return self.send_error(404)
    rows = events()
    if self.path == "/events":
      body, mime = json.dumps(rows), "application/json"
    else:
      try:
        queue = backlog()
      except (OSError, ValueError, KeyError):
        queue = None
      body, mime = metrics(rows, queue), "text/plain; version=0.0.4"
    self.send_response(200)
    self.send_header("Content-Type", mime)
    self.end_headers()
    self.wfile.write(body.encode())


if __name__ == "__main__":
  HTTPServer(("0.0.0.0", 9191), Handler).serve_forever()
