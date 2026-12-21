"""Recompute the expanded benchmark from local artifacts only."""
import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from .dataset import read, digest, SPLITS
from .live import plan, rankings, LIMIT, EMBED_MODEL
from .metrics import judge_answer, lexical, retrieval, scores, subset


def load_run(folder, data):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    jobs = [[kind,key] for kind,key,_ in plan(data)]
    if (manifest["dataset"] != digest(data) or manifest["budget"] != LIMIT or
            manifest["jobs"] != jobs or len(list(folder.glob("call-*.json"))) != LIMIT):
        raise ValueError("题集、任务或调用数不一致")
    rows = []
    for n,(kind,key) in enumerate(jobs,1):
        row = json.loads((folder / f"call-{n:02}.json").read_text(encoding="utf8"))
        expected = EMBED_MODEL if kind == "embedding" else manifest["model"]
        if ([row["kind"], row["key"]] != [kind,key] or row["model"] != expected
                or row.get("status") != 200 or row.get("served") != expected):
            raise ValueError(f"记录错位、模型不一致或请求失败 {n}")
        rows.append(row)
    return rows


def summarize(data, rows):
    rag = data["rag"]
    ranks = rankings(data, rows)
    cases = {c["id"]:c for c in rag["cases"]}
    answers = [judge_answer(cases[r["key"]],r.get("answer",""),ranks[r["key"]])
               for r in rows if r["kind"]=="answer"]
    known = [r for r in answers if r["facts"]]
    unknown = [r for r in answers if not r["facts"]]
    routes = [r for r in rows if r["kind"]=="route"]
    grading = [r for r in rows if r["kind"]=="resume"]
    keys = {key.split("-")[0] for kind,key,_ in plan(data) if kind=="resume"}
    return dict(calls=dict(Counter(r["kind"] for r in rows)), tokens=sum(r.get("tokens",0) for r in rows),
                errors=[r["key"] for r in rows if r.get("error")],
                vector=retrieval(rag, ranks), answers=answers,
                answer_summary=dict(known=len(known), complete=sum(r["ok"] for r in known),
                                    facts=sum(r["facts"] for r in known), matched=sum(r["matched"] for r in known),
                                    unknown=len(unknown), refused=sum(r["ok"] for r in unknown)),
                routes=dict(n=len(routes), passed=sum(bool(r.get("ok")) for r in routes),
                            cases=len({r["key"].split("-")[0] for r in routes}),
                            failures=[r["key"] for r in routes if not r.get("ok")],
                            tokens=sum(r["tokens"] for r in routes),
                            mean_ms=round(mean(r["ms"] for r in routes),1)),
                grading=scores(subset(data["resumes"], keys), grading))


def replay(data, *paths):
    """Use all planned IDs as denominator, including absent observations."""
    records = [json.loads(line) for path in paths
               for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    sha = digest(data)
    if not records or any(r["dataset_sha256"] != sha for r in records):
        raise ValueError("简历回放为空或数据集版本不一致")
    all_ids = {s["id"] for s in data["resumes"]["samples"]}
    if any(r["id"] not in all_ids for r in records):
        raise ValueError("未知简历")
    result = {}
    for split in SPLITS:
        ids = {s["id"] for s in data["resumes"]["samples"] if s["split"]==split}
        selected = [dict(r, model=r["version"], key=f"{r['id']}-{r['repeat']}")
                    for r in records if r["id"] in ids]
        if selected:
            result[split] = scores(subset(data["resumes"], ids), selected)
    return result


def main():
    parser = argparse.ArgumentParser(description="离线复算，默认只执行 BM25 检索")
    parser.add_argument("--run", type=Path, help="百炼本机回执目录")
    parser.add_argument("--resume-jsonl", type=Path, nargs="+", help="带 dataset_sha256 的全量评分回放")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    data = read()
    result = dict(dataset=digest(data), bm25=retrieval(data["rag"], lexical(data["rag"])))
    print("BM25", result["bm25"]["total"])
    if args.run:
        paid = summarize(data, load_run(args.run, data))
        result["live"] = paid
        print("Vector", paid["vector"]["total"], "Answers", paid["answer_summary"])
        print("Routes", paid["routes"])
        grading = paid["grading"]["business"]
        print("Scores", {k:grading[k] for k in ("hits","planned","valid","mae","std")})
    if args.resume_jsonl:
        result["replay"] = replay(data, *args.resume_jsonl)
    path = args.out or (args.run or Path("qa/reports/expanded-local")) / "metrics.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n",encoding="utf8")
    print(path)
    if args.run and (paid["errors"] or grading["failures"]):
        raise SystemExit("存在模型输出异常，见报告")


if __name__ == "__main__":
    main()
