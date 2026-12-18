"""对照相同题集、样本和参数的本地实验记录，无需调用百炼。"""
import argparse
import json
from pathlib import Path
from html import escape

from ..evaluation.report import table
from .report import usage


def load(folder, filename="result.json"):
  return json.loads((folder / filename).read_text(encoding="utf8"))


def main():
  parser = argparse.ArgumentParser()
  for name in ("mock", "before", "after", "integration"):
    parser.add_argument(name, type=Path)
  parser.add_argument("agents", nargs="+", type=Path)
  args = parser.parse_args()
  folders = [args.mock, args.before, args.after, args.integration, *args.agents]
  if len(set(f.resolve() for f in folders)) != len(folders):
    parser.error("请勿重复计算同一报告")
  live = load(args.integration)
  mock = load(args.mock)["3"]
  rag = live["rag"]
  def cases(data):
    return [(r["question"], r["expected"], r["facts"]) for r in data["rows"]]
  if cases(mock) != cases(rag) or len(rag["rows"]) != 20:
    parser.error("RAG 基准不一致")
  calls = []
  scores = []
  pairs = []
  for label, folder in [("原提示", args.before), ("分类约束", args.after)]:
    meta = load(folder, "metrics.json")
    m, = meta["metrics"].values()
    rows = [json.loads(x) for x in (folder / "outputs.jsonl").read_text(encoding="utf8").splitlines()]
    pairs.append(sorted((r["dataset_sha256"], r["id"], r["repeat"], r.get("served_model"),
                         json.dumps(r["parameters"], sort_keys=True)) for r in rows))
    scores.append([label, len(rows), sum(r.get("status")==200 for r in rows), m["valid"],
                   m["hits"], m["mae"], m["complete"], m["std"], len(m["failures"])])
    calls.extend(dict(model=r.get("served_model", r["version"]), phase=label,
                      tokens=r.get("usage", {})) for r in rows)
  if pairs[0] != pairs[1] or len(set(pairs[0])) != 30:
    parser.error("评分样本或参数不匹配")
  html = """<!doctype html><html lang="zh"><meta charset=utf-8><title>百炼实测对照</title>
<style>body{font:16px/1.65 system-ui;max-width:1100px;margin:4% auto;color:#14324b;padding:1rem}
th{background:#164756;color:white}td,th{padding:.5rem;border-bottom:1px solid #dde}
tr:nth-child(even){background:#f0f7f9}table{width:100%;border-collapse:collapse}div{overflow:auto}
a{color:#006968}</style><h1>百炼实测对照</h1>
<p>仅含合成资料。工程检查、输出契约与语义质量分别统计。点击文末各批次查看明细。</p>"""
  html += "<h2>一份 PDF 的真实评分链路</h2>"
  html += table("检查 结果", [("链路", live["checks"]["resume"])] +
                [(k,live["resume"].get(k)) for k in ("states","analysis","postgres","minio","redis")])
  html += "<h2>10 份简历各采样 3 次</h2>"
  html += table("模板 请求 HTTP成功 契约有效 区间命中 MAE 完整三次样本 标准差 失败记录", scores)
  html += "<p>原提示出现“表达”“结构”等越界类别。MAE 仅统计有效输出，两组分母可能不同。契约有效不能证明建议中的经历或数字真实。</p>"
  s = mock["stats"]
  html += "<h2>知识库 · 同题 Top-3</h2>"
  html += table("来源 宏召回 可答命中/16 拒答信号/4", [
    ["Day 15 替身", s["recall"], s["correct"], s["refusals"]],
    ["百炼向量与生成", rag["recall"],rag["facts"],rag["refusals"]]])
  html += "<p>两轮检索和生成均有变化，替身采用预设响应。实测按事实词与拒答信号检查，未做人审。</p>"
  html += table("未命中问题 期望文档 实际文档 回答", [
      [r[k] for k in ("question","expected","docs","answer")] for r in rag["rows"] if not r["hit"]])
  html += "<h2>Agent · 按执行顺序保留失败批次</h2>"
  trials = []
  for i, batch in enumerate([live, *map(load,args.agents)],1):
    events = [e for e in batch["calls"] if e["phase"]=="agent"]
    trials.append([i,batch["checks"]["agent"],len(events),events[0].get("tool") if events else None,
                   sum(bool(e.get("skill_body")) for e in events),
                   events[-1].get("tool_choice") if events else None,
                   events[-1].get("answer") if events else None])
    for e in batch["calls"]:
      if e["phase"]=="agent":
        e["phase"] += str(i)
      calls.append(e)
  html += table("批次 结果 请求 首次函数 技能正文回传次数 末轮tool_choice 最终输出",trials)
  html += "<p>受控单技能测试在第二轮禁用工具。结果只适用于对应配置，不能推断自主终止率。</p>"
  totals = usage(calls)
  html += "<h2>报告批次用量 · 含失败回合</h2>" + table("阶段 模型 请求 输入 输出 总Token",totals)
  html += f"<p>合计 {len(calls)} 次请求，{sum(r[-1] for r in totals):,} Token。未计探活和历史替身批次。费用以控制台账单为准。</p>"
  for f in folders:
    name = escape(f.name)
    html += f'<p><a href="../{name}/index.html">{name}</a></p>'
  path = args.integration / "comparison.html"
  path.write_text(html, encoding="utf8")
  print(path, scores, totals)


if __name__ == "__main__":
  main()
