package interview.guide.common.ai;

import interview.guide.common.exception.BusinessException;
import interview.guide.modules.knowledgebase.RagChatController;
import interview.guide.modules.knowledgebase.model.RagChatDTO.SendMessageRequest;
import interview.guide.modules.knowledgebase.service.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.core.io.DefaultResourceLoader;
import reactor.core.publisher.Flux;

import java.time.Duration;
import java.util.List;
import java.util.UUID;
import java.util.stream.Stream;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class RagPrivacyTest {
    private final String marker = UUID.randomUUID().toString();

    static Stream<String> sensitiveErrors() {
        return Stream.of("邮箱 %s@example.invalid", "业务编号=%s", "query=%s&limit=1",
                "文件路径 /synthetic/%s.pdf", "上游错误\ntrace=%s", "会话ID：%s",
                "{\"question\":\"%s\"}", "向量查询失败\r\ninput=%s", "设备标识[%s]", "内部异常：%s🚧");
    }

    @ParameterizedTest
    @MethodSource("sensitiveErrors")
    void syncPrivateDetails(String pattern) throws Exception {
        checkSyncFailure(new IllegalStateException(pattern.formatted(marker)));
    }

    @ParameterizedTest
    @ValueSource(booleans = {false, true})
    void syncFailure(boolean business) throws Exception {
        RuntimeException failure = business ? new BusinessException(6004, marker)
                : new IllegalStateException(marker);
        checkSyncFailure(failure);
    }

    private void checkSyncFailure(RuntimeException failure) throws Exception {
        var counts = mock(KnowledgeBaseCountService.class);
        doThrow(failure).when(counts).updateQuestionCounts(List.of(1L));
        var service = new KnowledgeBaseQueryService(mock(ChatClient.Builder.class),
                mock(KnowledgeBaseVectorService.class), mock(KnowledgeBaseListService.class),
                counts, new KnowledgeBaseQueryProperties(), new DefaultResourceLoader());
        var error = assertThrows(BusinessException.class, () -> service.answerQuestion(1L, "QA"));
        assertEquals(6004, error.getCode());
        assertFalse(error.getMessage().contains(marker));
        assertTrue(error.getMessage().contains("错误编号"));
    }

    @Test void streamAndHistoryReceiveSameSafeError() {
        checkStream(marker, "partial");
    }

    @ParameterizedTest
    @MethodSource("sensitiveErrors")
    void streamPrivateDetails(String pattern) {
        checkStream(pattern.formatted(marker), "");
    }

    private void checkStream(String detail, String prefix) {
        var sessions = mock(RagChatSessionService.class);
        when(sessions.prepareStreamMessage(1L, "QA")).thenReturn(2L);
        Flux<String> before = prefix.isEmpty() ? Flux.empty() : Flux.just(prefix);
        when(sessions.getStreamAnswer(1L, "QA")).thenReturn(
                before.concatWith(Flux.error(new IllegalStateException(detail))));
        var events = new RagChatController(sessions)
                .sendMessageStream(1L, new SendMessageRequest("QA"))
                .collectList().block(Duration.ofSeconds(3));
        assertNotNull(events);
        assertEquals(prefix.isEmpty() ? 1 : 2, events.size());
        if (!prefix.isEmpty()) assertEquals(prefix, events.getFirst().data());
        String safe = events.getLast().data();
        assertTrue(safe.startsWith("【错误】"));
        assertFalse(safe.contains(marker));
        verify(sessions).completeStreamMessage(2L, prefix + safe);
    }
}
