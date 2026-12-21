# 面试平台测试起步

[扩展评测集与本机实测](expanded/README.md) 包括分组评分、变形测试、BM25 与向量对照、Spring AI 回合测试和付费请求预算校验。

[Backend-01 全量 Java 测试与构建](backend01.md)

[LLM-04 简历评分准确性回归](llm04.md) 包含百炼前后对照、Java 分项加总和落库验证。

[百炼真实调用补测](bailian.md) 包含简历评分、真实向量检索、工具回合与离线对照报告。

[Day 19 AI 可观测性与全链路监控](day19.md) 包含 RAG 追踪、Redis 积压、Prometheus 告警和 Grafana 看板。

[Day 18 AI 安全专项](day18.md) 覆盖知识库归属、工具准入、日志和错误隐私及文档干扰对照。

[Day 17 AI Agent 与工具调用专项](day17.md) 覆盖 Spring AI 技能回调、工具结果回传和真实模型路由。

[Day 16 真实大模型质量评测](day16.md) 包含真实问答、重复采样、裁判校准与离线复核。

[Day 15 RAG 知识库专项](day15.md) 包含 20 道标注题、两组 Top-K 对照和分块计数缺陷复现。

[Day 14 Redis Stream 可靠性专项](day14.md) 使用随机命名的独立 Compose 环境。
在项目根目录执行 `python -m qa.stream_lab`，包含消费者进程退出实验。

[Day 13 本地测试工作台](day13.md) 在项目根目录执行 `pwsh -File qa/start-dashboard.ps1`。

Day 12 见 [GitHub Actions、临时部署与质量门禁](day12.md)。
在项目根目录运行 `python qa/run_report.py --gate` 验证离线门禁。

Day 11 见 [Locust 并发测试与重复上传缺陷复盘](day11.md)。复用 Day 9 的本地 Docker
环境，更新应用和模拟模型后运行 `python -m qa.performance --users 4`。

Day 10 见 [简历评分质量评测与面试复盘](day10.md)。在项目根目录运行
`python -m qa.evaluation` 即可生成离线对比报告。

按周练习可使用 [8 周测试开发面试计划](interview-plan.md)。

在 interview-guide 根目录运行 PowerShell。建议用独立 Python 环境。

```powershell
python -m pip install -r qa/requirements.txt
$env:QA_SCORE_JSONL = "qa/example.jsonl"
python -m pytest qa/test_scores.py -q
```

示例是手写数据。替换为脱敏的模型原始输出，每行一个 JSON 对象。
规则取自 resume-analysis-system.st，只检查总分及五个分项的整数类型和范围。
详情接口的 DTO 字段已展开，不能直接传入此脚本。评估打分合理性需另备人工标注。

## 接口冒烟

启动独立测试后端。默认连接本机 8080。通过环境变量 QA_ACCOUNT 和 QA_PASSWORD
提供专用账号的准确用户名或邮箱和密码。未提供时会跳过登录链路。

```powershell
$env:QA_BASE_URL = "http://127.0.0.1:8080"
python -m pytest qa/cases --env=test -q -rs --tb=short --junitxml=qa/api.xml
```

脚本复用登录 Cookie，在独立会话中分别验证空文件无 CSRF 时的 403 和带令牌后的 400。
两者均为 JSON 业务码。健康检查只说明路由可达。CI 要检查必需变量，避免跳过关键用例。
不要把真实简历、模型原文、Cookie 或密码写入仓库或报告。

## Day 2 登录与会话

先启动测试后端。以下第一条命令无需账号，第二条使用已配置的专用账号。
建议 QA_ACCOUNT 填写注册用户名，另一个用例会通过绑定邮箱登录。

```powershell
python -m pytest qa/cases/auth/test_login.py -k invalid -v
python -m pytest qa/cases -v -rs --setup-show
```

