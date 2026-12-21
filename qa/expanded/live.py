"""Small paid benchmark. Count attempts before dispatch, never retry automatically."""
import argparse
import json
import math
from pathlib import Path
from time import monotonic

import httpx

from ..agent_lab.__main__ import SYSTEM as ROUTER, FUNCTION, evaluate
from ..evaluation.runner import PROMPTS
from ..quality.runner import URL, SYSTEM, USER, config
from .dataset import read, digest, build

LIMIT = 60
EMBED = URL.replace("chat/completions", "embeddings")
EMBED_MODEL = "text-embedding-v3"
SCORE_SYSTEM, SCORE_USER = [(PROMPTS / f"resume-analysis-{role}.st").read_text(encoding="utf8")
                            for role in ("system", "user")]


def plan(data):
    rag = data["rag"]
    texts = [d["text"] for d in rag["documents"]] + [
        q["history"]+q["question"] for q in rag["cases"]]
    for offset in range(0, len(texts), 10):
        yield "embedding", str(offset), dict(model=EMBED_MODEL, input=texts[offset:offset+10])
    for kind, count in dict(single=1, paraphrase=2, cross=2, contrast=1, unknown=3,
                            history=1, interference=2).items():
        group = [q for q in rag["cases"] if q["kind"] == kind]
        for i in range(count):
            case = group[(len(group)*(2*i+1))//(count*2)]
            yield "answer", case["id"], case
    for case in data["agent"]:
        if case["id"] in ("A01", "A31", "A55", "A21"):
            for rep in range(1, 4):
                yield "route", case["id"]+"-"+str(rep), case
    for sample in data["resumes"]["samples"]:
        if sample["family"] in ("CV081", "CV094", "CV087"):
            for rep in range(1, 4):
                yield "resume", sample["id"]+"-"+str(rep), sample


def resume_plan(data, batch):
    """Each ten-family shard remains inside one split and keeps its variants."""
    if batch not in range(1, 11):
        raise ValueError("简历批次应为 1 到 10")
    for sample in data["resumes"]["samples"]:
        if (int(sample["family"][2:])-1)//10 + 1 == batch:
            for rep in range(1, 4):
                yield "resume", sample["id"]+"-"+str(rep), sample


def unit(vector):
    length = math.sqrt(sum(v*v for v in vector))
    if not length or not math.isfinite(length):
        raise ValueError("invalid embedding")
    return [v/length for v in vector]


def rankings(data, results, k=3):
    vectors = []
    for row in results:
        if row["kind"] == "embedding":
            if int(row["key"]) != len(vectors):
                raise ValueError("missing embedding batch")
            vectors.extend(unit(v) for v in row["vectors"])
    docs, cases = data["rag"]["documents"], data["rag"]["cases"]
    if len(vectors) != len(docs)+len(cases) or len({len(v) for v in vectors}) != 1:
        raise ValueError("incomplete embeddings")
    return {q["id"]: [d for _,d in sorted(
        ((-sum(x*y for x,y in zip(vec, other)), doc["id"])
         for doc,other in zip(docs, vectors)), key=lambda pair: pair)[:k]]
        for q,vec in zip(cases, vectors[len(docs):])}


def payload(kind, item, model, context=""):
    if kind == "embedding":
        return item
    details = {}
    if kind == "resume":
        system, user = SCORE_SYSTEM, SCORE_USER.replace("{resumeText}", item["text"])
        details.update(response_format={"type":"json_object"})
    elif kind == "route":
        system, user = ROUTER, item["question"]
        details.update(tools=[dict(type="function", function=FUNCTION)], tool_choice="auto")
    else:
        system = SYSTEM
        user = USER.replace("{context}", context).replace("{question}", item["history"]+item["question"])
    return dict(model=model, enable_thinking=False, temperature=0.2 if kind=="resume" else 0,
                max_tokens=2600 if kind=="resume" else 450,
                messages=[dict(role="system", content=system), dict(role="user", content=user)], **details)


def decode(kind, item, body):
    if kind == "embedding":
        rows = sorted(body["data"], key=lambda x: x["index"])
        if [r["index"] for r in rows] != list(range(len(item["input"]))):
            raise ValueError("embedding index")
        return dict(vectors=[r["embedding"] for r in rows])
    choice = body["choices"][0]
    if kind == "route":
        return evaluate(choice, next(iter(item["commands"]), None))
    if choice["finish_reason"] != "stop":
        return dict(error="truncated")
    content = choice["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        return dict(error="empty")
    if kind == "resume":
        try:
            return dict(output=json.loads(content))
        except ValueError:
            return dict(error="invalid_response")
    return dict(answer=content)


def execute(folder, data, client, model, budget, batch=None):
    if data != build():
        raise ValueError("合成集与预期版本不一致，停止发送")
    jobs = list(plan(data) if batch is None else resume_plan(data, batch))
    if not 0 < len(jobs) == budget <= LIMIT or len({j[:2] for j in jobs}) != budget:
        raise ValueError("本批任务与预算不一致")
    folder.mkdir(parents=True, exist_ok=True)
    manifest = dict(dataset=digest(data), model=model, budget=budget,
                    prompts=digest([SCORE_SYSTEM, SCORE_USER, SYSTEM, USER, ROUTER, FUNCTION]),
                    jobs=[(k,key) for k,key,_ in jobs])
    with (folder / "manifest.json").open("x", encoding="utf8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    rows, ranks = [], None
    docs = {d["id"]: d["text"] for d in data["rag"]["documents"]}
    for n, (kind, key, item) in enumerate(jobs, 1):
        context = ""
        if kind == "answer":
            if ranks is None:
                ranks = rankings(data, rows)
            context = "\n".join(docs[d] for d in ranks[key])
        body = payload(kind, item, model, context)
        receipt = folder / f"call-{n:02}.json"
        row = dict(kind=kind, key=key, model=body["model"], error="unfinished")
        with receipt.open("x", encoding="utf8") as f:
            json.dump(row, f)
        start = monotonic()
        try:
            resp = client.post(EMBED if kind=="embedding" else URL, json=body)
            row["status"] = resp.status_code
            resp.raise_for_status()
            answer = resp.json()
            row.update(tokens=answer["usage"]["total_tokens"], served=answer.get("model"))
            row.pop("error")
            row.update(decode(kind, item, answer))
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            row["error"] = type(exc).__name__
        row["ms"] = round((monotonic()-start)*1000)
        receipt.write_text(json.dumps(row, ensure_ascii=False), encoding="utf8")
        if kind == "resume":
            sid, rep = key.split("-")
            record = dict(row, id=sid, repeat=int(rep), dataset_sha256=manifest["dataset"],
                          version=model+"@"+manifest["prompts"][:12])
            with (folder / "scores.jsonl").open("a", encoding="utf8") as out:
                out.write(json.dumps(record, ensure_ascii=False)+"\n")
        rows.append(row)
        print(n, kind, key, row.get("status"), row.get("error", "ok"), flush=True)
        if row.get("status") != 200 or (kind=="embedding" and row.get("error")):
            raise RuntimeError("请求异常，停止使用剩余额度")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--budget", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--resume-batch", type=int, choices=range(1,11),
                        help="改为仅评测指定简历批次，每批 13 份 × 3 次")
    args = parser.parse_args()
    key, model = config()
    with httpx.Client(timeout=100, trust_env=False, headers={"Authorization":"Bearer "+key}) as client:
        execute(args.out, read(), client, model, args.budget, args.resume_batch)
