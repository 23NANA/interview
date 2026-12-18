# Day 15 · RAG 知识库专项测试

**RAG-01 已关闭（2026-12-17）。** [修复后报告](reports/day15-20261217-195350-309177/index.html)
和 [逐题证据](reports/day15-20261217-195350-309177/result.json) 保存在本机。
Docker 专项 13/13 通过，退出码 0。6 份短文档各 1 块，长文档 5 块，
接口和 pgvector 逐份一致。两轮共 40 次问答，召回率、答对数和拒答数均与修复前一致。
跨账号隔离、异常上传和删除检查通过，临时环境已回收。

## 怎么复跑

在 interview-guide 根目录使用已安装 QA 依赖的 Python、JDK 21 和 Docker Compose
（支持 !override）。确保本机端口 21580、21589 空闲。

```powershell
.\gradlew.bat -I qa/day9.init.gradle :app:bootJar
.\gradlew.bat -I qa/day15.init.gradle :app:test --tests "*KnowledgeBaseVectorServiceTest"
python qa/run_report.py --gate
python -m qa.rag
```

本次复用 Day 14 的测试 JAR 和本地 Java 21 镜像，运行前设置
`$env:QA_JRE_IMAGE="neo4j:5.26"`。脚本仅启动应用及依赖，使用随机 Compose 项目和临时账号，
切换 K 时保留数据库，结束时回收本轮容器和卷。不要以 python -O 运行，避免关闭断言。
离线门禁与 Docker 专项独立，后者遇到失败返回非零。报告位于
`qa/reports/day15-20261216-225018-660751/index.html`，同目录 result.json 保存原始证据。

## 验证设计

- [标注集](data/rag.yaml) 包含 6 份 PDF、DOCX、TXT 合成资料与 20 道题。
  另传一份长文本验证切分，查询仅指定前 6 个 ID。等待 Redis Stream 异步处理完成，
  按 kb_id 对照 pgvector 内容、维度、数量和列表。再测非法文件、跨账号访问与删除。
- 后端、PostgreSQL、Redis、对象存储均运行在 Docker。关闭问题改写，
  固定默认阈值 0.12，仅改变 K。向量使用 1024 维英文词哈希，回答按键值抽取。
  替身只读请求，不读答案。应用启动时另有语音服务连接返回 401，未参与问答。
- 每份短资料只对应一条向量。按提示词上下文中的唯一标记还原文档顺序，
  通过 ids 映射到真实知识库 ID。此顺序反映送入生成器的材料，无法观察更早的候选集。
- 12 道直接题和 4 道跨文档题按题宏平均。Recall 为命中相关文档数除以标注数，
  Precision 分母为 K，MRR 取首个相关位置的倒数再平均。4 道资料不足题单算拒答。
  答案按事实词集合判等，另查输出词是否来自上下文。规则仅适用于本合成数据。
- [专项断言](rag/checks.py) 检查返回数量、拒答、依据以及 Top-3 相比 Top-1
  的召回和答对数是否下降。留出题 11、12、16、20 单列，不参与调参。

## 2026-12-16 实测

| K | Recall | Precision | MRR | 可答题正确 | 正确拒答 | 留出可答题正确 |
|---|---|---|---|---|---|---|
| 1 | 87.50% | 100% | 1 | 12/16 | 4/4 | 2/3 |
| 3 | 100% | 41.67% | 1 | 16/16 | 4/4 | 3/3 |

两组均无上下文之外的回答词。K 增大带来了更多无关材料。样本小且有同分候选，
复跑排名可能变化，不能据此选择线上最优 K 或推断真实大模型质量。

### 面试复盘

1. 第 13 题同时问 Atlas 容量和副本数。Top-1 只有 DOC01，得到 80GB。
   用标注文档重放同一抽取函数得到 80GB 和 three。Top-3 实际返回 DOC01、
   DOC02、DOC04，补齐答案。MRR 两轮都是 1，单看首个命中会漏掉证据缺失。
2. 留出题 16 同时问 Cedar 地区和 Atlas 容量。Top-1 只给出 80GB。
   金标重放恢复 east，Top-3 返回 DOC01、DOC06、DOC05，也恢复 east。
   两例都能定位到检索覆盖不足。第 20 题两轮均无片段，由后端直接拒答。

## RAG-01 · 2026-12-16 修复前证据

专项 12/13 通过。7 份资料全部 COMPLETED 后，GET /api/knowledgebase/list
返回的 chunkCount 均为 0。按下列 SQL 对照，本轮 ID 1 至 6 各有 1 条，ID 7 有 5 条。

```sql
SELECT metadata->>'kb_id' AS kb, count(*) FROM vector_store GROUP BY 1 ORDER BY 1;
```

根因是 KnowledgeBaseVectorService.vectorizeAndStore 只将分块数用于分批和日志，
VectorizeStreamConsumer 单独更新完成状态，未写回实体 chunkCount。

## 2026-12-17 修复与验证

所有批次写入成功后，在同一事务中通过 JPA 托管实体覆盖 chunkCount、清空错误并标记
COMPLETED。消费者不再重复保存完成状态。历史数据需重新向量化或单独校正，本次未改存量数据。

修复版 JAR 的 SHA-256 为
`6c6a94f32009633256a582bd06ad5e04fd6b59d73d80eb677c5021046662faae`。
向量服务单测 23/23 通过，覆盖多批次计数和写入失败时不覆盖原值。
默认测试编译受语音模块旧 RolePrompt 引用阻塞，day15.init.gradle 仅在指定时隔离该测试类。