对照 conftest.py 阅读执行顺序。client 为每条用例创建独立会话，login_client
登录后检查用户 ID，yield 交给业务用例，最后退出并检查业务码 401。
test_session_isolation 同时使用另一个匿名客户端，验证 Cookie 只在原客户端中保留。
test_login_invalid 用空字符串、纯空白和 null 验证业务码 400，并确认没有建立登录态。
两个列表接口都允许返回空列表。使用 -rs 检查跳过原因，不要在报告中打印局部变量。

## Day 4 YAML 数据驱动与重放

在 data/login_invalid.yaml 或 data/empty_upload.yaml 追加一条记录即可扩展相同场景。
每条 id 在文件内唯一，expected 填整数业务码。空字符串写成 ""，空白字符串加引号，
null 不加引号。with_csrf 使用布尔值。不要填写真实凭据。

例如在 login_invalid.yaml 末尾增加一条仅含制表符的账号。

```yaml
- id: tab-account
  account: "\t"
  password: "Demo-${uid}"
  expected: 400
```

core/case_data.py 在 pytest 收集时读取 YAML 和检查字段。indirect=True 将原始记录交给
conftest.py 的 case fixture，在执行时替换 `${uid}`。同一个种子和 id 产生相同后缀。
默认每轮随机生成种子，失败时可在捕获的标准输出中找到重放参数。种子仅用于合成数据。

```powershell
# 离线检查数据和收集结果
python -m pytest qa/tests/test_case_data.py -q --data-seed=day4
python -m pytest qa/cases --collect-only -q
# 需要后端，按 ID 只执行一条
python -m pytest "qa/cases/auth/test_login.py::test_login_invalid[blank-account]" -vs --data-seed=day4
```

## Day 5 Allure 报告和日志

需要 Java、支持 --single-file 的 Allure 2 命令行工具以及 requirements.txt 的依赖。
在项目根目录执行。脚本优先使用 qa/.venv/plugins 下的本地插件，其他环境可正常
安装 requirements.txt。报告命令只加载 Allure 插件，不自动加载其他第三方插件。

```powershell
# 离线运行，默认读取 example.jsonl。QA_SCORE_JSONL 可指定脱敏样本。
python qa/run_report.py --data-seed day5
# 对已启动的测试后端执行，登录用例需要 QA_ACCOUNT 和 QA_PASSWORD
python qa/run_report.py --live --env=test
```

打开命令最后输出的 html/index.html，在 Behaviors 中按模块查看用例。
每次运行单独保存到 qa/reports 下，results 包含环境、数据种子和原始 Allure 结果。
用例失败仍生成报告并返回 pytest 的失败退出码。检查跳过项，避免漏掉未配置账号的用例。
离线报告中的请求使用模拟响应，故意触发的异常步骤可能显示红色，请结合外层断言判断结果。

HTTP 附件只记录方法、路径、是否上传文件、状态码、错误类型和耗时。
关闭自动捕获 stdout、stderr 和日志附件。不要在路径、种子、用例 ID、断言错误消息中
放入敏感信息。Allure 会保留异常堆栈，分享报告前仍需检查。qa/logs/requests.log
达到 5 MiB 后轮转，保留 3 份备份。报告与日志均已忽略，不进入 Git。

## Day 6 简历上传专项

从项目根目录运行。安装 requirements.txt 中新增的 PyMuPDF 后即可离线验证。

```powershell
python -m pip install -r qa/requirements.txt
python -m pytest qa/tests/test_upload_flow.py -v
python qa/run_report.py --data-seed day6
```

data/resume_upload.yaml 驱动同一套上传流程。PDF 改名重传时字节不变，验证
duplicate 和 storage.resumeId。DOCX 使用最小 Open XML 包。大小边界为 10 MiB
及超出 1 字节，GIF 验证不支持的类型。空文件与缺少 CSRF 的用例仍在 test_api.py。
离线测试解析 HTTPX 编码的 multipart 请求，检查文档内容和清理逻辑。它使用内存模拟响应，
无法验证后端实际限流、异步消费者、对象存储或模型质量。

