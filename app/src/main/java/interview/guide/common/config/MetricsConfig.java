package interview.guide.common.config;

import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.binder.MeterBinder;
import jakarta.persistence.EntityManagerFactory;
import lombok.extern.slf4j.Slf4j;
import org.hibernate.SessionFactory;
import org.hibernate.stat.Statistics;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.util.concurrent.atomic.AtomicReference;

/**
 * 应用指标配置
 * <p>
 * 注册 Hibernate 统计信息和缓存指标到 Micrometer，
 * 通过 /actuator/prometheus 暴露给 Prometheus 或直接查看。
 */
@Slf4j
@Configuration(proxyBeanMethods = false)
public class MetricsConfig {

    /**
     * 将 Hibernate Statistics 暴露为 Micrometer 指标。
     * 提供数据库 QPS、查询/事务计数等。
     */
    @Bean
    MeterBinder hibernateStatisticsMeterBinder(ObjectProvider<EntityManagerFactory> emfProvider) {
        return registry -> {
            EntityManagerFactory emf = emfProvider.getIfAvailable();
            if (emf == null) {
                log.warn("EntityManagerFactory 不可用，跳过 Hibernate 指标注册");
                return;
            }
            SessionFactory sessionFactory = emf.unwrap(SessionFactory.class);
            Statistics stats = sessionFactory.getStatistics();
            stats.setStatisticsEnabled(true);
            log.info("Hibernate 统计已启用，指标注册到 Micrometer");

            Gauge.builder("hibernate.queries.rate", stats,
                    s -> s.getQueryExecutionCount())
                .tag("type", "query")
                .tag("stat", "execution_count")
                .description("Hibernate 查询执行总数（累计）")
                .register(registry);

            Gauge.builder("hibernate.queries.rate", stats,
                    s -> (double) s.getQueryExecutionMaxTime())
                .tag("type", "query")
                .tag("stat", "max_execution_time_ms")
                .description("Hibernate 查询最大执行时间（毫秒）")
                .register(registry);

            Gauge.builder("hibernate.transactions", stats,
                    s -> s.getSuccessfulTransactionCount())
                .tag("stat", "successful_count")
                .description("成功提交的事务数（累计）")
                .register(registry);

            Gauge.builder("hibernate.transactions", stats,
                    s -> s.getTransactionCount() - s.getSuccessfulTransactionCount())
                .tag("stat", "failed_count")
                .description("失败回滚的事务数（累计）")
                .register(registry);

            Gauge.builder("hibernate.connections", stats,
                    s -> s.getConnectCount())
                .tag("stat", "connect_count")
                .description("数据库连接获取次数（累计）")
                .register(registry);

            Gauge.builder("hibernate.cache", stats,
                    s -> s.getSecondLevelCacheHitCount())
                .tag("region", "second_level")
                .tag("stat", "hit_count")
                .description("Hibernate 二级缓存命中数（累计）")
                .register(registry);

            Gauge.builder("hibernate.cache", stats,
                    s -> s.getSecondLevelCacheMissCount())
                .tag("region", "second_level")
                .tag("stat", "miss_count")
                .description("Hibernate 二级缓存未命中数（累计）")
                .register(registry);

            // Prepared statement 缓存
            Gauge.builder("hibernate.statements", stats,
                    s -> s.getPrepareStatementCount())
                .tag("stat", "prepared_count")
                .description("PreparedStatement 创建数（累计）")
                .register(registry);

            Gauge.builder("hibernate.statements", stats,
                    s -> s.getCloseStatementCount())
                .tag("stat", "closed_count")
                .description("Statement 关闭数（累计）")
                .register(registry);

            // Session 相关
            Gauge.builder("hibernate.sessions", stats,
                    s -> s.getSessionOpenCount())
                .tag("stat", "open_count")
                .description("Session 打开数（累计）")
                .register(registry);

            Gauge.builder("hibernate.sessions", stats,
                    s -> s.getSessionCloseCount())
                .tag("stat", "close_count")
                .description("Session 关闭数（累计）")
                .register(registry);

            log.info("Hibernate 指标注册完成: {} 个指标", 11);
        };
    }

    /**
     * 缓存命中率指标（由 RedisService 更新计数器）。
     * 使用 AtomicReference 存储当前命中/未命中计数，Gauge 实时读取。
     */
    @Bean
    CacheHitRatio cacheHitRatio() {
        return new CacheHitRatio();
    }

    /**
     * 缓存命中率持有者，供 RedisService 和 MeterBinder 共享状态
     */
    public static class CacheHitRatio {
        private final AtomicReference<CacheCounts> countsRef = new AtomicReference<>(new CacheCounts(0, 0));

        public record CacheCounts(long hits, long misses) {
            public double hitRatio() {
                long total = hits + misses;
                return total == 0 ? 1.0 : (double) hits / total;
            }

            public long total() {
                return hits + misses;
            }
        }

        public void recordHit() {
            CacheCounts current;
            CacheCounts updated;
            do {
                current = countsRef.get();
                updated = new CacheCounts(current.hits() + 1, current.misses());
            } while (!countsRef.compareAndSet(current, updated));
        }

        public void recordMiss() {
            CacheCounts current;
            CacheCounts updated;
            do {
                current = countsRef.get();
                updated = new CacheCounts(current.hits(), current.misses() + 1);
            } while (!countsRef.compareAndSet(current, updated));
        }

        public CacheCounts getCounts() {
            return countsRef.get();
        }
    }

    /**
     * 注册缓存命中率 Gauge 指标
     */
    @Bean
    MeterBinder cacheHitRatioMeterBinder(CacheHitRatio cacheHitRatio) {
        return registry -> {
            Gauge.builder("cache.redis.hit_ratio", cacheHitRatio,
                    c -> c.getCounts().hitRatio())
                .description("Redis 缓存命中率")
                .register(registry);

            Gauge.builder("cache.redis.total_requests", cacheHitRatio,
                    c -> c.getCounts().total())
                .description("Redis 缓存请求总数")
                .register(registry);

            Gauge.builder("cache.redis.hits", cacheHitRatio,
                    c -> c.getCounts().hits())
                .description("Redis 缓存命中次数")
                .register(registry);

            Gauge.builder("cache.redis.misses", cacheHitRatio,
                    c -> c.getCounts().misses())
                .description("Redis 缓存未命中次数")
                .register(registry);
        };
    }
}
