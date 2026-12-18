# Day 19 · AI 可观测性与全链路监控

## 2026-12-17 验收

[完整报告](reports/day19-20261217-212125-197099/index.html) ·
[追踪事件和面板快照](reports/day19-20261217-212125-197099/result.json) ·
[离线测试](reports/offline-20261217-212400-506317/html/index.html)

完整 Docker 专项 30/30，退出码 0。Prometheus 3.5.0、Grafana 12.1.1，
六个面板均通过 Grafana 数据源 API 查到序列。三种告警都已实际触发和恢复。
五个独立 Trace ID 关联 15 条事件。离线测试 111 项通过，Day 18 Java 回归 13 项通过。
测试 JAR SHA-256 为 `e425cc8bf1e6c370b6ae57eb7e9596542e72ad521c6ccd87198f9d8b516d5632`。

- 首份向量化耗时 14936.52 ms。采样时 lag 和 pending 各 1，完成后各 0。
- 三次同步回答中两次成功，一次注入模型错误。失败请求中检索成功耗时 18.16 ms，
  模型阶段 17.89 ms 返回错误。累计输入与输出各 2 tokens，模拟费用 0.00002 元。
- 先前监控先于消费组启动造成短时误报。改为后端就绪后启动采集；
  报告时间线截取前两种故障，随后独立停止采集器并验证告警及恢复，证据见告警表。
  重启后成功计数仍为 2。另修复了费用断言按字符串比较尾零造成的误报。

## 快速复跑

在项目根目录运行，需 JDK 21、Docker Compose（支持 !override）、QA Python 依赖。
先构建测试 JAR，确保与当前代码一致。本机验证使用已有的 neo4j:5.26 镜像中的 JRE 21，
Compose 已覆盖入口为 java -jar。没有该镜像时可省略环境变量，使用默认 Java 21 JRE。

```powershell
.\gradlew.bat -I qa/day9.init.gradle :app:bootJar
$env:QA_JRE_IMAGE="neo4j:5.26"
python -m qa.observability
```

[执行器](observability/__main__.py) 默认测试后清理本轮项目及卷。不要使用 python -O。
各模式互斥。--core 仅验证后端、Redis 和采集器。--prom-only 附加 Prometheus。
--demo 会要求输入临时密码，验证通过后保留环境十分钟，使用 admin 登录
[Grafana](http://127.0.0.1:21930/d/day19)，可将时间范围改成最近 15 分钟。
也可查看 [Prometheus 告警](http://127.0.0.1:21990/alerts) 和
[采集文本](http://127.0.0.1:21991/metrics)。端口只绑定本机，依赖 Day 15 的
21580 和 21589，不能并行启用两套实验。首次运行需下载监控镜像。

## 数据流

- 上传和同步问答分别获得服务端生成的 X-Trace-Id。上传沿 publish、Redis Stream、
  vectorize 串联，重试保留标识。同步问答沿 retrieve、model、query 串联。
  上传和问答是两个独立请求，HTTP 成功不代表业务成功。模型错误可能对应 HTTP 200、业务码 6004。
- [后端事件](../app/src/main/java/interview/guide/modules/knowledgebase/RagTrace.java)
  通过 MDC 关联，只写阶段、状态、纳秒耗时和模型返回的 token 计数。
  [采集器](observability/exporter.py) 读取专用日志和 Redis XINFO GROUPS，
  限定阶段和状态标签，不以 Trace ID、用户 ID 或问题作标签。采集器读不到消费组时
  单独标为不可用，不把未知积压当成 0。
- [看板](observability/dashboard.json) 展示累计次数、平均耗时、输入输出用量、模拟费用、
  未投递与待确认、触发中告警。平均耗时为累计秒数除以次数。查询使用模型替身，
  每次成功报告输入和输出各 1 token，每百万分别按 2 元和 8 元举例，非供应商实际定价。
  异常调用未提供用量时记 0，不可用于结算。
- [配置](../compose.day19.yml) 复用 Day 15 隔离环境，不需要真实模型密钥。
  只覆盖知识库上传和同步问答，未覆盖语音、流式回答及外部模型内部耗时。
  采集器为短生命周期实验设计，每次抓取重读本轮日志，不适用于长期大流量服务。

## 告警复现与面试复盘

| 现象 | 观察与判定 |
| --- | --- |
| 向量化处理耗时升高 | 首份文档模拟延迟 14 秒，第二份随后入队。pending 为已投递未确认数，lag 为未投递数，不能用 XLEN 代替。二者之和持续大于 0 达 2 秒触发，落库并确认后恢复。 |
| 模型失败 | 依次请求正常、受控失败、恢复。用 Trace ID 核对检索成功而 model 失败。最近 15 秒错误计数有增量即触发，窗口滑过后恢复。 |
| 监控不可用 | 抓取失败或无法读取消费组持续 30 秒触发。恢复后检查 up、消费组可读性及既有模型计数，防止因目标丢失误判恢复。 |

[规则](observability/rules.yml) 的阈值为演示加速设置。这里只验证 Prometheus 告警状态，
未配置外部消息通知。可在项目根目录用临时容器单独检查时序规则。

```powershell
docker run --rm --entrypoint /bin/promtool --mount "type=bind,source=$((Get-Location).Path)/qa/observability,target=/checks,readonly" prom/prometheus:v3.5.0 test rules /checks/rules.test.yml
```

面试演示时先定位失败请求，核对业务码和阶段耗时，再看消费组积压是否独立发生。
积压只说明还有工作未完成，结合持续时间、处理耗时和确认情况才可定位瓶颈。