真实上传需要专用测试账号、后端、Redis、数据库和对象存储。先检查 QA_BASE_URL、
QA_ACCOUNT、QA_PASSWORD。上传会派发异步分析，可能产生模型费用，建议使用测试 Provider。
使用独占账号串行运行。默认 --live 跳过这 5 条，以下两条命令任选其一。

```powershell
python qa/run_report.py --uploads
python -m pytest qa/cases/resume/test_upload.py --uploads -v
```

上传前记录已有 ID。仅对 duplicate=false、ID 为新增正整数且返回文件名匹配的记录注册清理。
用例失败也会尝试删除并校验详情业务码 2001。命中历史记录时保留原数据并提示更换种子。
若服务端入库后响应中断，脚本无法确认归属，不会自动删除，需检查专用账号的残留记录。
删除后详情不可见不保证对象存储已删除，也不代表异步分析已经完成。

## Docker 真实联调

使用根目录 compose.qa.yml，项目名 interview-qa。前端 http://127.0.0.1:8081
通过 Nginx 代理到 Spring Boot，后端直连 http://127.0.0.1:8080。
数据库、Redis、MinIO 仅在 Compose 网络中使用。桶为私有。storage 容器用于建桶及回读对象。
后端和前端分别只读挂载打包好的 JAR 和 frontend/dist。

根目录 .env 需要 POSTGRES_PASSWORD、APP_STORAGE_ACCESS_KEY、APP_STORAGE_SECRET_KEY、
AI_BAILIAN_API_KEY 和可选的 AI_MODEL。不要分享 .env、完整容器环境或账号文件。
首次部署先构建前后端。若复用已有构建产物可跳过构建。

```powershell
.\gradlew.bat :app:bootJar
Push-Location frontend
pnpm build
Pop-Location
# 本机离线运行时。已拉取 eclipse-temurin:21-jre 的机器可省略下一行。
$env:QA_JRE_IMAGE = "neo4j:5.26"
docker compose -f compose.qa.yml up -d
docker compose -f compose.qa.yml ps
Invoke-RestMethod http://127.0.0.1:8081/api/resumes/health
```

本机离线镜像内含 Temurin 21。entrypoint 直接启动 java -jar，不启动图数据库。
等健康接口返回 UP 后运行以下命令。首次会注册测试账号，随机密码保存在本机
qa/docker-account.json，已忽略 Git 和 Docker 构建上下文。保留样本和记录用于复查。

```powershell
# 每次新上传一份合成 PDF，触发真实模型，可能计费
python -m qa.verify_docker
# 只复核上一次的简历，按报告替换 ID
python -m qa.verify_docker --existing 1
```

报告在 qa/reports/docker-*.json。脚本通过 docker compose exec 读取 PostgreSQL、
MinIO、Redis，要求主机能访问 Docker。只检查最近 200 条 Stream 消息。
若分析摘要出现后端的错误兜底前缀，脚本以非零状态退出，即使数据库状态为 COMPLETED。
Arrearage 表示本次请求被百炼拒绝。账号恢复后重新运行新上传命令，
复核旧 ID 不会重新生成评分。若更换 .env 中的密钥，需使用相同的 QA_JRE_IMAGE
重新创建 app 并重启 frontend，等待服务就绪。

```powershell
$a = Get-Content qa/docker-account.json -Raw | ConvertFrom-Json
$env:QA_ACCOUNT = $a.username
$env:QA_PASSWORD = $a.password
$env:QA_BASE_URL = "http://127.0.0.1:8081"
python qa/run_report.py --live
# 暂停服务，保留数据卷
docker compose -f compose.qa.yml stop
# 恢复原容器
docker compose -f compose.qa.yml start
```

## Day 8 三题面试端到端测试

