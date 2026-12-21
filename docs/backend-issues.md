# 后端问题清单与修复验收

2026-12-18 · 审查范围为本地工作区、已有实测报告和全量 Java 测试编译。未修改业务代码或在线环境。优先级为本次建议。P0 应在开放多用户访问前处理，P1 影响核心体验、数据可靠性或发布，P2 影响质量与运维。代码审查项仍需运行验证。

## 语音面试修复进度

下表保留最初审查记录。当前工作区已调整 VOICE-01 至 VOICE-08 涉及的简历归属、连接替换、断线暂停、结束投递、日志、提问上下文、文字降级和消息写入。真实音频链路（VOICE-09）仍待验收。

- 在面试入口选择语音模式和环节。使用 HTTPS 或 localhost 打开麦克风。可以直接输入、修改转写后提交，或使用 Ctrl / ⌘ + Enter。修改草稿会停止录音。
- 正常结束后才生成报告。主动暂停可从最近记录恢复。网络异常时浏览器最多重试三次，服务端保留 30 秒重连时间。恢复后核对最后一轮再提交，刷新页面不会保留未提交的草稿。
- 后端按配置的题数和时长切换环节，最后一个环节等待用户主动结束。评分按上一轮提问和本轮回答配对。
- 在仓库根目录执行 `.\gradlew.bat --offline :app:test --tests "interview.guide.modules.voiceinterview.*"`。在 frontend 目录执行 `node --test tests/voice-interview.test.mjs` 和 `npm run build`。这些检查使用模型替身、H2、模拟 WebSocket 和合成采样，不衡量真实识别准确率或首音延迟。
- 连接管理按单实例实现。多实例切换、数据库提交后进程退出导致任务未投递、生产 Redis 重投、麦克风权限及真实 ASR/TTS 仍需单独验证。

## 构建与语音面试

