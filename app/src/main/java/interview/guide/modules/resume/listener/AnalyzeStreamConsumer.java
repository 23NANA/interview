package interview.guide.modules.resume.listener;

import interview.guide.common.async.AbstractStreamConsumer;
import interview.guide.common.async.NonRetryableTaskException;
import interview.guide.common.constant.AsyncTaskStreamConstants;
import interview.guide.common.exception.BusinessException;
import interview.guide.common.exception.ErrorCode;
import interview.guide.common.model.AsyncTaskStatus;
import interview.guide.infrastructure.redis.RedisService;
import interview.guide.modules.interview.model.ResumeAnalysisResponse;
import org.redisson.api.RLock;
import org.springframework.beans.factory.annotation.Value;
import java.util.concurrent.TimeUnit;
import interview.guide.modules.resume.repository.ResumeRepository;
import interview.guide.modules.resume.service.ResumeGradingService;
import interview.guide.modules.resume.service.ResumePersistenceService;
import lombok.extern.slf4j.Slf4j;
import org.redisson.api.stream.StreamMessageId;
import org.springframework.stereotype.Component;

import java.util.Map;

/**
 * 简历分析 Stream 消费者
 * 负责从 Redis Stream 消费消息并执行 AI 分析
 */
@Slf4j
@Component
public class AnalyzeStreamConsumer extends AbstractStreamConsumer<AnalyzeStreamConsumer.AnalyzePayload> {

    private final ResumeGradingService gradingService;
    private final ResumePersistenceService persistenceService;
    private final ResumeRepository resumeRepository;

    public AnalyzeStreamConsumer(
        RedisService redisService,
        ResumeGradingService gradingService,
        ResumePersistenceService persistenceService,
        ResumeRepository resumeRepository
    ) {
        super(redisService);
        this.gradingService = gradingService;
        this.persistenceService = persistenceService;
        this.resumeRepository = resumeRepository;
    }

    record AnalyzePayload(Long resumeId, String content, String run) {}

    @Value("${app.resume.claim-idle-ms:10000}")
    private long idleMs;
    private StreamMessageId cursor = StreamMessageId.MIN;
    private long nextScan;

    @Override
    protected void recoverPending(String consumer) {
        long now = System.nanoTime();
        if (nextScan != 0 && now - nextScan < 0) {
            return;
        }
        nextScan = now + TimeUnit.SECONDS.toNanos(1);
        try {
            var stream = redisService().stringStream(streamKey());
            var page = stream.listPending(groupName(), cursor, StreamMessageId.MAX, 32);
            cursor = StreamMessageId.MIN;
            for (var entry : page) {
                var id = entry.getId();
                if (page.size() == 32) {
                    cursor = new StreamMessageId(id.getId0(), id.getId1() + 1);
                }
                if (entry.getIdleTime() < idleMs) {
                    continue;
                }
                var data = stream.range(id, id).get(id);
                if (data == null) {
                    // 已裁剪的记录无法重新处理，XCLAIM 会清除 Redis 7 的孤立 PEL。
                    stream.claim(groupName(), consumer, idleMs, TimeUnit.MILLISECONDS, id);
                    continue;
                }
                dispatch(id, data, consumer);
            }
        } catch (Exception e) {
            log.error("扫描待确认简历任务失败", e);
        }
    }

    @Override
    protected void processMessage(StreamMessageId id, Map<String, String> data) {
        dispatch(id, data, null);
    }

    private void dispatch(StreamMessageId id, Map<String, String> data, String claimant) {
        // 无固定租期的 Redisson 锁由 watchdog 自动续约。先拿锁再接管，避免抢走慢任务。
        RLock lock = redisService().getLock("resume:analysis:lock:" +
                data.get(AsyncTaskStreamConstants.FIELD_RESUME_ID));
        if (!lock.tryLock()) {
            return;
        }
        try {
            if (claimant != null) {
                var claimed = redisService().stringStream(streamKey())
                        .claim(groupName(), claimant, idleMs, TimeUnit.MILLISECONDS, id);
                if (!claimed.containsKey(id)) {
                    return;
                }
                log.info("接管简历消息: messageId={}", id);
            }
            super.processMessage(id, data);
        } finally {
            lock.unlock();
        }
    }

