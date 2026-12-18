# Day 13 · 本地测试工作台

在 interview-guide 根目录运行。首次安装需要 Python、Docker Desktop、Node 和 Allure CLI。
已有环境可直接执行最后一行。React 18 读取 frontend/node_modules 下的 UMD 文件。

```powershell
python -m pip install -r qa/requirements.txt -r qa/dashboard/requirements.txt
python -m pip install --target qa/.venv/load -r qa/performance/requirements.txt
npm ci --prefix frontend
pwsh -File qa/start-dashboard.ps1
```

打开 http://127.0.0.1:20130 。FastAPI 在宿主机执行已有命令，PostgreSQL 16
通过 compose.day13.yml 启动，端口 25432。凭据保存在忽略目录 qa/.venv，
保留数据库卷时也要保留 dashboard-password。仅供本机单人使用，不要对外转发。
启动单进程即可。关闭时先等任务完成，再用 Ctrl+C 停止前台服务。

- 新建任务时选择离线、面试、故障、AI 回放或性能测试。后三个 Docker 业务场景中，
  面试使用 Day 8，故障和性能使用 Day 9。按 README 预先启动对应环境。
- 单工作线程按编号执行，重复提交相同套件返回 409。上限 15 分钟。
  详情按轮询显示日志末尾 32000 字符。服务重启后未结束的运行标记为中断。
- 用例由 pytest 代码维护，页面可按名称搜索及星标关注。执行粒度为套件。
  性能可选 2、4、8 并发。AI 仅运行 Day 10 合成回放。
- 启动时导入 qa/reports 中具有 JUnit 和 HTML 或专项指标和 HTML 的历史目录。
  数据库存储任务与用例，原报告仍在本地文件系统。请保留对应目录。
  通过率按最近 300 条中有判定的任务计算，包含失败演练，回放完成不代表评分合格。

面试演示可先展示失败演练和恢复记录，打开详情定位 test_saved_outputs，再提交离线回归，
查看执行日志、用例明细和 Allure。解释为何共用同一 Redis 消费组的故障测试和
压测需要串行，以及为什么平台仅允许预定义命令。
