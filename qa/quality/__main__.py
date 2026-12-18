import argparse
import json
from datetime import datetime

import httpx

from .runner import ROOT, config, execute


def main():
  parser = argparse.ArgumentParser()
  parser.add_argument("--live", action="store_true", required=True, help="最多36次真实付费请求")
  parser.add_argument("--reuse", help="复用本地 Day 16 报告中的回答，只请求12次裁判")
  args = parser.parse_args()
  source = ROOT / "qa/reports" / args.reuse if args.reuse else None
  if source and (source.name != args.reuse or not source.name.startswith("day16-")):
    parser.error("请指定 Day 16 报告目录名")
  key, model = config()
  folder = ROOT / "qa/reports" / datetime.now().strftime("day16-%Y%m%d-%H%M%S-%f")
  folder.mkdir(parents=True)
  print(folder, model, flush=True)
  run = dict(model=model, rows=[], calls=[], temperature=0, status="incomplete")

  def save():
    (folder / "result.json").write_text(json.dumps(run, indent=2, ensure_ascii=False),
                                        encoding="utf8")

  try:
    with httpx.Client(headers={"Authorization": "Bearer " + key},
                      trust_env=False, timeout=45) as client:
      execute(client, run, save, source)
  finally:
    save()
  from .report import finish
  finish(folder, run)


if __name__ == "__main__":
  main()
