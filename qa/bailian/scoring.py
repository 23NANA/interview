"""对 Day 10 的十份合成简历做限量真实采样。"""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import httpx

from ..evaluation.runner import QA, collect, dataset, fingerprint
from ..evaluation.scoring import evaluate
from ..evaluation.report import render
from ..quality.runner import config, URL


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument("--live", action="store_true", required=True)
  parser.parse_args()
  key, model = config()
  os.environ.update(QA_EVAL_KEY=key, QA_EVAL_URL=URL)
  data = dataset()
  if len(data["samples"]) != 10:
    raise ValueError("仅支持原有十份合成简历")
  folder = QA / "reports" / datetime.now().strftime("day10-live-%Y%m%d-%H%M%S-%f")
  folder.mkdir(parents=True)
  print(folder, flush=True)
  rows = []
  digest = fingerprint()
  with httpx.Client(timeout=120, trust_env=False) as c, ThreadPoolExecutor(3) as pool:
    def run(sample):
      return list(collect(c, [sample], 3, model, 3, bailian=True))

    jobs = [pool.submit(run, s) for s in data["samples"]]
    with (folder / "outputs.jsonl").open("w", encoding="utf8") as f:
      for job in as_completed(jobs):
        for row in job.result():
          row["dataset_sha256"] = digest
          f.write(json.dumps(row, ensure_ascii=False) + "\n")
          rows.append(row)
          print(row["id"], row["repeat"], row.get("status"), row.get("error"), flush=True)
        f.flush()
  scores = evaluate(data, rows, 3)
  label = "百炼直连 · 合成简历 · 每份计划三次"
  payload = dict(source=label, dataset_sha256=digest, repeats=3, metrics=scores,
                 tokens=sum(r.get("usage", {}).get("total_tokens", 0) for r in rows))
  (folder / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                       encoding="utf8")
  (folder / "index.html").write_text(render(scores, label), encoding="utf8")
  print("tokens", payload["tokens"])
  if len(rows) != 30 or any(s["failures"] for s in scores.values()):
    raise SystemExit(1)


if __name__ == "__main__":
  main()
