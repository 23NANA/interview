"""从项目根目录执行 python qa/run_report.py，默认只跑离线验证。"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4


ROOT = Path(__file__).resolve().parent


def main():
  parser = argparse.ArgumentParser(description="执行 pytest 并生成独立 Allure HTML")
  modes = parser.add_mutually_exclusive_group()
  modes.add_argument("--day9", action="store_true", help="隔离 Docker 模型故障与重试")
  modes.add_argument("--live", action="store_true", help="仅执行真实接口用例")
  modes.add_argument("--uploads", action="store_true", help="只运行真实上传专项")
  modes.add_argument("--day8", action="store_true", help="本机 Docker 业务链路，固定模型响应")
  parser.add_argument("--env", choices=("dev", "test"), default="test")
  parser.add_argument("--data-seed", default=uuid4().hex)
  parser.add_argument("--gate", action="store_true", help="输出 JUnit 并严格检查 CI 覆盖")
  args = parser.parse_args()
  if args.gate and (args.live or args.uploads):
    parser.error("CI 仅允许离线、Day 8 或 Day 9 隔离环境")
  if args.uploads:
    if not all(os.getenv(key) for key in ("QA_ACCOUNT", "QA_PASSWORD")):
      parser.error("上传专项需要设置 QA_ACCOUNT 和 QA_PASSWORD")
    args.live = True
  cli = shutil.which("allure.cmd") or shutil.which("allure")
  if not cli:
    parser.error("未找到 Allure CLI，请检查 PATH")
  mode = "upload" if args.uploads else ("live" if args.live else "offline")
  if args.day8:
    mode = "day8"
    args.live = True
  if args.day9:
    mode = "day9"
    args.live = True
  run = ROOT / "reports" / f"{mode}-{datetime.now():%Y%m%d-%H%M%S-%f}"
  results = run / "results"
  results.mkdir(parents=True)
  env = os.environ.copy()
  plugins = ROOT / ".venv" / "plugins"
  if plugins.is_dir():
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(plugins), env.get("PYTHONPATH")]))
  env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
  if not args.live:
    env.setdefault("QA_SCORE_JSONL", str(ROOT / "example.jsonl"))
  cmd = [
    sys.executable, "-m", "pytest", "qa", "-p", "allure_pytest.plugin",
    "-m", mode if args.live else "not live", "--env", args.env,
    "--data-seed", args.data_seed, "--alluredir", str(results),
    "--allure-no-capture", "--tb=short", "-q",
  ]
  if args.uploads:
    cmd.append("--uploads")
  if args.day8:
    cmd.append("--day8")
  if args.day9:
    cmd.append("--day9")
  if args.gate:
    cmd.extend(["--junitxml", str(run / "junit.xml")])
    env.pop("PYTEST_ADDOPTS", None)
  status = subprocess.run(cmd, cwd=ROOT.parent, env=env).returncode
  if not any(results.glob("*-result.json")):
    return status or 1
  (results / "environment.properties").write_text(
    f"Mode={mode}\nEnvironment={args.env}\nPython={platform.python_version()}\n"
    f"Seed={args.data_seed}\n", encoding="utf-8"
  )
  html = run / "html"
  subprocess.run([cli, "generate", str(results), "--single-file", "-o", str(html)], check=True)
  print(html / "index.html")
  if args.gate:
    if __package__:
      from .ci_gate import check
    else:
      from ci_gate import check
    if not check(run, mode):
      return status or 1
  return status


if __name__ == "__main__":
  sys.exit(main())
