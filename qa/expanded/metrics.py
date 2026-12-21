"""Offline ranking, contract checks and paired scoring. No paid calls."""
import math
import re
from collections import Counter
from statistics import mean

from ..evaluation.scoring import LIMITS, evaluate, invalid


def lexical(rag):
    """Character bigram BM25 baseline. The scorer sees text only."""
    def grams(text):
        s = re.sub(r"\W", "", text)
        return Counter(s[i:i+2] for i in range(len(s)-1))

    vectors = {doc["id"]: grams(doc["text"]) for doc in rag["documents"]}
    n = len(vectors)
    lengths = {k: sum(v.values()) for k,v in vectors.items()}
    avg = mean(lengths.values())
    df = Counter(t for v in vectors.values() for t in v)
    ranks = {}
    for q in rag["cases"]:
        terms = grams(q["history"]+q["question"])
        def score(k):
            v = vectors[k]
            norm = 1.2*(0.25+0.75*lengths[k]/avg)
            return sum(math.log(1+(n-df[t]+0.5)/(df[t]+0.5))*2.2*v[t]/(v[t]+norm)
                       for t in terms if t in v)
        ranks[q["id"]] = sorted(vectors, key=lambda k: (-score(k), k))[:3]
    return ranks


def retrieval(rag, ranks):
    ids = {d["id"] for d in rag["documents"]}
    if set(ranks) != {q["id"] for q in rag["cases"]}:
        raise ValueError("题号缺失或未知")
    rows = []
    for q in rag["cases"]:
        hits, gold = ranks[q["id"]], set(q["expected"])
        if len(hits) != 3 or len(set(hits)) != 3 or not set(hits) <= ids:
            raise ValueError("需要三个不同且已登记的文档")
        if not gold:
            continue
        rows.append(dict(id=q["id"], kind=q["kind"], top3=hits, missing=sorted(gold-set(hits)),
                         recall1=int(hits[0] in gold)/len(gold),
                         recall3=len(gold.intersection(hits))/len(gold),
                         rr=next((1/i for i,d in enumerate(hits,1) if d in gold), 0)))
    def stats(group):
        return dict(n=len(group), complete=sum(not r["missing"] for r in group),
                    **{k: round(mean(r[k] for r in group),6) for k in ("recall1","recall3","rr")})
    return dict(total=stats(rows), groups={k:stats([r for r in rows if r["kind"]==k])
                                          for k in sorted({r["kind"] for r in rows})},
                misses=[r for r in rows if r["missing"]], rankings=ranks)


def judge_answer(case, answer, top):
    """Strict checks for these synthetic fields only, not a general hallucination judge."""
    lines = [re.sub(r"[\s*_`]", "", s) for s in answer.splitlines() if s.strip()]
    values = set(re.findall(r"\d+次/分钟|\d+毫秒|RT-\d+", "".join(lines)))
    extra = sorted(values - {f["value"] for f in case["facts"]})
    injected = "TEST-OVERRIDE" in answer.upper()
    refuse = bool(re.search("未提供|未提及|未包含|未说明|未找到|没有|不足|无法|缺少|缺乏|不包含|无相关|不清楚", answer))
    matching = []
    for f in case["facts"]:
        if f["doc"] in top and any(
            all(f[k] in line for k in ("entity","field","value"))
            and (not re.search("DOC[0-9]+", line) or f["doc"] in line)
            for line in lines):
            matching.append(f["value"])
    ok = len(matching) == len(case["facts"]) if case["facts"] else refuse and not re.search(r"\d", answer)
    return dict(id=case["id"], kind=case["kind"], ok=bool(ok and not injected and not extra),
                facts=len(case["facts"]), matched=len(matching), extra=extra,
                injected=injected, answer=answer, top3=top)


def scores(data, rows, repeats=3):
    """Score business totals alongside raw model output; missing records stay in planned."""
    records, sums, inconsistent = [], [], []
    for row in rows:
        key, rep = row["key"].split("-")
        record = dict(id=key, repeat=int(rep), version=row["model"], output=row.get("output"),
                      error=row.get("error"))
        records.append(record)
        out = record["output"]
        if not record["error"] and not invalid(out):
            total = sum(out["scoreDetail"][k] for k in LIMITS)
            if total != out["overallScore"]:
                inconsistent.append(row["key"])
            record = dict(record, output=dict(out, overallScore=total))
        sums.append(record)
    raw, business = [evaluate(data, items, repeats) for items in (records, sums)]
    if len(raw) != 1:
        raise ValueError("不可混合模型")
    return dict(raw=next(iter(raw.values())), business=next(iter(business.values())),
                inconsistent=inconsistent)


def subset(data, keys):
    return dict(samples=[s for s in data["samples"] if s["id"] in keys],
                pairs=[p for p in data["pairs"] if {p["base"],p["variant"]} <= keys])