在根目录使用独立项目 interview-day8，复用上述后端 JAR、frontend/dist 和数据库配置。
请同时传入两个 Compose 文件。第二个文件使用 !override 覆盖端口，需要支持该语法的 Compose。
前端入口 http://127.0.0.1:18081，后端 18080，数据卷独立。启动前等待 Docker Desktop 就绪。

```powershell
# 使用本机已有的 Java 21 运行时镜像
$env:QA_JRE_IMAGE = "neo4j:5.26"
docker compose -p interview-day8 -f compose.qa.yml -f compose.day8.yml up -d
# 等待后端启动完成，代理返回 UP 后运行
Invoke-RestMethod http://127.0.0.1:18081/api/resumes/health
python qa/run_report.py --day8
```

只运行 pytest 可用 `python -m pytest qa --day8 -m day8 -v`。脚本默认走 18081，
首次注册独立账号并将凭据保存到已排除版本控制的 qa/day8-account.json。
报告命令在 qa/reports/day8-时间戳 下生成 html/index.html 和 sample-interview.pdf。
停止本套环境可用 `docker compose -p interview-day8 -f compose.qa.yml -f compose.day8.yml stop`。

模型替身位于 fixtures/model_stub.py，只处理本场景的简历评分、两路并行出题、逐题评价和总结。
Spring AI 默认客户端及 dashscope 提供方都指向本地服务，使用占位密钥。
固定的简历 80 分和面试 81 分用于发现数据错配或降级，不能代表真实模型能力。
本套测试不验证语音、向量检索或真实模型可用性。

从 cases/test_interview_flow.py 阅读完整路径。校验重复创建返回同一个未完成会话，
逐题核对索引和答案。最后一题自动触发评估，不重复交卷。通过 /details 轮询已保存的结果，
避免 GET /report 再次调用模型。解析导出的 PDF，确认包含全部三题。
退出时依次清理本轮面试和简历并退出登录。账号、Redis Stream 已确认的历史消息和本地报告保留。

## Day 9 模型故障注入与重试

使用独立项目 interview-day9，复用 Day 8 镜像和前端产物。先完成上文的前端打包和
Python 依赖安装。后端独立构建到 app/build/day9/app.jar，避免替换其他环境正在挂载的 JAR。
需本机 Docker CLI 及 exec 权限，按单进程串行运行。

```powershell
$env:QA_JRE_IMAGE = "neo4j:5.26"
.\gradlew.bat -I qa/day9.init.gradle :app:bootJar
docker compose -p interview-day9 -f compose.qa.yml -f compose.day8.yml -f compose.day9.yml up -d
# 若在已运行的环境中更新了同路径 JAR，再执行下面的命令使新版本生效
docker compose -p interview-day9 -f compose.qa.yml -f compose.day8.yml -f compose.day9.yml up -d --no-deps --force-recreate app frontend
Invoke-RestMethod http://127.0.0.1:19081/api/resumes/health
# 等到健康接口返回 UP
python qa/run_report.py --day9
# 单独复现一个场景
python -m pytest "qa/cases/test_fault_flow.py::test_fault_flow[down]" --day9 -vs
```

入口固定为 19081，直连后端 19080。19089 仅用于查询本机模型替身的事件。
首次注册专用测试账号，凭据保存在已排除版本控制的 qa/day9-account.json。
修改 model_stub.py 后需执行 `docker restart interview-day9-model-1`。
测试结束可用以下命令停止容器并保留数据。

```powershell
docker compose -p interview-day9 -f compose.qa.yml -f compose.day8.yml -f compose.day9.yml stop
```

### 如何判断失败在哪一层

- data/faults.yaml 记录预期。每次用新的 16 位标记关联模拟服务请求，避免不同用例共享计数。
  默认 Day 8 不启用故障。模型侧只保留最近 512 个标记的动作，不保存简历或提示词。
