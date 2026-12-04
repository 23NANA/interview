-- 单维度限流脚本
-- 基于滑动时间窗口的单维度原子限流，由切面逐条调用实现多维度限流
--
-- 使用 redis.call("TIME") 获取 Redis 服务端时间戳，确保多实例下时间一致，
-- 消除应用服务器时钟偏差对限流精度的影响。

-- 参数说明：
-- KEYS[1]: 限流维度键（含 Hash Tag，确保集群模式路由到同一 Slot）
-- ARGV[1]: 申请令牌数
-- ARGV[2]: 时间窗口（毫秒）
-- ARGV[3]: 最大令牌数（窗口内允许的总数）
-- ARGV[4]: 请求唯一标识

local key = KEYS[1]
local permits = tonumber(ARGV[1])
local interval = tonumber(ARGV[2])
local max_tokens = tonumber(ARGV[3])
local request_id = ARGV[4]

-- 获取 Redis 服务器当前时间（秒 + 微秒），转换为毫秒
-- 所有实例共用同一切片时间戳，解决多实例时钟偏差问题
local redis_time = redis.call("TIME")
local now_ms = tonumber(redis_time[1]) * 1000 + math.floor(tonumber(redis_time[2]) / 1000)

local value_key = key .. ":value"
local permits_key = key .. ":permits"

-- 获取当前可用令牌
-- 键不存在时初始化为 max_tokens
local current_val = tonumber(redis.call("get", value_key)) or max_tokens

-- 回收窗口外过期的令牌
local expired_values = redis.call("zrangebyscore", permits_key, 0, now_ms - interval)
if #expired_values > 0 then
    local expired_count = 0
    for _, v in ipairs(expired_values) do
        local p = tonumber(string.match(v, ":(%d+)$"))
        if p then
            expired_count = expired_count + p
        end
    end

    redis.call("zremrangebyscore", permits_key, 0, now_ms - interval)
    current_val = math.min(max_tokens, current_val + expired_count)
end

-- 检查可用令牌是否充足
if current_val < permits then
    return 0
end

-- 扣减令牌并记录本次请求到有序集合
local permit_record = request_id .. ":" .. permits
redis.call("zadd", permits_key, now_ms, permit_record)
redis.call("set", value_key, current_val - permits)

-- 设置过期时间（窗口的2倍，至少1秒），避免残留数据堆积
local expire_time = math.ceil(interval * 2 / 1000)
if expire_time < 1 then expire_time = 1 end
redis.call("expire", value_key, expire_time)
redis.call("expire", permits_key, expire_time)

return 1
