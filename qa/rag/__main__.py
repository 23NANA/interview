import json
import tempfile
import time
from datetime import datetime
from pathlib import Path

import httpx
import pymupdf
import yaml

from ..api.auth_api import AuthApi
from ..core.assertions import result
from ..core.resume_files import DOCX, docx
from ..verify_docker import login
from .metrics import measure, summarize
from .provider import extract
from .stack import BASE, MONITOR, ROOT, Stack

API = "/api/knowledgebase"
DATA = yaml.safe_load((ROOT / "qa/data/rag.yaml").read_text(encoding="utf8"))


def client():
  return httpx.Client(base_url=BASE, timeout=40, trust_env=False)


def post(c, route, **kwargs):
  return c.post(API + route, headers=AuthApi(c).csrf_headers(), **kwargs)


def upload(c, tag, ext, text):
  time.sleep(.45)
  raw = text.encode()
  if ext == "pdf":
    with pymupdf.open() as pdf:
      pdf.new_page().insert_text((50, 80), text)
      raw = pdf.tobytes()
  elif ext == "docx":
    raw = docx(text)
  mime = {"pdf": "application/pdf", "docx": DOCX, "txt": "text/plain"}.get(ext, "image/gif")
  return post(c, "/upload", files={"file": (tag + "." + ext, raw, mime)})


def query(c, ids, question):
  time.sleep(.16)
  return post(c, "/query", json=dict(knowledgeBaseIds=ids, question=question))


def ingest(c, stack):
  ids = {}
  docs = dict(DATA["documents"], LONG=["txt", "alpha. " * 1800 + "ENDMARK"])
  for tag, (ext, text) in docs.items():
    ids[tag] = result(upload(c, tag, ext, tag + " " + text))["knowledgeBase"]["id"]
  for _ in range(60):
    items = result(c.get(API + "/list"))
    states = [i["vectorStatus"] for i in items]
    if "FAILED" in states:
      raise AssertionError(states)
    if len(items) == len(ids) and all(s == "COMPLETED" for s in states):
      break
    time.sleep(1)
  else:
    raise TimeoutError(states)
  rows = stack.vectors()
  chunks = {}
  for tag, key in ids.items():
    hits = [v for v in rows if v["kb"] == str(key)]
    chunks[tag] = len(hits)
    content = " ".join(h["content"] for h in hits)
    assert tag in content and all(h["dim"] == 1024 for h in hits)
    if tag == "LONG":
      assert len(hits) > 1 and "ENDMARK" in content
    else:
      assert len(hits) == 1 and docs[tag][1] in content
  assert len(rows) == sum(chunks.values())
  return ids, chunks, {t: next(i["chunkCount"] for i in items if i["id"] == key)
                       for t, key in ids.items()}


def evaluate(c, ids, k):
  rows = []
  offset = len(c.get(MONITOR).json())
  for n, case in enumerate(DATA["cases"], 1):
    question, labels, facts = case
    start = time.monotonic()
    answer = result(query(c, list(ids.values()), question))["answer"]
    ms = round((time.monotonic() - start - .16) * 1000, 1)
    traces = c.get(MONITOR).json()
    new = traces[offset:]
    offset = len(traces)
    if new:
      assert len(new) == 1 and new[0]["question"] == question, new
      docs, context = new[0]["docs"], new[0]["context"]
      assert docs and all(d in ids for d in docs)
    else:
      assert "未检索到相关信息" in answer, answer
      docs, context = [], ""
    row = measure(case, docs, context, answer, k)
    row.update(n=n, ms=ms, context=context, actual_ids=[ids[d] for d in docs],
               holdout=n in DATA["holdout"])
    if not row["correct"]:
      gold = " ".join(DATA["documents"][d][1] for d in labels)
      row["replay"] = extract(gold, question)
    rows.append(row)
  return rows


def run(stack, tmp, report):
  for k in [1, 3]:
    stack.start(k)
    with client() as c:
      login(c, tmp / "owner.json")
      if k == 1:
        ids, report["chunks"], report["api_chunks"] = ingest(c, stack)
        report["long_id"] = ids.pop("LONG")
        report["ids"] = ids
        print(report, flush=True)
      rows = evaluate(c, ids, k)
      report[str(k)] = dict(rows=rows, stats=summarize(rows),
                            holdout=summarize([r for r in rows if r["holdout"]]))
      print(k, summarize(rows), flush=True)
  from .checks import verify
  verify(stack, tmp, report, client, query, upload)


def main():
  stack = Stack()
  folder = ROOT / "qa/reports" / datetime.now().strftime("day15-%Y%m%d-%H%M%S-%f")
  folder.mkdir(parents=True)
  print(folder, stack.project, flush=True)
  report = {"passed": False}
  try:
    with tempfile.TemporaryDirectory() as tmp:
      run(stack, Path(tmp), report)
    report["passed"] = True
  finally:
    (folder / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                        encoding="utf8")
    stack.stop()
    from .report import render
    render(folder, report)


if __name__ == "__main__":
  main()