    @Override
    protected String taskDisplayName() {
        return "简历分析";
    }

    @Override
    protected String streamKey() {
        return AsyncTaskStreamConstants.RESUME_ANALYZE_STREAM_KEY;
    }

    @Override
    protected String groupName() {
        return AsyncTaskStreamConstants.RESUME_ANALYZE_GROUP_NAME;
    }

    @Override
    protected String consumerPrefix() {
        return AsyncTaskStreamConstants.RESUME_ANALYZE_CONSUMER_PREFIX;
    }

    @Override
    protected String threadName() {
        return "analyze-consumer";
    }

    @Override
    protected AnalyzePayload parsePayload(StreamMessageId messageId, Map<String, String> data) {
        String resumeIdStr = data.get(AsyncTaskStreamConstants.FIELD_RESUME_ID);
        String content = data.get(AsyncTaskStreamConstants.FIELD_CONTENT);
        if (resumeIdStr == null || content == null) {
            log.warn("消息格式错误，跳过: messageId={}", messageId);
            return null;
        }
        return new AnalyzePayload(Long.parseLong(resumeIdStr), content, data.getOrDefault("analysisRun", ""));
    }

    @Override
    protected String payloadIdentifier(AnalyzePayload payload) {
        return "resumeId=" + payload.resumeId();
    }

    @Override
    protected boolean begin(AnalyzePayload payload) {
        return persistenceService.transitionAnalysis(payload.resumeId(), payload.run(),
                AsyncTaskStatus.PROCESSING, null, null);
    }

    @Override
    protected void processBusiness(AnalyzePayload payload) {
        Long resumeId = payload.resumeId();
        if (!resumeRepository.existsById(resumeId)) {
            log.warn("简历已被删除，跳过分析任务: resumeId={}", resumeId);
            return;
        }

        ResumeAnalysisResponse analysis;
        try {
          analysis = gradingService.analyzeResume(payload.content());
        } catch (BusinessException e) {
          // 仅评分阶段已由 StructuredOutputInvoker 重试，后续写库异常仍由 Stream 重试。
          throw new NonRetryableTaskException(
            ErrorCode.RESUME_ANALYSIS_FAILED, "AI 简历评分失败，请稍后重新分析", e
          );
        }
        persistenceService.transitionAnalysis(resumeId, payload.run(),
                AsyncTaskStatus.COMPLETED, null, analysis);
    }

    @Override
    protected void markCompleted(AnalyzePayload payload) {
        // 已与分析结果一起提交。
    }

    @Override
    protected void markFailed(AnalyzePayload payload, String error) {
        persistenceService.transitionAnalysis(payload.resumeId(), payload.run(),
                AsyncTaskStatus.FAILED, error, null);
    }

    @Override
    protected void retryMessage(AnalyzePayload payload, int retryCount) {
        Long resumeId = payload.resumeId();
        String content = payload.content();
        try {
            Map<String, String> message = Map.of(
                AsyncTaskStreamConstants.FIELD_RESUME_ID, resumeId.toString(),
                AsyncTaskStreamConstants.FIELD_CONTENT, content,
                "analysisRun", payload.run(),
                AsyncTaskStreamConstants.FIELD_RETRY_COUNT, String.valueOf(retryCount)
            );

            redisService().streamAdd(
                AsyncTaskStreamConstants.RESUME_ANALYZE_STREAM_KEY,
                message,
                AsyncTaskStreamConstants.STREAM_MAX_LEN
            );
            log.info("简历分析任务已重新入队: resumeId={}, retryCount={}", resumeId, retryCount);

        } catch (Exception e) {
            log.error("重试入队失败: resumeId={}, error={}", resumeId, e.getMessage(), e);
            markFailed(payload, truncateError("重试入队失败: " + e.getMessage()));
        }
    }
}
