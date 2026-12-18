import pytest

from qa.rag.__main__ import DATA
from qa.rag.metrics import measure, summarize
from qa.rag.provider import embed, extract


def test_gold_context_and_split():
  cases = DATA["cases"]
  assert len({c[0] for c in cases}) == 20
  assert [sum(len(c[1]) == n for c in cases) for n in (1, 2, 0)] == [12, 4, 4]
  assert DATA["holdout"] == [11, 12, 16, 20]
  for case in cases:
    q, docs, facts = case
    context = " ".join(DATA["documents"][d][1] for d in docs)
    assert facts and measure(case, docs, context, extract(context, q), 3)["correct"]


def test_embedding_stability():
  assert len(embed("Atlas quota")) == 1024
  assert embed("Atlas quota") == embed("quota atlas")
  assert embed("Atlas quota") != embed("Cedar region")


def test_partial_retrieval():
  case = DATA["cases"][12]
  r = measure(case, ["DOC03", "DOC01"], "Atlas quota: 80GB.", "80GB", 3)
  assert r["recall"] == r["rr"] == .5 and r["precision"] == 1 / 3
  assert not r["correct"] and not r["unsupported"]
  with pytest.raises(ValueError):
    measure(case, case[1], "", "", 1)


def test_unknown_excluded_and_hallucination_flagged():
  miss = measure(DATA["cases"][0], [], "", "14days", 1)
  unknown = measure(DATA["cases"][-1], [], "", "没有找到相关信息", 1)
  stats = summarize([dict(r, ms=1) for r in [miss, unknown]])
  assert stats["recall"] == 0 and stats["answerable"] == 1
  assert stats["unsupported"] == stats["refusals"] == 1
  assert not measure(DATA["cases"][-1], [], "", "没有找到相关信息 80GB", 1)["correct"]
