# LLM-04 简历评分偏低

**状态已关闭，范围为当前评分回归集。** [对照报告](reports/day10-live-20261218-115329-683761/accuracy.html) · [终版 Docker 验证](reports/bailian-20261218-115443-390311/index.html)

原提示统一对标高级后端架构，且总分可与分项相矛盾。新版区分岗位与实践证据，先输出具名分项，再给总分。Java 在原始字段通过 LLM-03 校验后按五项加总，持久化时再次检查一致性。未修改参考标签、区间、评测正则或配对阈值。

原版命中 6/30，首轮 18/30，第二轮出现数组格式错误，仅 13 条有效。终版 30 条有效，原始和业务分均命中 29/30。sql 第二次为 89，参考上限 88。terms_fixed 第三次模型总分 57，实际分项之和 47。原始 MAE 3.667，业务 MAE 3.733，保留真实差异。五组对照通过。建议关键词召回从 23/36 降至 12/39，需另行人工核对内容与同义表达，暂不关闭建议质量问题。

真实调用用 python -m qa.bailian.scoring --live。三轮新采样和两次 Docker 验证合计 92 次，154731 Token，历史基线未重复计费。终版 PDF 落库一条 42 分记录。以下命令仅复算历史报告并用模型替身回放真实响应，不联网调用百炼。Java 专项 13 项通过，包括逐条核对终版 30 个业务分。

```powershell
python -m qa.bailian.accuracy qa/reports/day10-live-20261218-111159-605783 qa/reports/day10-live-20261218-114911-486204 qa/reports/day10-live-20261218-115141-728877 qa/reports/day10-live-20261218-115329-683761
$env:QA_SCORE_REPLAY=(Resolve-Path qa/reports/day10-live-20261218-111159-605783).Path
$env:QA_ACCURACY_REPLAY=(Resolve-Path qa/reports/day10-live-20261218-115329-683761).Path
.\gradlew.bat --offline -I qa/llm03.init.gradle :app:test --tests "*ResumeScoreContractTest"
```

## 验收口径

2026-12-18 复测前约定。沿用 Day 10 的十份合成简历、三次采样、五组配对、参考分和区间。基线为 day10-live-20261218-111159-605783。新旧均用 qwen-plus，温度 0.2，关闭思考，最多输出 2600 Token。仅调整系统和用户模板。

本次工程验收要求 30 次中至少 24 次区间命中，契约有效至少 27 次，有效输出 MAE 不高于 8 分，五组对照均通过。无效输出计为未命中。另查前后均有效的配对 MAE、分项和、建议问题召回及稳定性。以上为项目本轮自定门槛。标签为待人工校准的初始参考分，已参考这批样本调优，结果仅说明回归集表现。
