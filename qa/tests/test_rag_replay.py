"""Offline checks for paired retrieval and cached embedding replay."""
import json
import pytest

from qa.expanded.compare_rag import compare, inputs
from qa.expanded.dataset import read, digest, FOLDER
from qa.expanded.live import plan
from qa.expanded.metrics import retrieval
from qa.rag import provider


def test_frozen_cross_document_inputs():
    data = read()
    path = FOLDER.parents[2] / "app/src/test/resources/cross-document.json"
    fixture = json.loads(path.read_text(encoding="utf8"))
    assert fixture["dataset"] == digest(data)
    assert fixture["documents"] == {d["id"]:d["text"] for d in data["rag"]["documents"]}
    cases = {q["id"]:q for q in data["rag"]["cases"] if q["kind"]=="cross"}
    assert {r["id"] for r in fixture["cases"]} == set(cases)
    for row in fixture["cases"]:
        q = cases[row["id"]]
        assert (row["question"],row["expected"]) == (q["question"],q["expected"])
        assert len(set(row["candidates"])) == 9
        assert set(row["candidates"]) <= set(fixture["documents"])


def test_cross_document_gate():
    rag = {"documents": [{"id": key} for key in "ABCDE"],
           "cases": [{"id":"q1", "kind":"cross", "expected":["A","B"]},
                     {"id":"q2", "kind":"single", "expected":["E"]},
                     {"id":"q3", "kind":"unknown", "expected":[]}]}
    baseline = dict(q1=list("ACD"), q2=list("EAB"), q3=list("BCA"))
    before = retrieval(rag, baseline)

    def diff(**changes):
        return compare(rag,before,retrieval(rag,dict(baseline, **changes)))

    assert not diff()["passed"]
    assert diff(q1=list("BAC"))["passed"]
    assert not diff(q1=list("BAC"),q2=list("CDE"))["passed"]
    assert diff(q1=list("BAC"),q2=list("ABC"))["regressions"] == ["q2"]
    assert diff(q1=list("BAC"),q3=list("CBA"))["unrelated_changes"] == ["q3"]


def test_replay_embeddings_are_exact(monkeypatch):
    data = read()
    batches = [dict(vectors=[[float(n)]*1024 for _ in job["input"]])
               for n,(kind,_,job) in enumerate(plan(data)) if kind=="embedding"]
    cache = inputs(data,batches)
    monkeypatch.setattr(provider,"REPLAY",cache)
    assert provider.embed(data["rag"]["documents"][0]["text"]+"\n") == [0.]*1024
    assert provider.embed(data["rag"]["cases"][0]["question"]) == [3.]*1024
    with pytest.raises(KeyError):
        provider.embed("not in the benchmark")
    with pytest.raises(ValueError):
        inputs(data,batches[:-1])
    batches[0]["vectors"].pop()
    with pytest.raises(ValueError):
        inputs(data,batches)
