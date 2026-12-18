# Day 12 · 持续集成与临时测试环境部署

[工作流](../.github/workflows/qa.yml) 在 GitHub 托管的 Ubuntu runner 上运行。
[安装步骤](../.github/actions/qa-tools/action.yml) 统一使用 Python 3.11、Java 21、
Node 22 和 Allure CLI 2.46.1。工作流只申请仓库内容读取权限。

## 触发与执行顺序

| 触发方式 | 执行内容 |
| --- | --- |
| push、pull_request 或手动 regression | 离线门禁通过后，并行跑 Day 8 与 Day 9 |
| 手动 failure-probe | 临时使用缺少 scoreDetail 的评分样本，预期离线失败，后续任务跳过 |
| 手动 performance | 常规回归通过相应阶段后，在 Day 9 环境追加 Locust 8 并发 |
| 手动 evaluation-demo | 离线通过后运行 Day 10 人工响应回放 |
| 手动 evaluation-live | 离线通过后校验默认分支与预算，再调用指定模型 |

两个集成任务各自构建 JAR，独立生成 PostgreSQL、MinIO 临时凭据，使用 Compose
启动 Spring Boot、Nginx 反向代理、PostgreSQL、Redis、MinIO、mc 和模型替身。
Day 8 验证面试业务链路与 PDF。Day 9 核对 11 个异常与重试场景。
容器启动后继续检查 HTTP 业务状态和 Day 9 替身接口。等待超时会失败。
每个任务收尾回收临时容器与数据卷。交付范围是临时 API 测试环境，
未构建网页静态包，也没有发布到生产环境。

## 质量门禁与排查

1. [报告入口](run_report.py) 保留 pytest 失败退出码，失败时仍尝试生成单文件 Allure。
2. [门禁](ci_gate.py) 检查 JUnit 失败、错误、跳过、空跑、必测名称和 Allure 通过数量。
   Day 9 的必测名称取自 [场景表](data/faults.yaml)。按标记未选中的其他层用例不计为跳过。
3. 日志和 Actions 摘要可查看结果。下载当前任务的 artifact，解压打开 html/index.html。
   JUnit 用于机器读取，Day 9 的 evidence.jsonl 可定位重试次数和数据库结果。
   报告保留 14 天。只上传列出的报告文件，排除账号、环境文件和模型原始响应。
4. 如果尚未生成测试报告，先查构建、Compose 状态与就绪检查。矩阵关闭 fail-fast，
   一组失败时另一组仍能收集结果。若要强制禁止合并，需要在仓库规则中要求
   offline 和两个 integration 检查通过。工作流本身只控制任务执行和检查状态。

## 手动运行

工作流进入 GitHub 默认分支后，在 Actions 中选择 QA，再选择 Run workflow 和 suite。
在临时分支选择 failure-probe 可复现红灯，无需修改已提交样本。随后改选 regression，
对比两次运行的退出码、JUnit 和下游任务状态。不要把故意失败的检查当成回归通过。

仅 evaluation-live 使用仓库密钥 QA_EVAL_KEY 和变量 QA_EVAL_URL、QA_EVAL_MODEL。
地址为完整 HTTPS Chat Completions 接口。必须在默认分支显式选择 budget 为 30。
每份合成简历采样 3 次，最多 30 次请求。额度按请求计数，实际费用取决于 token。
真实评测对无效输出返回失败，MAE 等尚未校准的指标仅供分析。
其余任务无需付费模型密钥。请勿把本地 .env、账号文件或报告目录提交到仓库。

## 本机复现

在项目根目录安装 qa/requirements.txt 和 Allure CLI 2.46.1，准备 Java 21。
按 [Day 8、Day 9 部署说明](README.md) 启动对应环境，再执行以下命令。
本机命令复用已有环境，不会自动删除数据卷。

```powershell
python qa/run_report.py --gate
python -m qa.ci_gate day8
python qa/run_report.py --gate --day8
python -m qa.ci_gate day9
python qa/run_report.py --gate --day9
```

本机并行部署另一套 Day 8 时，可在 Compose 和测试进程中一起设置 QA_DAY8_PORT
和 QA_DAY8_APP_PORT，并使用独立的 Compose 项目名。QA_APP_JAR 可以指向
./app/build/day9/app.jar，默认使用原有 libs 路径。非默认端口单独保存测试账号。
不要在本机日常环境直接执行流水线的卷清理步骤。

## 2026-12-16 本地验收与面试复盘

| 验收项 | 结果 |
| --- | --- |
| actionlint 1.7.7 | 工作流静态检查通过 |
| 临时无效评分输入 | 74 通过，1 失败，退出码 1，保留 Allure |
| 恢复正常评分输入 | 75 通过，退出码 0 |
| 新建 28081 临时环境 | 空库注册、简历分析、三题面试、导出 PDF 通过，7 个容器与 3 个卷已回收 |
| 现有 Day 9 环境 | 11 项通过，JUnit 和 Allure 数量一致 |

本机使用 Windows、已构建的 JAR 和本地 Java 21 镜像验证。GitHub 托管 runner 的
Linux 构建、制品上传、分支规则及远端失败传播仍需在仓库中验证。

面试时可以演示一次错误评分样本如何让 pytest 返回非零退出码，解释为什么报告生成成功
也必须保留失败状态。再展示空库环境的面试报告，以及通过场景表发现缺失测试的方法。
