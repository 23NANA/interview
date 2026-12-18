import json
import os
import subprocess
import sys
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REPORTS = ROOT / "qa/reports"
MODULES = ROOT / "frontend/node_modules"
SUITES = {
  "offline": ("离线回归", "评分规则、数据校验与框架自测"),
  "day8": ("面试全链路", "上传、面试、评分与 PDF 导出"),
  "day9": ("故障注入", "11 个异常与重试场景"),
  "day10": ("AI 质量评测", "合成响应回放 · 无付费调用"),
  "day11": ("性能与并发", "Locust · 限流与幂等性"),
}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
lock = threading.Lock()


@contextmanager
def database():
  db = psycopg2.connect(host="127.0.0.1", port=25432, user="postgres", dbname="qa",
                        password=os.environ["QA_DB_PASSWORD"], connect_timeout=4,
                        options="-c timezone=Asia/Shanghai")
  try:
    with db, db.cursor(cursor_factory=RealDictCursor) as cur:
      yield cur
  finally:
    db.close()


def sql(query, args=()):
  with database() as cur:
    cur.execute(query, args)
    return cur.fetchall() if cur.description else []


def report(folder):
  path = REPORTS / folder
  if path.resolve().parent != REPORTS.resolve():
    raise ValueError("invalid report")
  return path / ("index.html" if folder.startswith(("day10-", "day11-")) else "html/index.html")


def inspect_run(folder):
  path = REPORTS / folder
  if not report(folder).is_file():
    return None
  if folder.startswith(("day10-", "day11-")):
    data = json.loads((path / "metrics.json").read_text(encoding="utf8"))
    if folder.startswith("day10-"):
      return "done", "评测完成", []
    return ("pass" if data["passed"] else "fail"), "性能检查", []
  junit = path / "junit.xml"
  if not junit.exists():
    return None
  items = ElementTree.parse(junit).findall(".//testcase")
  cases = [dict(name=i.get("name"), ok=all(i.find(k) is None for k in
                ("error", "failure", "skipped"))) for i in items]
  passed = sum(c["ok"] for c in cases)
  return ("pass" if passed == len(items) and items else "fail"), f"{passed}/{len(items)}", cases


@app.on_event("startup")
def init():
  REPORTS.mkdir(exist_ok=True)
  sql("""CREATE TABLE IF NOT EXISTS runs(
    id serial PRIMARY KEY, suite text, started timestamp DEFAULT localtimestamp,
    state text DEFAULT 'queued', note text DEFAULT '', folder text UNIQUE,
    log text DEFAULT '', cases jsonb DEFAULT '[]', users_count int DEFAULT 4)""")
  sql("UPDATE runs SET state='fail',note='服务中断' WHERE state='running'")
  known = {r["folder"] for r in sql("SELECT folder FROM runs")}
  for path in sorted(REPORTS.iterdir(), key=lambda p: p.stat().st_mtime):
    kind = path.name.split("-")[0]
    if kind not in SUITES or path.name in known or not path.is_dir():
      continue
    try:
      info = inspect_run(path.name)
      if info:
        state, note, cases = info
        stamp = datetime.strptime(path.name[len(kind)+1:], "%Y%m%d-%H%M%S-%f")
        sql("""INSERT INTO runs(suite,started,state,note,folder,cases,log)
               VALUES(%s,%s,%s,%s,%s,%s,'历史导入，详见报告') ON CONFLICT DO NOTHING""",
            (kind, stamp, state, note, path.name, json.dumps(cases)))
    except (OSError, ValueError, KeyError, ElementTree.ParseError):
      continue
  sql("CREATE TABLE IF NOT EXISTS tracked_cases(name text PRIMARY KEY)")
  threading.Thread(target=worker, daemon=True).start()


wake = threading.Event()


def worker():
  while True:
    rows = sql("""UPDATE runs SET state='running',started=localtimestamp
      WHERE id=(SELECT id FROM runs WHERE state='queued' ORDER BY id LIMIT 1)
      RETURNING id,suite,users_count""")
    if not rows:
      wake.wait(3)
      wake.clear()
      continue
    row = rows[0]
    try:
      execute(row["id"], row["suite"], row["users_count"])
    except Exception as exc:
      sql("UPDATE runs SET state='fail',note=%s WHERE id=%s", (type(exc).__name__, row["id"]))


