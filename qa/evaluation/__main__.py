import argparse
import json
from datetime import datetime
from pathlib import Path

import httpx

from ..fixtures.score_replay import replay
from .report import render
from .runner import QA, collect, dataset, fingerprint, read_records
from .scoring import evaluate


def main():
  parser = argparse.ArgumentParser(description="Day 10 简历评分评测")
  source = parser.add_mutually_exclusive_group()
  source.add_argument("--input", nargs="+", type=Path)
  source.add_argument("--model")
  parser.add_argument("--max-calls", type=int, default=0)
  parser.add_argument("--repeats", type=int, default=3)
  args = parser.parse_args()
  if args.repeats < 3 or (not args.input and not args.model and args.repeats != 3):
    parser.error("每份至少重复 3 次，内置演示固定 3 次")
  data = dataset()
  digest = fingerprint()
  dest = QA / "reports" / datetime.now().strftime("day10-%Y%m%d-%H%M%S-%f")
  dest.mkdir(parents=True)
  records = []
  if args.input:
    label = "文件回放 · 来源由提供者确认"
    records = list(read_records(args.input))
  else:
    label = "模型直连 · 合成简历" if args.model else "离线演示 · 全部响应均为人工构造"
    with httpx.Client(timeout=60, trust_env=False) as client:
      rows = collect(client, data["samples"], args.repeats, args.model,
                     args.max_calls) if args.model else replay()
      with (dest / "outputs.jsonl").open("w", encoding="utf-8") as stream:
        for row in rows:
          row["dataset_sha256"] = digest
          stream.write(json.dumps(row, ensure_ascii=False) + "\n")
          stream.flush()
          records.append(row)
  metrics = evaluate(data, records, args.repeats)
  payload = dict(source=label, dataset_sha256=digest, repeats=args.repeats, metrics=metrics)
  (dest / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
  report = dest / "index.html"
  report.write_text(render(metrics, label), encoding="utf-8")
  print(report)
  for name, stats in metrics.items():
    print(name, stats["valid"], "/", stats["planned"], "MAE", stats["mae"])
  if args.model and any(s["failures"] for s in metrics.values()):
    raise SystemExit(1)


if __name__ == "__main__":
  main()
