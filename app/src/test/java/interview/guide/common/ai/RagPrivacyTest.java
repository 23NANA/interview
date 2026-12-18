package interview.guide.common.ai;

import interview.guide.common.exception.BusinessException;
import interview.guide.modules.knowledgebase.RagChatController;
import interview.guide.modules.knowledgebase.model.RagChatDTO.SendMessageRequest;
import interview.guide.modules.knowledgebase.service.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.core.io.DefaultResourceLoader;
import reactor.core.publisher.Flux;

import java.time.Duration;
import java.util.List;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class RagPrivacyTest {
    private final String marker = UUID.randomUUID().toString();

    @ParameterizedTest
    @ValueSource(booleans = {false, true})
    void syncFailure(boolean business) throws Exception {
        var counts = mock(KnowledgeBaseCountService.class);
        RuntimeException failure = business ? new BusinessException(6004, marker)
                : new IllegalStateException(marker);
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
        var sessions = mock(RagChatSessionService.class);
        when(sessions.prepareStreamMessage(1L, "QA")).thenReturn(2L);
        when(sessions.getStreamAnswer(1L, "QA")).thenReturn(
                Flux.just("partial").concatWith(Flux.error(new IllegalStateException(marker))));
        var events = new RagChatController(sessions)
                .sendMessageStream(1L, new SendMessageRequest("QA"))
                .collectList().block(Duration.ofSeconds(3));
        assertNotNull(events);
        assertEquals(2, events.size());
        assertEquals("partial", events.getFirst().data());
        String safe = events.getLast().data();
        assertTrue(safe.startsWith("【错误】"));
        assertFalse(safe.contains(marker));
        verify(sessions).completeStreamMessage(2L, "partial" + safe);
    }
}
