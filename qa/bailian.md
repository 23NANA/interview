# 百炼真实调用补测

在项目根目录执行。使用环境变量或本地 .env 中的 AI_BAILIAN_API_KEY 和 AI_MODEL，本轮为 qwen-plus 与 text-embedding-v3。只用合成资料，真实调用可能计费，默认离线门禁不会执行。先确保 Docker、Gradle 缓存、Day 15 镜像可用，端口 21580 和 21589 空闲。

```powershell
.\gradlew.bat -I qa/day9.init.gradle :app:bootJar
python -m qa.bailian --live
python -m qa.bailian.scoring --live
python qa/run_report.py --gate
```

- 第一条重建测试 JAR。修改模板后应重建。评分采样直接读取源模板。
- 第二条可追加 --only resume、--only rag 或 --only agent。每轮独立 Compose 项目，结束清理。容器通过带临时凭据的本机中继调用宿主机上的 HTTPS 客户端，转发至百炼。整轮上限 60 次，单技能场景已限制为两次。链路退出码只涵盖工程断言，另看事实、拒答和召回。
- 第三条发送 10 份简历，每份 3 次。契约失败返回非零，保留 outputs.jsonl 和 metrics.json。不要删掉失败样本重算通过率。
- 离线比较从 qa/reports 读取历史文件，本机示例如下。命令参数依次为 Day 15 基线、两轮评分、综合实测和按时间排列的 Agent 复测。输出在综合实测目录的 comparison.html。

```powershell
python -m qa.bailian.compare qa/reports/day15-20261217-204818-409143 qa/reports/day10-live-20261218-110407-394465 qa/reports/day10-live-20261218-111159-605783 qa/reports/bailian-20261218-110722-094348 qa/reports/bailian-20261218-111152-707873 qa/reports/bailian-20261218-111331-373544 qa/reports/bailian-20261218-111434-853692
```

## LLM-03 评分字段越界（2026-12-18）

总分 0–100，项目、技能、内容、结构、表达分上限依次为 40、20、15、15、10。拒绝负数、缺失、空值、字符串和小数评分。建议类别限定为内容、格式、技能、项目，优先级限定为高、中、低。正常模型替身的 SQL 类别同步更新为技能。

解析时校验，失败进入既有结构化重试，每次评分调用默认最多尝试两次。持续失败抛出业务异常。保存完成状态前再次校验。无自动截断或补零。总分与分项之和、人工期望区间和建议真实性单独评测。

历史百炼回放逐条比对 Day 10 的失败编号，27 条接受，2 条建议字段异常及 1 条表达分越界被拒。仅在本机有该批次报告时设置 QA_SCORE_REPLAY。未设置时只跳过回放。

```powershell
$env:QA_SCORE_REPLAY=(Resolve-Path qa/reports/day10-live-20261218-111159-605783).Path
.\gradlew.bat --offline -I qa/llm03.init.gradle :app:test --tests "*ResumeScoreContractTest"
```

[真实 PDF 回归](reports/bailian-20261218-114403-697322/index.html) 使用隔离 Docker 和 qwen-plus。两次响应合计 6773 Token，最终写入一条 28 分记录。未保留首次响应的具体失败字段。直连评分采样绕过 Java 校验，仍用于观察模型原始输出。

## AGENT-02 修复与回归（2026-12-18）

注册表默认开启当前工具回合历史，保留用户问题及工具调用记录。跨会话记忆仍默认关闭。BoundedToolManager 在执行前按工具名和解析后的 JSON 参数去重，忽略调用 ID、空白和对象字段顺序。每个用户回合最多执行两个不同调用。同批重复、跨轮重复、超过预算或已有工具结果却丢失调用历史时抛出 IllegalStateException，调用方应将该轮视为失败。此限制针对注册表中的所有工具。旧环境若显式配置 APP_AI_ADVISORS_TOOL_CALL_CONVERSATION_HISTORY_ENABLED=false，需移除覆盖才能保留多技能能力。

模型替身验证用 python -m qa.agent_lab，26/26 通过。另有 10 项 ValidatedSkillCallbackTest 参数校验通过。真实验证用 python -m qa.bailian --live --only agent，测试不再强设历史或改写 tool_choice。百炼 qwen-plus 自行结束，一次 Skill、两次模型请求、2462 Token。中继保留两次请求的费用上限。单次实测不代表稳定成功率。

[离线回归](reports/day17-20261218-112650-694728/index.html) · [百炼回归](reports/bailian-20261218-112600-118818/index.html)

## 2026-12-18 修复前的实验边界

- 简历 PDF 使用原模板验证真实异步落库。后续分类提示词变更仅做直连对照。原始建议出现无依据的项目技术栈和收益数字，字段校验无法覆盖这类问题。
- RAG 的第 16 题同时询问 Cedar region 和 Atlas quota。Top-3 为 DOC06、DOC02、DOC05，缺 DOC01，回答仅覆盖 east。建议拆成两个子查询再合并证据，固定同一题集复测。Day 15 替身成绩单列。
- Agent 首轮错把 test-development 当成函数。明确函数名后，默认工具历史配置下连续请求 60 次触及总上限。限制第二轮 tool_choice=none 后仍仅输出工具字符串。最后在 Java 测试启用工具回合历史，校验 Skill 参数、同一调用 ID、技能正文和中文问题。生产默认配置未变，受控成功一次不能证明自主停止可靠。
- 对照报告按 usage 累计，排除探活。账单需按实际地域、缓存与额度核对。不要将合成集结果外推为线上准确率。
