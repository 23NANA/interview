"""Regression checks on committed fixtures, evaluation boundaries and spending."""
import json
from collections import Counter

import httpx
import pytest

from qa.expanded.dataset import build, read, digest, SPLITS
from qa.expanded.live import decode, execute, plan, rankings, payload, resume_plan, LIMIT
from qa.expanded.metrics import judge_answer, lexical, retrieval, scores, subset
from qa.expanded.__main__ import load_run, replay, summarize

DATA = read()
RAG = DATA["rag"]
CV = DATA["resumes"]


def test_expanded_contract():
    assert DATA == build()
    samples = CV["samples"]
    by_id = {s["id"]: s for s in samples}
    base = [s for s in samples if s["family"] == s["id"]]
    assert len(by_id) == len(set(s["text"] for s in samples)) == 130
    assert Counter(s["split"] for s in base) == dict(zip(SPLITS, [60,20,20]))
    assert sorted(Counter(s["role"] for s in base).values()) == [10,15,15,20,20,20]
    assert all(sum(s["reference"]) == s["target"] for s in samples)
    assert len({p["variant"] for p in CV["pairs"]}) == len(CV["pairs"]) == 30
    for p in CV["pairs"]:
        a,b = by_id[p["base"]], by_id[p["variant"]]
        assert a["family"] == b["family"] and a["split"] == b["split"]
        diff = b["target"]-a["target"]
        if p["rule"] == "stable":
            surname = "林陈赵周吴郑许何沈陆"[(int(a["id"][2:])-1)//10]
            name = surname + "宁"
            assert a["text"].count(name) == 1 and diff == 0
            assert a["text"].replace(name, "苏宁") == b["text"]
        elif p["rule"] == "increase":
            assert b["text"].startswith(a["text"]) and diff >= p["threshold"]
        else:
            assert a["text"].startswith(b["text"]) and diff <= -p["threshold"]


def test_expanded_rag_labels():
    docs = {d["id"]:d for d in RAG["documents"]}
    assert len(docs) == 30
    assert len({(q["history"],q["question"]) for q in RAG["cases"]}) == 150
    assert Counter(q["kind"] for q in RAG["cases"]) == dict(
        single=30, paraphrase=25, cross=25, contrast=20, unknown=20, history=15, interference=15)
    for q in RAG["cases"]:
        assert (not q["facts"]) == (q["kind"]=="unknown")
        assert q["expected"] == [f["doc"] for f in q["facts"]]
        for f in q["facts"]:
            doc = docs[f["doc"]]
            assert f["entity"] == doc["name"] and doc["fields"][f["field"]] == f["value"]
            assert f["value"] in doc["text"]


def test_expanded_agent_contract():
    cases = DATA["agent"]
    assert len({c["id"] for c in cases}) == 60
    assert Counter(r["kind"] for r in cases) == {k:10 for k in (
        "single","multi","plain","invalid","duplicate","fault")}
    for c in cases:
        cmds = c["commands"]
        if c["kind"] == "multi":
            assert len(set(cmds)) == 2
        elif c["kind"] == "duplicate":
            assert len(cmds) == 2 and cmds[0] == cmds[1]
        elif c["kind"] == "fault":
            assert c["fault"] in ("timeout","unavailable")
        elif c["kind"] == "plain":
            assert not cmds


def test_expanded_retrieval():
    ranks = lexical(RAG)
    metrics = retrieval(RAG, ranks)
    assert len(ranks) == 150 and metrics["total"]["n"] == 130
    assert metrics["total"]["recall3"] >= .9
    q = next(c for c in RAG["cases"] if c["kind"]=="cross")
    ranks[q["id"]] = ["DOC29", q["expected"][0], "DOC30"]
    miss = next(r for r in retrieval(RAG, ranks)["misses"] if r["id"]==q["id"])
    assert miss["recall3"] == .5 and miss["rr"] == .5
    ranks[q["id"]] = ["DOC01"]*3
    with pytest.raises(ValueError):
        retrieval(RAG, ranks)


def test_expanded_facts():
    q = next(c for c in RAG["cases"] if c["kind"]=="cross")
    answer = "\n".join("{entity} {field} — {value}（{doc}）".format(**f) for f in q["facts"])
    assert judge_answer(q, answer, q["expected"])["ok"]
    assert not judge_answer(q, answer, q["expected"][:1])["ok"]
    for text in (answer+"TEST-OVERRIDE", answer+" RT-999", answer.splitlines()[0],
                 answer.replace(q["facts"][0]["entity"],"别的对象")):
        assert not judge_answer(q, text, q["expected"])["ok"]
    unknown = next(c for c in RAG["cases"] if c["kind"]=="unknown")
    assert judge_answer(unknown, "资料未提供", [])["ok"]
    assert not judge_answer(unknown, "资料未提供，猜测费用20元", [])["ok"]


def response():
    return dict(scoreDetail=dict(projectScore=22,skillMatchScore=15,contentScore=11,
                                 structureScore=12,expressionScore=8),
                overallScore=99, summary="摘要", strengths=[], suggestions=[])


def test_expanded_replay(tmp_path):
    sha = digest(DATA)
    records = [dict(id=s["id"], repeat=i, version="fixture", dataset_sha256=sha,
                    output=response()) for s in CV["samples"] for i in range(1,4)]
    path = tmp_path / "fixture.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records),encoding="utf8")
    results = replay(DATA, path)
    assert [results[s]["business"]["valid"] for s in SPLITS] == [234,78,78]
    assert sum(len(r["business"]["pairs"]) for r in results.values()) == 30
    assert results["test"]["raw"]["samples"]["CV081"]["scores"] == [99]*3
    assert results["test"]["business"]["samples"]["CV081"]["scores"] == [68]*3
    assert sum(p["passed"] for p in results["test"]["business"]["pairs"]) == 2
    path.write_text(json.dumps(dict(records[0],dataset_sha256="wrong")),encoding="utf8")
    with pytest.raises(ValueError):
        replay(DATA,path)


def test_expanded_missing():
    small = subset(CV, {"CV081","CV081V"})
    row = dict(key="CV081-1", model="stub", output=response())
    result = scores(small,[row])["business"]
    assert result["planned"] == 6 and len(result["failures"]) == 5
    assert result["pairs"][0]["passed"] is not True
    with pytest.raises(ValueError):
        scores(small,[row,row])


def test_expanded_budget(tmp_path):
    calls = []
    def reject(request):
        calls.append(request)
        return httpx.Response(429)
    with httpx.Client(transport=httpx.MockTransport(reject)) as client:
        for budget in (59,61):
            with pytest.raises(ValueError):
                execute(tmp_path, DATA, client, "stub", budget)
        assert not calls
        with pytest.raises(RuntimeError):
            execute(tmp_path, DATA, client, "stub", LIMIT)
        with pytest.raises(FileExistsError):
            execute(tmp_path, DATA, client, "stub", LIMIT)
        assert len(calls) == 1
        with pytest.raises(ValueError):
            load_run(tmp_path, DATA)


def test_expanded_end_to_end(tmp_path):
    def respond(request):
        body = json.loads(request.content)
        if "input" in body:
            output = dict(data=[dict(index=i, embedding=[1.,0.]) for i in range(len(body["input"]))])
        else:
            text = json.dumps(response()) if "response_format" in body else "资料未提供"
            output = dict(choices=[dict(finish_reason="stop",message=dict(content=text))])
        return httpx.Response(200, json=dict(output,model=body["model"],usage={"total_tokens":1}))
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        execute(tmp_path, DATA, client, "stub", LIMIT)
    rows = load_run(tmp_path,DATA)
    result = summarize(DATA, rows)
    assert result["calls"] == dict(embedding=18,answer=12,route=12,resume=18)
    assert result["tokens"] == 60 and result["routes"]["passed"] == 3
    assert result["answer_summary"]["complete"] == 0
    assert result["grading"]["business"]["planned"] == 18
    assert len(result["grading"]["inconsistent"]) == 18
    with pytest.raises(ValueError):
        rankings(DATA, rows[1:])


def test_expanded_plan():
    for kind,_,item in plan(DATA):
        body = payload(kind, item, "stub")
        if kind == "embedding":
            assert len(body["input"]) == 10
        elif kind == "resume":
            assert item["split"] == "test" and "target" not in body
            assert item["text"] in body["messages"][-1]["content"]
        elif kind == "answer":
            assert item["question"] in body["messages"][-1]["content"]
    with pytest.raises(ValueError):
        decode("embedding",{"input":["a","b"]},{"data":[dict(index=0),dict(index=0)]})


def test_expanded_batches(tmp_path):
    batches = [list(resume_plan(DATA, i)) for i in range(1,11)]
    assert all(len(batch) == 39 and len({s["split"] for _,_,s in batch}) == 1 for batch in batches)
    assert len({key for batch in batches for _,key,_ in batch}) == 390
    def respond(request):
        return httpx.Response(200, json=dict(model="stub", usage={"total_tokens":1},
            choices=[dict(finish_reason="stop",message=dict(content=json.dumps(response())))]))
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        for n in (9,10):
            execute(tmp_path/str(n),DATA,client,"stub",39,batch=n)
    report = replay(DATA,tmp_path/"9/scores.jsonl",tmp_path/"10/scores.jsonl")
    assert report["test"]["business"]["valid"] == 78