| 编号 | 级别与证据 | 现状及影响 | 建议修复和验收 |
|---|---|---|---|
| BUILD-01 | 已关闭 | 旧角色接口与测试依赖引发的 60 个编译错误已修复。 | [Backend-01 全量回归](../qa/backend01.md) 261 项全部通过，零跳过，含语音模块 98 项。VOICE-09 仍待真实语音验收。 |
| VOICE-01 | P0 代码风险 | [创建会话](../app/src/main/java/interview/guide/modules/voiceinterview/service/VoiceInterviewService.java#L66)保存请求的 resumeId，[构造模型上下文](../app/src/main/java/interview/guide/modules/voiceinterview/service/DashscopeLlmService.java#L155)按 ID 读取简历。现有会话归属检查不覆盖所关联的简历。 | 创建和读取时均按会话所有者检查简历归属。用两个合成账号验证本人的简历可用、其他人的简历不可绑定、删除后不再进入模型上下文。 |
| VOICE-02 | P0 代码风险 | [建连](../app/src/main/java/interview/guide/modules/voiceinterview/handler/VoiceInterviewWebSocketHandler.java#L142)按会话 ID 覆盖连接，[关闭回调](../app/src/main/java/interview/guide/modules/voiceinterview/handler/VoiceInterviewWebSocketHandler.java#L375)仅凭会话 ID 清理状态、停止识别并结束面试。旧连接的延迟关闭可能影响新连接。 | 以授权成功且仍持有当前连接为清理前提，原子替换并校验连接代次。新旧连接交错关闭、拒绝建连、反复重连均不得影响其他有效会话。 |
| VOICE-03 | P1 代码路径确认 | [异常断开](../app/src/main/java/interview/guide/modules/voiceinterview/service/VoiceInterviewService.java#L102)调用内部结束方法写入 PENDING，未走主动结束的任务投递。[评估入口](../app/src/main/java/interview/guide/modules/voiceinterview/controller/VoiceInterviewController.java#L195)对 PENDING 直接返回。可能长时间等不到报告。 | 明确断线恢复窗口，暂停和结束分开。确需结束时共用幂等结束与可靠投递流程。断线、主动结束及重复结束均应得到可解释的终态，无孤立 PENDING。 |
| VOICE-04 | P1 代码风险 | [状态更新](../app/src/main/java/interview/guide/modules/voiceinterview/service/VoiceInterviewService.java#L540)捕获异常后只记日志，且未同步失效缓存。重复结束可再次投递。[保存报告](../app/src/main/java/interview/guide/modules/voiceinterview/service/VoiceInterviewEvaluationService.java#L126)正常路径新建实体，而 session_id 唯一。同类内部调用带事务注解的方法也要核查实际事务边界。 | 增加状态条件更新与任务幂等，确保结果和终态一致。模拟重复消费、写库失败、ACK 前退出，验证只生成一份报告、缓存与库一致、失败可恢复。 |
| VOICE-05 | P1 代码确认 | [语音处理](../app/src/main/java/interview/guide/modules/voiceinterview/handler/VoiceInterviewWebSocketHandler.java#L592)在 INFO 记录用户转写和模型回复，部分错误直接返回异常文本。 | 日志仅保留追踪 ID、长度、耗时与错误码。用合成隐私标记验证日志及客户端错误不含原文和内部异常。 |
| VOICE-06 | P1 代码确认 | [构造提示](../app/src/main/java/interview/guide/modules/voiceinterview/service/DashscopeLlmService.java#L155)直接使用技能、简历、对话历史和用户输入，未显式传入已保存的难度、岗位描述和当前阶段。 | 固定简历，分别改变 JD、难度与阶段。先断言构造的模型输入，再检查提问相关性及阶段切换。 |
| VOICE-07 | P2 代码确认 | [合成服务](../app/src/main/java/interview/guide/modules/voiceinterview/service/QwenTtsService.java#L184)超时或异常可返回空音频，[非流式处理](../app/src/main/java/interview/guide/modules/voiceinterview/handler/VoiceInterviewWebSocketHandler.java#L736)在判空前已记成功。PCM 与 WAV 采样率固定 24 kHz，默认配置一致，但配置修改未贯通。 | 将空音频与超时计为失败，明确文字降级。统一采样率或启动时拒绝不支持的配置。验证首包、时长、音频头和指标。 |
| VOICE-08 | P2 代码风险 | [消息序号](../app/src/main/java/interview/guide/modules/voiceinterview/service/VoiceInterviewService.java#L533)按记录数加一生成，多写入者下可能冲突。 | 用数据库约束与原子分配保证同一会话顺序，验证并发提交下的回放顺序和去重。 |
| VOICE-09 | P1 未验收 | 真实语音识别、合成、播放和报告生成缺少完整端到端证据。此前隔离环境使用占位凭据时的 401 无法确定真实账号状态。 | 使用授权测试音频分别查 ASR 和 TTS，再验证开场、三轮对话、静音、打断、暂停恢复、断线重连、结束及报告；记录识别结果、首音延迟、错误率、资源释放及模型用量。 |

## 其他后端事项

| 编号 | 级别与证据 | 当前结论与验收 |
|---|---|---|
| RAG-02 | P1 已复现 | [百炼实测](../qa/bailian.md) 第 16 题缺少 DOC01，20 题通过 19 题。考虑拆分多实体问题后合并证据。保持原题复测并增加未调优题，分别检查召回、回答及拒答。 |
| LLM-05 | P1 已发现，终版待复核 | 历史建议出现未提供的技术栈和收益数字。终版已修改提示，尚无独立事实性验收。核对原文、建议与示例的事实边界，抽检实体、数字与个人职责。 |
| 建议覆盖回退 | P2 已测量 | [评分回归](../qa/llm04.md) 问题关键词召回从 23/36 降至 12/39。先人工区分同义表达、条数限制和真实漏项，再决定优化策略。LLM-04 评分回归已通过。 |
| Agent 运行边界 | P2 验证缺口 | AGENT-02 已修复。补测多轮、并发隔离、流式工具调用及超预算后的业务响应。两次调用上限是当前工程选择，需要核对多技能需求。 |
| 发布一致性 | P1 验证缺口 | 将最新后端、迁移、缓存和依赖配置固定到同一版本，跑全量 Java、接口、异步、语音及模型冒烟，记录版本和测试环境。现有多批次报告不等同本版本全量通过。 |

## 建议排期

1. 并行恢复编译、收紧语音简历读取与连接清理权限、减少日志暴露。
2. 统一会话状态机，解决断线结束漏投递、重复评估和缓存一致性。
3. 完成语音分段探活及整链验收，确认 JD、难度和阶段生效。
4. 处理 RAG 和生成质量，使用独立数据与统一构建做发布回归。

构建复现命令为 Windows 项目根目录下的 ` .\gradlew.bat --offline :app:compileTestJava`。涉及 DashscopeLlmServiceTest、VoiceInterviewPromptServiceTest、VoiceInterviewServiceTest、VoiceInterviewServicePauseTest、QwenAsrServiceTest、QwenTtsServiceTest。60 个编译错误可能来自少数接口变更，不能视为 60 个业务缺陷。
