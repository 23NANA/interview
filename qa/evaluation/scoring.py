"""按 resume-analysis-system.st 校验评分并汇总配对实验。"""
import re
from statistics import mean, pstdev


LIMITS = {"projectScore": 40, "skillMatchScore": 20, "contentScore": 15,
          "structureScore": 15, "expressionScore": 10}


def score_error(output):
  if not isinstance(output, dict) or not isinstance(output.get("scoreDetail"), dict):
    return "scoreDetail"
  for field, cap in LIMITS.items():
    value = output["scoreDetail"].get(field)
    if type(value) is not int or not 0 <= value <= cap:
      return field
  total = output.get("overallScore")
  if type(total) is not int or not 0 <= total <= 100:
    return "overallScore"


def invalid(output):
  error = score_error(output)
  if error:
    return error
  summary = output.get("summary")
  if not isinstance(summary, str) or not summary.strip():
    return "summary"
  if summary.strip().startswith("分析过程中出现错误"):
    return "fallback"
  if not isinstance(output.get("strengths"), list) or not all(
    isinstance(x, str) for x in output["strengths"]
  ):
    return "strengths"
  if not isinstance(output.get("suggestions"), list):
    return "suggestions"
  for item in output["suggestions"]:
    if not isinstance(item, dict) or not all(
      isinstance(item.get(k), str) and item[k].strip()
      for k in ("issue", "recommendation", "category", "priority")
    ):
      return "suggestions"
    if item["priority"] not in ("高", "中", "低") or item["category"] not in (
      "内容", "格式", "技能", "项目"
    ):
      return "suggestions"
  return None


def number(value):
  return None if value is None else round(value, 3)


def average(values):
  return number(mean(values)) if values else None


def evaluate(dataset, records, repeats=3):
  if repeats < 1:
    raise ValueError("重复次数必须大于零")
  samples = {s["id"]: s for s in dataset["samples"]}
  if not samples or len(samples) != len(dataset["samples"]):
    raise ValueError("样本为空或 ID 重复")
  for s in samples.values():
    lo, hi = s["band"]
    if not 0 <= lo <= s["target"] <= hi <= 100 or not s["issues"]:
      raise ValueError(f"参考标注不合法 {s['id']}")
  versions = {}
  for row in records:
    name, key, i = row["version"], row["id"], row["repeat"]
    if not isinstance(name, str) or not name.strip() or key not in samples:
      raise ValueError("版本为空或样本未知")
    group = versions.setdefault(name, {})
    if type(i) is not int or i not in range(1, repeats + 1) or (key, i) in group:
      raise ValueError(f"重复记录或序号越界 {name}/{key}/{i}")
    group[key, i] = row
  if not versions:
    raise ValueError("没有可评测记录")
  return {name: summarize(samples, dataset["pairs"], group, repeats)
          for name, group in versions.items()}


def summarize(samples, pairs, records, repeats):
  rows, failures, alerts, errors, means = {}, [], [], [], {}
  hits = found = required = malformed = received = 0
  for key, sample in samples.items():
    scores = []
    lo, hi = sample["band"]
    for i in range(1, repeats + 1):
      row = records.get((key, i))
      output = row.get("output") if row else None
      reason = (row.get("error") or invalid(output)) if row else "missing"
      if row and (not row.get("error") or reason == "invalid_response"):
        received += 1
        malformed += bool(reason)
      if reason:
        failures.append(dict(id=key, repeat=i, reason=reason))
        continue
      score = output["overallScore"]
      scores.append(score)
      errors.append(abs(score - sample["target"]))
      hits += lo <= score <= hi
      issues = "\n".join(s["issue"] for s in output["suggestions"])
      for pattern in sample["issues"]:
        required += 1
        found += bool(re.search(pattern, issues, re.I))
      claims = "\n".join([output["summary"]] + output["strengths"])
      matches = [f for f in sample["forbidden"] if f.casefold() in claims.casefold()]
      if matches:
        alerts.append(dict(id=key, repeat=i, phrases=matches))
    if len(scores) == repeats:
      means[key] = mean(scores)
    rows[key] = dict(title=sample["title"], target=sample["target"], band=sample["band"],
                     scores=scores, mean=average(scores),
                     deviation=number(pstdev(scores)) if len(scores) >= 2 else None,
                     bias=number(mean(scores) - sample["target"]) if scores else None)

  checks = []
  for pair in pairs:
    a, b = pair["base"], pair["variant"]
    if a not in samples or b not in samples:
      raise ValueError("对照组引用了未知样本")
    diff = passed = None
    if a in means and b in means:
      diff = means[b] - means[a]
      limit = pair["threshold"]
      passed = {"increase": diff >= limit, "decrease": diff <= -limit,
                "stable": abs(diff) <= limit}[pair["rule"]]
    checks.append(dict(pair, diff=number(diff), passed=passed))
  deviations = [rows[k]["deviation"] for k in means if rows[k]["deviation"] is not None]
  return dict(planned=len(samples) * repeats, valid=len(errors), hits=hits, mae=average(errors),
              malformed=malformed, received=received,
              std=average(deviations), complete=len(means), issues_found=found,
              issues_total=required, failures=failures, alerts=alerts, samples=rows, pairs=checks)
