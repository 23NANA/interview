# Backend-01 · 全量 Gradle 回归

2026-12-18 已通过。Gradle 8 个任务全部执行，耗时 1 分 48 秒。JUnit XML 汇总 261 项，失败、错误、跳过均为零，语音包 98 项。百炼 Agent 两次调用合计 2466 Token。生成 app/build/libs/app-0.0.1-SNAPSHOT.jar。 [本轮归档](reports/backend01/html/index.html) · [完整日志](reports/backend01/full.log)

## 复现与测试范围

在项目根目录用 Java 21 运行。已缓存依赖时可添加 --offline。默认命令不需要百炼凭据，条件测试会按环境跳过。

```powershell
.\gradlew.bat test build --rerun-tasks --continue
```

含真实 Agent、隔离 Redis 和两组历史评分回放的完整回归使用以下命令。需要本地 Gradle 缓存、Docker、redis:7、现有百炼中继镜像、21589 端口及百炼配置。Agent 最多请求两次，可能计费。脚本检查本机历史报告，缺少原始批次时会明确失败。

```powershell
python -m qa.backend01 --live
```

- QA_SCORE_REPLAY 对应 day10-live-20261218-111159-605783，使用 outputs.jsonl 和 metrics.json。
- QA_ACCURACY_REPLAY 对应 day10-live-20261218-115329-683761，使用 outputs.jsonl 和 accuracy.json。
- QA_RATE_REDIS_PORT 由脚本分配，限流测试仅清理本次 UUID 前缀的键。Lua 使用 Redis 服务端时间。
- QA_LIVE_AGENT 由脚本设置。百炼真实调用只验证 Spring AI 技能回合。
- 语音服务使用真实岗位资源、当前服务和 H2 仓库。测试隔离用户身份、Redisson、评估投递和 ASR 网络连接。TTS 测试覆盖初始化、空输入及销毁。语音识别准确率、语音播放和断线恢复另行联调。
- 运行完整的 test 和 build 任务，不使用专项 init.gradle、测试类筛选或跳过测试参数。强制重跑任务，保留其它专项已有的构建产物。

## 迁移记录

最初完整测试编译出现 60 个错误。旧角色 DTO 已由 InterviewSkillService 的 persona 替代。将过期测试迁移至技能加载、空角色回退、上下文隔离、同步响应和流式拼接。更新构造依赖、用户归属、缓存 TTL、消息计数和有序历史的断言。集成测试改用独立 H2 库与事务回滚，移除全表清理。

首轮编译恢复后，261 项中 12 项失败、6 项跳过。修复旧断言并补齐限流、历史回放及 Agent 运行条件。详细结果见 [Gradle HTML](../app/build/reports/tests/test/index.html)，再次运行会刷新报告。
