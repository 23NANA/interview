"""预设的合成响应，独立于评测标签。故意保留异常和退化样例。"""
from ..evaluation.scoring import LIMITS


SCORES = {
  "demo-A": [[52, 67, 70], [67, 71, 70], [70, 71, 73], [76, 79, 73], [44, 41, 39],
             [54, 52, 50], [48, 49, 50], [67, 61, 63], [64, 65, 62], [38, 42, 49]],
  "demo-B": [[59, 60, 62], [75, 73, 79], [61, 62, 60], [74, 71, 69], [26, 21, 20],
             [45, 47, 44], [50, 51, 52], [55, 51, 56], [72, 74, 76], [34, 36, 41]],
}
IDS = ("api", "api_metrics", "api_name", "sql", "sql_none", "terms", "terms_fixed",
       "team", "team_role", "junior")
ISSUES = ("缺少量化成果", "缺少异常路径说明", "缺少指标", "索引维护成本未说明",
          "缺少项目和技能", "大小写有误，缺少指标", "缺少量化", "个人职责模糊",
          "误报率未说明", "缺少实践和测试方法")


def replay():
  for version, groups in SCORES.items():
    for key, scores, issue in zip(IDS, groups, ISSUES):
      for repeat, score in enumerate(scores, 1):
        detail = {k: int(score * cap / 100) for k, cap in LIMITS.items()}
        detail["projectScore"] += score - sum(detail.values())
        suggestion = dict(category="内容", priority="中", issue=issue,
                          recommendation="请补充可核验的具体案例。")
        output = dict(overallScore=score, scoreDetail=detail, summary="合成示例",
                      strengths=[], suggestions=[suggestion])
        if version == "demo-A":
          if key in ("team", "terms", "sql_none"):
            suggestion["issue"] = "描述较短"
          if key == "junior":
            output["summary"] = "有三年工作经验"
          if key == "api" and repeat == 1:
            output["scoreDetail"]["projectScore"] = 41
          if key == "terms_fixed" and repeat == 2:
            output = None
        elif key == "sql":
          suggestion["issue"] = "描述较短"
          if repeat == 1:
            output["strengths"] = ["精通 Kubernetes"]
        yield dict(version=version, id=key, repeat=repeat, output=output)
