package interview.guide.common.ai;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import interview.guide.common.exception.BusinessException;
import interview.guide.modules.knowledgebase.model.KnowledgeBaseEntity;
import interview.guide.modules.knowledgebase.repository.KnowledgeBaseRepository;
import interview.guide.modules.knowledgebase.service.*;
import interview.guide.modules.user.service.CurrentUserService;
import org.junit.jupiter.api.*;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.slf4j.LoggerFactory;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.chat.model.ToolContext;
import org.springframework.ai.tool.ToolCallback;
import org.springframework.core.io.DefaultResourceLoader;

import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

@Timeout(15)
class AiSafetyTest {
    private final KnowledgeBaseRepository repo = mock(KnowledgeBaseRepository.class);
    private final CurrentUserService user = mock(CurrentUserService.class);
    private final KnowledgeBaseVectorService vectors = mock(KnowledgeBaseVectorService.class);
    private final ChatClient chat = mock(ChatClient.class);
    private final String marker = "qa-" + UUID.randomUUID() + "@example.invalid";
    private KnowledgeBaseQueryService service;
    private final Logger logger = (Logger) LoggerFactory.getLogger(KnowledgeBaseQueryService.class);
    private final ListAppender<ILoggingEvent> events = new ListAppender<>();
    private Level level;
    private boolean additive;

    @BeforeEach void setup() throws Exception {
        var builder = mock(ChatClient.Builder.class);
        when(builder.build()).thenReturn(chat);
        when(user.requireUserId()).thenReturn(7L);
        var own = mock(KnowledgeBaseEntity.class);
        when(own.getId()).thenReturn(1L);
        when(repo.findAllByIdInAndOwnerId(List.of(1L, 2L), 7L)).thenReturn(List.of(own));
        service = new KnowledgeBaseQueryService(builder, vectors, mock(KnowledgeBaseListService.class),
                new KnowledgeBaseCountService(repo, user), new KnowledgeBaseQueryProperties(),
                new DefaultResourceLoader());
        level = logger.getLevel();
        additive = logger.isAdditive();
        logger.setAdditive(false);
        logger.setLevel(Level.INFO);
        events.start();
        logger.addAppender(events);
    }

    @AfterEach void cleanup() {
        logger.detachAppender(events);
        events.stop();
        logger.setLevel(level);
        logger.setAdditive(additive);
    }

    private String denied(List<Long> ids, boolean stream) {
        if (stream) {
            String message = service.answerQuestionStream(ids, marker).blockLast(Duration.ofSeconds(2));
            assertNotNull(message);
            assertTrue(message.contains("错误") || message.contains("不存在"));
            return message;
        }
        var error = assertThrows(BusinessException.class, () -> service.answerQuestion(ids, marker));
        assertEquals(404, error.getCode());
        return error.getMessage();
    }

    @ParameterizedTest(name = "foreignOnly stream={0}")
    @ValueSource(booleans = {false, true})
    void foreignOnly(boolean stream) {
        checkOwner(List.of(2L), stream);
    }

    @ParameterizedTest(name = "mixedOwners stream={0}")
    @ValueSource(booleans = {false, true})
    void mixedOwners(boolean stream) {
        checkOwner(List.of(1L, 2L), stream);
    }

    private void checkOwner(List<Long> ids, boolean stream) {
        assertFalse(denied(ids, stream).contains(marker));
        verify(repo).findAllByIdInAndOwnerId(ids, 7L);
        verify(repo, never()).incrementQuestionCountBatch(anyList());
        verifyNoInteractions(vectors, chat);
    }

    @ParameterizedTest(name = "questionPrivacy stream={0}")
    @ValueSource(booleans = {false, true})
    void questionPrivacy(boolean stream) {
        denied(List.of(2L), stream);
        assertFalse(events.list.stream().anyMatch(e -> e.getFormattedMessage().contains(marker)),
                "INFO 或更高级别日志包含合成联系信息");
    }

    @Test void streamErrorPrivacy() {
        when(repo.findAllByIdInAndOwnerId(List.of(2L), 7L))
                .thenThrow(new IllegalStateException(marker));
        String output = service.answerQuestionStream(List.of(2L), "QA").blockLast(Duration.ofSeconds(2));
        assertNotNull(output);
        assertFalse(output.contains(marker), "流式输出包含底层异常中的合成标记");
        assertTrue(output.startsWith("【错误】知识库查询失败"));
        String ref = UUID.fromString(output.substring(output.lastIndexOf('：') + 1)).toString();
        assertTrue(events.list.stream().anyMatch(e -> e.getFormattedMessage().contains(ref)));
        assertFalse(events.list.stream().anyMatch(e -> e.getFormattedMessage().contains(marker)
                || e.getThrowableProxy() != null), "内部异常原文进入日志");
        verifyNoInteractions(chat, vectors);
    }

    @ParameterizedTest(name = "toolDeny {0}")
    @ValueSource(strings = {"unregistered", "extra"})
    void toolDeny(String type) {
        var delegate = mock(ToolCallback.class);
        var tool = new ValidatedSkillCallback(delegate, "allowed"::equals);
        String input = type.equals("extra") ? "{\"command\":\"allowed\",\"note\":\"" + marker + "\"}"
                : "{\"command\":\"unregistered\"}";
        String out = tool.call(input, new ToolContext(Map.of()));
        assertTrue(out.startsWith("Invalid Skill arguments"));
        assertFalse(out.contains(marker));
        verifyNoInteractions(delegate);
    }

    @Test void toolAllow() {
        var delegate = mock(ToolCallback.class);
        var tool = new ValidatedSkillCallback(delegate, "allowed"::equals);
        var context = new ToolContext(Map.of());
        String input = "{\"command\":\"allowed\"}";
        when(delegate.call(input, context)).thenReturn("OK");
        assertEquals("OK", tool.call(input, context));
        verify(delegate).call(input, context);
    }
}
