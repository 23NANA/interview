# 用户登录与旧数据迁移

## 新部署

全新数据库由 JPA 创建 `users` 表和各业务表的 `owner_id` 字段。启动 Redis、PostgreSQL、
MinIO 和应用后，访问 `/register` 创建首个账号。

生产环境必须通过 HTTPS 访问，并配置：

```env
APP_SESSION_COOKIE_SECURE=true
APP_SESSION_TIMEOUT=7d
CORS_ALLOWED_ORIGINS=https://your-domain.example
```

## 已有数据迁移

已有数据库不能直接给存量业务表添加非空 `owner_id`。发布新版本前应先备份数据库，创建
迁移用户，再将旧数据归属到该用户。下面的 SQL 仅作为执行顺序示例，正式执行时需使用
实际生成的用户 ID 和 BCrypt 密码哈希：

```sql
-- 1. 创建迁移用户后记录其 id，例如 1。
-- 2. 先以允许 NULL 的方式添加字段。
ALTER TABLE resumes ADD COLUMN IF NOT EXISTS owner_id bigint;
ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS owner_id bigint;
ALTER TABLE knowledge_bases ADD COLUMN IF NOT EXISTS owner_id bigint;
ALTER TABLE rag_chat_sessions ADD COLUMN IF NOT EXISTS owner_id bigint;
ALTER TABLE interview_schedules ADD COLUMN IF NOT EXISTS owner_id bigint;

-- 3. 将存量数据归到迁移用户。
UPDATE resumes SET owner_id = 1 WHERE owner_id IS NULL;
UPDATE interview_sessions SET owner_id = 1 WHERE owner_id IS NULL;
UPDATE knowledge_bases SET owner_id = 1 WHERE owner_id IS NULL;
UPDATE rag_chat_sessions SET owner_id = 1 WHERE owner_id IS NULL;
UPDATE interview_schedules SET owner_id = 1 WHERE owner_id IS NULL;
UPDATE voice_interview_sessions SET user_id = '1'
WHERE user_id IS NULL OR user_id = 'default';

-- 4. 确认无 NULL 后再设置非空约束。
ALTER TABLE resumes ALTER COLUMN owner_id SET NOT NULL;
ALTER TABLE interview_sessions ALTER COLUMN owner_id SET NOT NULL;
ALTER TABLE knowledge_bases ALTER COLUMN owner_id SET NOT NULL;
ALTER TABLE rag_chat_sessions ALTER COLUMN owner_id SET NOT NULL;
ALTER TABLE interview_schedules ALTER COLUMN owner_id SET NOT NULL;

-- 5. 原 file_hash 全局唯一约束需删除，再建立用户维度联合唯一索引。
CREATE UNIQUE INDEX IF NOT EXISTS uk_resume_owner_hash
  ON resumes(owner_id, file_hash);
CREATE UNIQUE INDEX IF NOT EXISTS uk_kb_owner_hash
  ON knowledge_bases(owner_id, file_hash);
```

不同历史数据库中的旧约束名称可能不同，应先通过 PostgreSQL 系统表确认名称，再删除旧的
`file_hash` 唯一约束。不要未经备份直接执行迁移。