def execute(key, kind, users):
  args = ["qa/run_report.py", "--gate"]
  if kind in ("day8", "day9"):
    args.append("--" + kind)
  elif kind == "day10":
    args = ["-m", "qa.evaluation"]
  elif kind == "day11":
    args = ["-m", "qa.performance", "--users", str(users)]
  env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
  for name in ("QA_DB_PASSWORD", "QA_EVAL_KEY", "QA_SCORE_JSONL", "QA_DAY8_PORT"):
    env.pop(name, None)
  folder = None
  with subprocess.Popen([sys.executable, "-u", *args], cwd=ROOT, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf8",
                        errors="replace") as proc:
    timer = threading.Timer(900, proc.kill)
    timer.start()
    try:
      for line in proc.stdout:
        if line.strip().endswith("index.html"):
          path = Path(line.strip())
          candidate = path.parent.parent if path.parent.name == "html" else path.parent
          if candidate.parent == REPORTS and candidate.name.startswith(kind + "-"):
            folder = candidate.name
        sql("UPDATE runs SET log=right(log || %s,32000) WHERE id=%s",
            (line.replace(chr(0), ""), key))
      code = proc.wait()
    finally:
      timer.cancel()
  info = inspect_run(folder) if folder else None
  state, note, cases = info or ("fail", "未生成报告", [])
  if code:
    state = "fail"
  sql("UPDATE runs SET state=%s,note=%s,folder=%s,cases=%s WHERE id=%s",
      (state, note, folder, json.dumps(cases), key))


@app.get("/api/runs")
def history():
  tracked = [r["name"] for r in sql("SELECT name FROM tracked_cases")]
  return dict(suites=SUITES, tracked=tracked, runs=sql("""SELECT id,suite,state,note,folder,
    to_char(started,'MM-DD HH24:MI:SS') AS stamp FROM runs ORDER BY id DESC LIMIT 300"""))


def validate(request):
  if (request.headers.get("origin") != str(request.base_url).rstrip("/")
      or request.headers.get("x-qa") != "run"):
    raise HTTPException(403)


@app.post("/api/track")
def track(request: Request, name: str, enabled: bool):
  validate(request)
  if not name or len(name) > 500:
    raise HTTPException(400)
  if enabled:
    sql("INSERT INTO tracked_cases VALUES(%s) ON CONFLICT DO NOTHING", (name,))
  else:
    sql("DELETE FROM tracked_cases WHERE name=%s", (name,))
  return {"enabled": enabled}


@app.post("/api/run/{kind}", status_code=202)
def launch(kind: str, request: Request, users: int = 4):
  validate(request)
  if kind not in SUITES or users not in (2, 4, 8):
    raise HTTPException(400)
  with lock:
    if sql("SELECT id FROM runs WHERE suite=%s AND state IN ('running','queued')", (kind,)):
      raise HTTPException(409)
    row = sql("INSERT INTO runs(suite,users_count) VALUES(%s,%s) RETURNING id",
              (kind, users))[0]
  wake.set()
  return row


@app.get("/api/runs/{key}")
def detail(key: int):
  rows = sql("SELECT cases,log FROM runs WHERE id=%s", (key,))
  if not rows:
    raise HTTPException(404)
  return rows[0]


@app.get("/report/{key}")
def download(key: int):
  rows = sql("SELECT folder FROM runs WHERE id=%s AND folder IS NOT NULL", (key,))
  if not rows or not report(rows[0]["folder"]).exists():
    raise HTTPException(404)
  return FileResponse(report(rows[0]["folder"]),
                      headers={"Content-Security-Policy": "sandbox allow-scripts allow-downloads allow-popups"})


@app.get("/")
def home():
  return FileResponse(HERE / "index.html")


@app.get("/{asset}")
def assets(asset: str):
  files = {"app.js": HERE / "app.js", "style.css": HERE / "style.css",
           "react.js": MODULES / "react/umd/react.production.min.js",
           "dom.js": MODULES / "react-dom/umd/react-dom.production.min.js"}
  return FileResponse(files[asset]) if asset in files else Response(status_code=404)
