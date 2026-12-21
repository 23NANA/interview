"""Replay frozen embeddings through the API and pgvector. No external model calls."""
import argparse
import json
import subprocess
import tempfile
import time
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from .__main__ import load_run
from .dataset import digest, read
from .live import plan, rankings
from .metrics import retrieval
from ..rag.__main__ import API, MONITOR, ROOT, Stack, client, login, query, result, upload


class ReplayStack(Stack):
    layers = Stack.layers + ("rag-replay",)


def inputs(data, rows):
    vectors = {}
    for job, row in zip(plan(data), rows):
        if job[0] != "embedding":
            break
        texts = job[2]["input"]
        if len(texts) != len(row["vectors"]):
            raise ValueError("向量批次不完整")
        for text, vec in zip(texts, row["vectors"]):
            if len(vec) != 1024 or text in vectors:
                raise ValueError("输入重复或向量维度有误")
            vectors[text] = vec
    if len(vectors) != 180:
        raise ValueError("回放数据不完整")
    return vectors


def request(fn, *args):
    for attempt in range(3):
        response = fn(*args)
        if response.json().get("code") != 8001 or attempt == 2:
            return result(response)
        print("API rate limit, waiting for the window to expire", flush=True)
        time.sleep(2.2)


def ingest(c, stack, rag):
    ids = {}
    for doc in rag["documents"]:
        info = request(upload, c, doc["id"], "txt", doc["text"])
        ids[doc["id"]] = info["knowledgeBase"]["id"]
        if len(ids) % 10 == 0:
            print(len(ids), "uploaded", flush=True)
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
    actual = stack.vectors()
    if (len(actual) != len(ids) or {r["kb"]:r["content"].strip() for r in actual} !=
            {str(ids[d["id"]]):d["text"] for d in rag["documents"]}):
        raise AssertionError("pgvector 中的文档与原文不一致")
    return ids


def run_queries(c, rag, ids):
    ranks = {}
    for n, case in enumerate(rag["cases"], 1):
        question = case["history"] + case["question"]
        request(query, c, list(ids.values()), question)
        trace = c.get(MONITOR).raise_for_status().json()[-1]
        if trace["question"] != question:
            raise AssertionError(f"未捕获本轮上下文 {case['id']}")
        ranks[case["id"]] = trace["docs"]
        if not n % 25:
            print(n, "queries", flush=True)
    return retrieval(rag, ranks)


def compare(rag, before, after):
    changes, regressions, unrelated = [], [], []
    for q in rag["cases"]:
        key = q["id"]
        a, b = (m["rankings"][key] for m in (before,after))
        if a == b:
            continue
        gold = set(q["expected"])
        if not gold.intersection(a) <= gold.intersection(b):
            regressions.append(key)
        if q["kind"] != "cross":
            unrelated.append(key)
        changes.append(dict(id=key, before=a, after=b, expected=q["expected"]))
    gain = after["groups"]["cross"]["complete"] - before["groups"]["cross"]["complete"]
    return dict(changes=changes, regressions=regressions, unrelated_changes=unrelated,
                gained_complete=gain, passed=gain>0 and not regressions and not unrelated)


def export_fixture(source, path):
    """Freeze candidate order without distributing embeddings or paid responses."""
    data = read()
    ordered = rankings(data, load_run(source, data), k=9)
    rag = data["rag"]
    snapshot = dict(dataset=digest(data), documents={d["id"]:d["text"] for d in rag["documents"]},
                    cases=[dict(id=q["id"], question=q["question"], candidates=ordered[q["id"]],
                                expected=q["expected"]) for q in rag["cases"] if q["kind"]=="cross"])
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2)+"\n",encoding="utf8")


def run(source):
    data = read()
    rows = load_run(source, data)
    rag = data["rag"]
    cache = inputs(data, rows)
    stack = ReplayStack()
    folder = ROOT / "qa/reports" / datetime.now().strftime("rag-replay-%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    print(folder, stack.project, flush=True)
    report = dict(dataset=digest(data), k=3, threshold=0.28, rewrite=False,
                  jar=sha256((ROOT/stack.env["QA_APP_JAR"]).read_bytes()).hexdigest())
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        vector_file = Path(tmp) / "embeddings.json"
        vector_file.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf8")
        stack.env["QA_RAG_REPLAY_FILE"] = "./" + vector_file.relative_to(ROOT).as_posix()
        try:
            for mode in ("before","after"):
                stack.env["QA_RAG_MULTI_PART"] = str(mode=="after").lower()
                stack.start(3)
                with client() as c:
                    login(c, Path(tmp)/"owner.json")
                    if mode=="before":
                        ids = ingest(c, stack, rag)
                    metrics = run_queries(c, rag, ids)
                    report[mode] = metrics
                    print(mode, metrics["total"], metrics["groups"]["cross"], flush=True)
            report["baseline_matches_cosine"] = report["before"]["rankings"] == rankings(data,rows)
            report.update(compare(rag,report["before"],report["after"]))
            if not report["passed"]:
                raise AssertionError("跨文档召回未改善或发生回退")
        except Exception:
            for service in ("model","app"):
                logs = subprocess.run(["docker","logs","--tail","120", stack.project+"-"+service+"-1"],
                                      capture_output=True, timeout=10)
                for line in (logs.stdout + logs.stderr).decode("utf8","replace").splitlines():
                    if "unmatched replay input" in line or "Caused by:" in line:
                        print(line[:160], flush=True)
            raise
        finally:
            (folder/"comparison.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",
                                                  encoding="utf8")
            stack.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--export-fixture", type=Path, help="仅导出 Java 回归所需的候选顺序，不启动容器")
    args = parser.parse_args()
    if args.export_fixture:
        export_fixture(args.run, args.export_fixture)
    else:
        run(args.run)