- cases/test_fault_flow.py 通过真实接口上传 PDF、轮询到终态、采集证据并清理新建简历。
  模拟服务的 delay 等待 5 秒，应用 HTTP 读取超时为 2 秒。迟到响应有不同摘要。
- core/fault_checks.py 按简历 ID 读取 PostgreSQL 和最近 200 条 Redis Stream 消息。
  retries 中的 0 代表首次投递。[0,1,2,3] 表示原消息加三次重试。
  消费组 pending 和 lag 都为 0 只说明消息处理结束，仍需检查业务状态和评分记录。
- write、unwritable 通过在合成摘要中加入 PostgreSQL text 不支持的空字符触发写入失败。
  不修改数据库结构。一次拒绝后恢复应只保留一条评分，持续拒绝应进入 FAILED 且无评分。
- 运行结果在 qa/reports/day9-*/html/index.html，逐条证据在同目录上一级的
  evidence.jsonl。events 是实际请求序列，stream.retries 是消息重试计数，db 为清理前快照。
  elapsed_s 是上传到观察到终态的时间，包含轮询等待。

### 回归判定

持续模型故障时，ResumeGradingService 向外抛出业务异常，AnalyzeStreamConsumer 把评分步骤的
失败标记为不可重复投递。消费者先保存 FAILED 和用户可见的错误说明，再确认消息。
不会写入兜底零分，已有历史数据保留。正常模型返回的零分仍是合法结果。
数据库写入失败继续使用 Stream 最多三次重试。若连 FAILED 状态也不能保存，
本次处理不会 ACK，应检查消费组 Pending 和数据库可用性。
Spring AI 2.0.0-M4 的 SpringAiRetryAutoConfiguration 将 getMaxAttempts() 传给
maxRetries。当前 500 的每轮首次请求后还可重试一次，再叠加 StructuredOutputInvoker
的两轮尝试。该行为仅描述当前依赖和配置。百炼欠费场景使用本地模拟 HTTP 400，不涉及真实计费。

## 下一步用例

1. 用合成简历走上传、详情、出题、答题、报告。按任务状态轮询，设总超时，
   遇 FAILED 立即报告。保存本轮资源 ID，结束时只清理本轮创建的数据。
2. 同一账号重复上传验证去重，两个测试账号上传同一文件验证独立归属。
   用真实 Redis 和 PostgreSQL/pgvector 验证重复消费、重试、删除后延迟消息。
3. 知识库样本记录问题、目标文档、必答事实和禁止编造的事实。单独记录检索结果，
   对比固定上下文生成和完整检索链路，定位检索与生成各自的问题。
4. 每次提交使用固定模型替身，模拟正常、格式错误、超时和恢复。夜间按预算跑真实模型，
   保存样本 ID、代码版本、模板哈希、模型、耗时、费用与人工复核结论。

## Day 3 分层与环境切换

从项目根目录运行。离线测试使用 HTTPX MockTransport 和手写评分样本。
live 用例需要独立后端，默认全量运行包含 live。

```powershell
$env:QA_SCORE_JSONL = "qa/example.jsonl"
python -m pytest qa -m "not live" --env=test -q
python -m pytest qa/cases --env=dev -v --setup-show
```

两个 YAML 默认都指向本机 8080，dev 额外记录请求开始时间。QA_BASE_URL 优先于
YAML，切换地址前检查环境变量。账号与密码只从环境变量读取。
日志写入 qa/logs/requests.log，记录方法、路径、耗时、HTTP 状态和数字业务码。
不要将敏感信息放入 URL 路径。请求超时会抛出 ApiRequestError，不自动重试写操作。

阅读顺序建议从 cases/resume/test_resume.py 开始，沿着 conftest.py 的 resume_api
和 login_client 看 api/resume_api.py、core/base_client.py，最后看 core/assertions.py。
读写接口共享同一个会话，上传、删除默认先获取 CSRF 令牌。tests 目录用于框架离线自测。
