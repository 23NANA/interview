package interview.guide.modules.knowledgebase.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.document.Document;
import org.springframework.core.io.DefaultResourceLoader;

import java.util.ArrayList;
import java.util.List;
import java.util.stream.Stream;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class MultiPartRetrievalTest {
    private static final String QUESTION = "请问订单系统的重试间隔与结算系统的超时阈值分别是多少？";
    private static final Document ORDER = new Document("订单系统：重试间隔 30 秒");
    private static final Document INVOICE = new Document("结算系统：超时阈值 15 秒");
    private static final Document OTHER = new Document("订单系统的超时阈值为 60 秒");

    static Stream<Arguments> frozenCases() throws Exception {
        var resource = MultiPartRetrievalTest.class.getResource("/cross-document.json");
        assertNotNull(resource);
        JsonNode snapshot = new ObjectMapper().readTree(resource);
        var rows = Stream.<Arguments>builder();
        assertEquals(25, snapshot.get("cases").size());
        for (var item : snapshot.get("cases")) {
            List<Document> candidates = new ArrayList<>();
            for (var id : item.get("candidates")) {
                String text = snapshot.get("documents").get(id.asText()).asText();
                candidates.add(Document.builder().id(id.asText()).text(text).build());
            }
            rows.add(Arguments.of(item.get("id").asText(), item, candidates));
        }
        return rows.build();
    }

    @DisplayName("回放百炼向量候选，检查最终三条是否含全部标注证据")
    @ParameterizedTest(name = "{0}")
    @MethodSource("frozenCases")
    void frozenTopThree(String id, JsonNode item, List<Document> candidates) {
        var plan = MultiPartRetrieval.plan(item.get("question").asText(), 3, true);
        assertEquals(plan.candidateCount(), candidates.size());
        var selected = plan.select(candidates).stream().map(Document::getId).toList();
        assertEquals(3, selected.stream().distinct().count());
        assertEquals(2, item.get("expected").size());
        for (var expected : item.get("expected")) {
            assertTrue(selected.contains(expected.asText()), id + " 缺失 " + expected);
        }
    }

    @Test
    @DisplayName("按对象和属性找齐证据，剩余名额沿用向量排序")
    void pairedEvidence() {
        var plan = MultiPartRetrieval.plan(QUESTION, 3, true);
        assertEquals(9, plan.candidateCount());
        var candidates = List.of(OTHER, ORDER, new Document("超时阈值"), INVOICE);
        assertEquals(List.of(ORDER, INVOICE, OTHER), plan.select(candidates));
    }

    @Test
    @DisplayName("旧英文双证据问题支持跨项目及大小写差异")
    void englishFields() {
        var plan = MultiPartRetrieval.plan("Cedar region 与 Atlas quota 分别是什么？", 2, true);
        var first = new Document("Cedar region: east.");
        var second = new Document("Atlas quota: 80GB.");
        assertEquals(List.of(first, second), plan.select(List.of(
                new Document("Cedar quota: 64GB."), second, first)));
    }

    @Test
    @DisplayName("一段包含两项时只选一次；无匹配时保留原序")
    void duplicateAndMissing() {
        var both = new Document(ORDER.getText() + "。" + INVOICE.getText());
        var plan = MultiPartRetrieval.plan(QUESTION, 2, true);
        assertEquals(List.of(both, OTHER), plan.select(List.of(OTHER, both, INVOICE)));
        var extra = new Document("降级手册");
        assertEquals(List.of(OTHER, extra), plan.select(List.of(OTHER, extra, new Document("目录"))));
        assertEquals(List.of(), plan.select(List.of()));
    }

    @ParameterizedTest
    @ValueSource(strings = {"什么是消息队列？", "如何维护用户和订单？", "请列出光和热的区别", "甲方、乙方、丙方分别负责什么？"})
    @DisplayName("单问题和超过名额的并列项维持原候选数量")
    void ordinaryQuestion(String question) {
        assertEquals(2, MultiPartRetrieval.plan(question, 2, true).candidateCount());
    }

    @Test
    @DisplayName("候选数有界，关闭开关或只取第一名时保持旧策略")
    void limits() {
        assertEquals(3, MultiPartRetrieval.plan(QUESTION, 3, false).candidateCount());
        assertEquals(1, MultiPartRetrieval.plan(QUESTION, 1, true).candidateCount());
        assertEquals(32, MultiPartRetrieval.plan(QUESTION, 15, true).candidateCount());
        assertEquals(40, MultiPartRetrieval.plan(QUESTION, 40, true).candidateCount());
        assertEquals(3, MultiPartRetrieval.plan("题".repeat(513)+QUESTION, 3, true).candidateCount());
    }

    @ParameterizedTest
    @ValueSource(booleans = {false, true})
    @DisplayName("同步和流式路径使用原问题、相同的知识库范围及阈值，空检索不调用模型")
    void scopeAndThreshold(boolean streaming) throws Exception {
        var vectors = mock(KnowledgeBaseVectorService.class);
        var counts = mock(KnowledgeBaseCountService.class);
        var builder = mock(ChatClient.Builder.class);
        var chat = mock(ChatClient.class);
        when(builder.build()).thenReturn(chat);
        var properties = new KnowledgeBaseQueryProperties();
        properties.getSearch().setTopkLong(3);
        var service = new KnowledgeBaseQueryService(builder, vectors, mock(KnowledgeBaseListService.class),
                counts, properties, new DefaultResourceLoader());
        var ids = List.of(10L, 88L);
        var text = streaming ? service.answerQuestionStream(ids, QUESTION).blockLast()
                             : service.answerQuestion(ids, QUESTION);
        assertNotNull(text);
        assertTrue(text.contains("未检索到"));
        var order = inOrder(counts, vectors);
        order.verify(counts).updateQuestionCounts(ids);
        order.verify(vectors).similaritySearch(QUESTION, ids, 9, 0.28);
        verifyNoMoreInteractions(vectors);
        verifyNoInteractions(chat);
    }
}
