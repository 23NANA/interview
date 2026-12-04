package interview.guide.infrastructure.redis;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.redisson.api.RBloomFilter;
import org.redisson.api.RedissonClient;
import org.springframework.stereotype.Service;

/**
 * 布隆过滤器服务
 * <p>
 * 基于 Redisson RBloomFilter 的通用布隆过滤器封装。
 * 用于快速判断元素"一定不存在"，减少不必要的数据库查询。
 * 误判率可配置（默认 1%），自动在 Redis 中持久化。
 * <p>
 * 使用场景：
 * - 简历去重：快速判断文件 hash 是否从未出现过
 * - 缓存穿透防护：过滤不存在的数据 key
 * - 爬虫去重、推荐去重等
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class BloomFilterService {

    private final RedissonClient redissonClient;

    /**
     * 默认误判率 1%
     */
    private static final double DEFAULT_FALSE_PROBABILITY = 0.01;

    /**
     * 默认预期元素数量 10 万
     */
    private static final long DEFAULT_EXPECTED_INSERTIONS = 100_000L;

    /**
     * 获取或创建布隆过滤器（使用默认参数）
     * 如果 Redis 中已存在则直接返回，不重新初始化
     */
    public RBloomFilter<Object> getOrCreate(String name) {
        return getOrCreate(name, DEFAULT_EXPECTED_INSERTIONS, DEFAULT_FALSE_PROBABILITY);
    }

    /**
     * 获取或创建布隆过滤器（指定参数）
     * tryInit 仅在首次创建时生效，已存在的过滤器不会覆盖
     */
    public RBloomFilter<Object> getOrCreate(String name, long expectedInsertions, double falseProbability) {
        RBloomFilter<Object> filter = redissonClient.getBloomFilter(name);
        filter.tryInit(expectedInsertions, falseProbability);
        return filter;
    }

    /**
     * 判断元素是否可能存在
     *
     * @param name  过滤器名称
     * @param value 元素值
     * @return true=可能存在（有误判可能），false=一定不存在
     */
    public boolean mightContain(String name, Object value) {
        RBloomFilter<Object> filter = redissonClient.getBloomFilter(name);
        if (!filter.isExists()) {
            return false;
        }
        return filter.contains(value);
    }

    /**
     * 添加元素到过滤器（自动创建）
     *
     * @param name  过滤器名称
     * @param value 元素值
     * @return true 表示元素成功添加（或已存在）
     */
    public boolean add(String name, Object value) {
        RBloomFilter<Object> filter = getOrCreate(name);
        return filter.add(value);
    }

    /**
     * 添加元素到过滤器（不存在则用指定参数创建）
     */
    public boolean add(String name, Object value, long expectedInsertions, double falseProbability) {
        RBloomFilter<Object> filter = getOrCreate(name, expectedInsertions, falseProbability);
        return filter.add(value);
    }

    /**
     * 批量添加元素
     */
    public void addAll(String name, Iterable<?> values) {
        RBloomFilter<Object> filter = getOrCreate(name);
        values.forEach(filter::add);
    }

    /**
     * 删除过滤器（整个 Bloom filter 占用的 Key）
     */
    public boolean delete(String name) {
        RBloomFilter<Object> filter = redissonClient.getBloomFilter(name);
        return filter.delete();
    }

    /**
     * 获取过滤器已存储的元素数量
     */
    public long count(String name) {
        RBloomFilter<Object> filter = redissonClient.getBloomFilter(name);
        if (!filter.isExists()) {
            return 0;
        }
        return filter.count();
    }

    /**
     * 获取过滤器的预期元素数量
     */
    public long getExpectedInsertions(String name) {
        RBloomFilter<Object> filter = redissonClient.getBloomFilter(name);
        if (!filter.isExists()) {
            return 0;
        }
        return filter.getExpectedInsertions();
    }

    /**
     * 获取过滤器的误判率
     */
    public double getFalseProbability(String name) {
        RBloomFilter<Object> filter = redissonClient.getBloomFilter(name);
        if (!filter.isExists()) {
            return 0;
        }
        return filter.getFalseProbability();
    }

    // ==================== 预设过滤器名称常量 ====================

    /**
     * 简历文件 hash 去重过滤器
     */
    public static final String RESUME_HASH_FILTER = "bloom:resume:hash";

    /**
     * 面试会话 ID 过滤器（缓存穿透防护）
     */
    public static final String SESSION_ID_FILTER = "bloom:session:id";
}
