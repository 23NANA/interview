# InterviewGuide · AI 面试平台与质量评测

上传简历，按目标岗位练习面试，结合个人知识库复习，再查看评分和改进建议。项目同时提供一套可独立运行的测试工程，用于验证异步任务、模型回答、工具调用和故障恢复。

[快速启动](#快速启动) · [测试工程](qa/README.md) · [评测结果](#评测结果) · [后端问题清单](docs/backend-issues.md) · [CI 工作流](.github/workflows/qa.yml)

## 功能与实现

| 模块 | 主要功能 | 关键验证 |
| --- | --- | --- |
| 简历分析 | 上传、去重、文本提取、五维评分、建议生成 | 并发幂等、分项边界、模型重试和评分落库 |
| 模拟面试 | 岗位技能、文字问答、追问、面试报告 | 会话状态、历史记录、报告生成与 PDF 导出 |
| 知识库 | 文档分块、向量化、检索增强问答 | 分块回写、Top-K 召回、无依据拒答和用户隔离 |
| Agent | Spring AI 调用岗位技能并回传执行结果 | 参数校验、重复调用拦截、单轮调用上限 |
| 语音面试 | WebSocket、实时识别、对话与语音合成 | 已有服务和持久化测试，真实音频多轮链路仍待验收 |

## 系统架构

```mermaid
flowchart LR
    UI[React 前端] -->|HTTP / WebSocket| API[Spring Boot]
    API --> DB[(PostgreSQL / pgvector)]
    API --> S3[MinIO]
    API --> MQ[Redis Stream]
    MQ --> Worker[异步消费者]
    Worker --> DB
    Worker --> AI[Spring AI / 阿里云百炼]
    API --> AI
    QA[FastAPI 测试工作台] --> Runner[Pytest / Locust]
    Runner --> API
    API --> Metrics[Prometheus] --> Grafana
```

简历上传后，后端保存文件与元数据，再投递分析任务。消费者调用模型，对分项范围和建议类别做校验，通过后由 Java 计算总分。端到端测试会核对文件摘要、任务状态、消费组待确认消息和分析记录数。

## 快速启动

**运行应用**需要 Git、Docker Compose v2 及可用的阿里云百炼密钥。以下命令在仓库根目录的 PowerShell 中执行。

```powershell
git clone https://github.com/23NANA/interview.git
cd interview
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

在本地 `.env` 中填写 `AI_BAILIAN_API_KEY`，按需设置 `AI_MODEL`（默认 `qwen-plus`）。建议为 `POSTGRES_PASSWORD`、`MINIO_ROOT_USER` 和 `MINIO_ROOT_PASSWORD` 设置独立值。启动应用和使用模型功能可能产生费用。请勿提交密钥、登录凭据或个人简历。

```powershell
docker compose up -d --build
docker compose ps
docker compose logs --tail 100 app
```

打开 [前端首页](http://localhost/) 或 [注册账号](http://localhost/register)，后端健康检查位于 [本机 8080 端口](http://127.0.0.1:8080/api/resumes/health)。使用 `docker compose down` 停止服务并保留数据卷。已有数据库升级前请阅读[用户与旧数据迁移说明](docs/user-auth-deployment.md)。

当前建议在受控环境中使用合成数据试运行。开放多用户访问前请先核查[语音会话权限、断线恢复和日志隐私](docs/backend-issues.md)。

## 运行测试

### 本地离线回归

准备 JDK 21、Python 3.11 和 Allure CLI。首次运行 Gradle 和安装依赖需要网络。默认测试不要求百炼密钥。

```powershell
.\gradlew.bat test build
python -m pip install -r qa/requirements.txt
python qa/run_report.py --gate
```

Gradle 报告位于 `app/build/reports/tests/test/index.html`，可执行 JAR 位于 `app/build/libs/`。Python 报告输出至 `qa/reports/`。macOS 或 Linux 使用 `./gradlew test build`。

默认 Gradle 任务会按环境跳过外部依赖用例。含隔离 Redis、历史回放和真实 Agent 的执行条件见 [Backend-01](qa/backend01.md)。历史模型原文及本机报告不随仓库发布，专项文档中的 `reports/` 路径对应本地运行产物。

### 专项测试与工作台

| 方向 | 入口 |
| --- | --- |
| 接口、上传、面试全链路、模型故障注入 | [测试工程说明](qa/README.md) |
| 并发与异步可靠性 | [Locust 并发测试](qa/day11.md) · [Redis Stream 故障恢复](qa/day14.md) |
| 工程化 | [GitHub Actions 质量门禁](qa/day12.md) · [FastAPI + React 本地测试工作台](qa/day13.md) |
| 模型质量 | [评分评测](qa/day10.md) · [RAG](qa/day15.md) · [真实模型回答评测](qa/day16.md) |
| Agent 与安全 | [工具调用](qa/day17.md) · [安全专项](qa/day18.md) |
| 可观测性 | [Trace ID、Prometheus 与 Grafana](qa/day19.md) |

### 百炼真实评测

以下命令会向百炼发送合成资料并可能产生费用。评分采样每批 10 份简历，每份 3 次。运行前请阅读[百炼环境与用量说明](qa/bailian.md)。

```powershell
python -m qa.bailian.scoring --live
.\gradlew.bat -I qa/day9.init.gradle :app:bootJar
python -m qa.bailian --live --only resume
```

可将 `resume` 改为 `rag` 或 `agent`。直接评分记录模型原始输出，Docker 集成验证业务链路。Agent 通过 Spring AI 测试客户端执行真实工具回合。

## 评测结果

[扩展评测与失败样本分析（2026-12-21）](qa/expanded/README.md)覆盖 100 份基础简历及 30 份变体、150 道知识库题、60 个工具场景。复用百炼向量在 Spring AI 和 pgvector 上对照检索策略，25 道跨文档题的证据齐全数由 7 提升至 25，130 道可答题的宏平均 Recall@3 由 91.54% 提升至 98.46%。[逐题对照](qa/expanded/rag-comparison.json)仅反映这批合成题的检索结果。以下历史结果保留原口径。

以下为 2026-12-18 及之前的本地回归记录。各专项的环境和用例有重叠，结果分别列示。

| 专项 | 实测结果 | 范围 |
| --- | --- | --- |
| [Java 全量构建](qa/backend01.md) | 261 项通过，0 跳过 | 含 98 项语音模块测试，ASR 外部连接使用替身 |
| [简历评分](qa/llm04.md) | 区间命中 6/30 → 29/30，业务分 MAE 13.815 → 3.733 | 同一批合成简历，百炼真实采样，终版分项由后端求和 |
| [知识库问答](qa/bailian.md) | 真实 Top-3 宏平均召回率 96.875%，19/20 题通过 | 真实向量与生成模型，跨文档查询仍有漏召回 |
| [工具调用](qa/bailian.md) | 重复调用故障场景从 60 次模型请求降至 2 次 | 单场景对照，尚不能推断长期稳定性 |
| [并发上传](qa/day11.md) | 同文件 4 并发从 1 次成功到 4 次成功，删除后残留对象从 3 个降至 0 | 本机 Docker，模型替身 |
| [监控告警](qa/day19.md) | 6 个面板查询到指标，3 类告警触发并恢复 | 隔离测试环境，模型替身 |

评分参考区间使用了参与调优的合成集，结果不能外推为线上准确率。建议关键词召回从 23/36 降至 12/39，仍需人工复核。已知问题和验收标准见[后端问题清单](docs/backend-issues.md)。

## 仓库结构

- [app/](app/) — Java 21、Spring Boot、Spring AI 与 JUnit 测试
- [frontend/](frontend/) — React 前端
- [qa/](qa/) — Python 自动化、样本、测试工作台和监控配置
- [docs/](docs/) — 部署、[语音架构](docs/voice-interview-architecture.md)与缺陷记录
- [.github/](.github/) — 自动化工作流和工具安装步骤

## 来源与许可

基于 [Snailclimb/interview-guide](https://github.com/Snailclimb/interview-guide) 二次开发，新增测试工作台、AI 评测与后端可靠性改进。许可见 [AGPL-3.0](LICENSE)。
