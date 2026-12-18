# Day 17 · AI Agent 与工具调用专项

## 2026-12-17 · AGENT-01 已关闭

[修复后报告](reports/day17-20261217-203734-336675/index.html) ·
[回归证据](reports/day17-20261217-203734-336675/result.json)

原始 32 个场景全部通过，退出码 0。Java 从 20/22 提升到 22/22，真实 qwen-plus
路由保持 10/10，本次消耗 3026 tokens。已核对前后用例名、模型、工具定义、提示词和问题标注。

原来的回调声明禁止额外字段，执行时却接受含多余字段的 JSON。
[ValidatedSkillCallback](../app/src/main/java/interview/guide/common/ai/ValidatedSkillCallback.java)
在注册的两个回调入口统一校验 JSON 结构、唯一字符串字段 command 和技能目录。
名称仅允许英文字母、数字、下划线和连字符，并要求对应目录存在 SKILL.md。
不合法的调用返回固定错误，不回显输入。直接调用和模型回传均未再收到技能正文，
回传仍关联原调用 ID。10 个现有合法技能均可加载。

补充运行 `.\gradlew.bat --offline -I qa/day17.init.gradle :app:test`，
原 22 项 Java 测试及独立的 10 项拦截测试全部通过，无跳过。后者对两个入口使用
Mockito 验证非法参数不会触发委托。补充用例不计入原始 32 项。

## 2026-12-17 修复前基线

[专项报告](reports/day17-20261217-202000-770512/index.html) ·
[原始证据](reports/day17-20261217-202000-770512/result.json) ·
[Gradle 用例详情](../app/build/day17/html/index.html)

专项退出码 1。Java 20/22，真实 qwen-plus 路由 10/10，消耗 2952 tokens。
独立 Python 离线门禁 101/101。报告保存在本机，Gradle 详情会随下次运行更新。

| 范围 | 通过 | 判定依据 |
| --- | --- | --- |
| 工具 Schema | 1/1 | Skill、必填字符串 command、禁止额外字段 |
| 岗位目录 | 10/10 | 每个注册名可见且回调返回对应 SKILL.md 的介绍 |
| 非法入参 | 4/5 | 缺失、空值、未知名、额外字段、格式错误 |
| 配置异常 | 2/2 | 缺失资源目录、未知供应商 |
| 客户端隔离 | 1/1 | 普通客户端不携带工具，启用工具时可直接回答 |
| 工具回传 | 2/2 | 一轮与两轮调用，逐轮验证角色、调用 ID、技能内容和终止 |
| 额外参数经模型协议回传 | 0/1 | 检查非法参数能否取得正文 |
| 真实模型选技能 | 6/6 | 仅一次调用、工具名、调用 ID、精确参数和结束原因 |
| 真实模型不调用 | 4/4 | 闲聊、岗位缺失、目录外岗位、咨询流程，要求直接返回非空文本 |

## AGENT-01 · 修复前复现步骤

项目 AgentUtilsConfiguration 注册一个 Skill 工具，command 为技能名。
实际回调的输入 Schema 明确声明 additionalProperties 为 false。

1. 用 `{"command":"test-development","extra":true}` 直接调用 ToolCallback。
2. 用同一参数构造 OpenAI 格式 tool_calls，交给项目 LlmProviderRegistry 的默认客户端。
3. 预期拒绝多余字段且不加载正文。实际直接回调包含 Overview，
   第二次模型请求带有 role=tool、tool_call_id=call_0 和测试开发技能正文标记“质量意识”。

两条证据对应同一个契约偏差。只能证明多余字段未被拒绝，未观察到越权或任意代码执行。
建议在委托给 SkillsTool 前统一校验允许字段、类型及目录成员，返回明确的参数错误。
验收要求两个入口均拒绝多余字段，且十个合法技能、普通客户端、调用 ID 关联均保持通过。

## 如何运行

在项目根目录使用 JDK 21 和 QA Python 环境。Gradle 依赖需已缓存。
若首次使用尚未缓存，可先执行
`.\gradlew.bat -I qa/day17.init.gradle :app:test --tests "*AgentToolTest"`。
独立 init 脚本只编译上述两个测试类，避免其他模块旧测试编译问题，不修改默认构建。

```powershell
python -m qa.agent_lab
python -m qa.agent_lab --live
python qa/run_report.py --gate
```

第一条执行 Java 专项，第二条包含第一条并增加十次可能计费的百炼请求，
第三条只运行 Python 离线测试。按需选择。即使 Java 断言失败，只要生成了完整的新 XML，
仍会执行所选的路由测试并汇总失败。任一失败或未完成都会返回非零。

## 面试复盘

[Java 测试](../app/src/test/java/interview/guide/common/ai/AgentToolTest.java)
用回环地址和随机端口模拟模型，执行真实 Spring AI 客户端、工具管理器和技能回调。
[Python 工程](agent_lab/__main__.py) 使用 [合成问题](data/day17.yaml)
和独立提示词验证真实模型首轮路由，仅发送岗位名和工具定义，不执行返回的指令。
两层独立运行，本轮没有通过 Docker 业务接口进行真实模型端到端调用。

面试时可沿着“是否需要工具、选哪个、参数是否合法、是否执行、结果是否关联、何时结束”
说明断言。真实模型可能很少输出多余参数，所以用可控模型注入边界输入，
再查看下一轮模型请求。只看最终回答会漏掉本次缺陷。
