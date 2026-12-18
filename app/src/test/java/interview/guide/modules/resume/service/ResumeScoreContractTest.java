package interview.guide.modules.resume.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import interview.guide.common.ai.StructuredOutputInvoker;
import interview.guide.common.ai.StructuredOutputProperties;
import interview.guide.common.exception.BusinessException;
import interview.guide.common.model.AsyncTaskStatus;
import interview.guide.modules.interview.model.ResumeAnalysisResponse;
import interview.guide.modules.resume.model.ResumeEntity;
import interview.guide.modules.resume.repository.ResumeAnalysisRepository;
import interview.guide.modules.resume.repository.ResumeRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.chat.messages.AssistantMessage;
import org.springframework.ai.chat.model.*;
import org.springframework.ai.chat.prompt.Prompt;
import org.springframework.core.io.DefaultResourceLoader;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.HashSet;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class ResumeScoreContractTest {
    private static final String GOOD = """
        {"overallScore":100,"scoreDetail":{"projectScore":40,"skillMatchScore":20,
        "contentScore":15,"structureScore":15,"expressionScore":10},"summary":"ok","strengths":[],
        "suggestions":[{"category":"项目","priority":"高","issue":"i","recommendation":"r"}]}
        """;
    private final ResumeGradingService.ScoreConverter converter = new ResumeGradingService.ScoreConverter();

    @ParameterizedTest
    @CsvSource({"overallScore,100","projectScore,40","skillMatchScore,20","contentScore,15",
            "structureScore,15","expressionScore,10"})
    void boundaries(String field, int limit) {
        String key = "\"" + field + "\":";
        String original = key + limit;
        converter.convert(GOOD);
        converter.convert(GOOD.replace(original, key + "0"));
        for (String bad : List.of("-1", "" + (limit+1), "null", "1.1", "\"1\"", "true")) {
            assertThrows(RuntimeException.class, () -> converter.convert(GOOD.replace(original, key + bad)), bad);
        }
        assertThrows(RuntimeException.class, () -> converter.convert(GOOD.replace(key, "\"missing\":")));
    }

    @Test void invalidScoreCannotBePersisted() {
        var resumes = mock(ResumeRepository.class);
        var analyses = mock(ResumeAnalysisRepository.class);
        var service = new ResumePersistenceService(resumes, analyses, null, null, null, null);
        var resume = new ResumeEntity();
        resume.setAnalysisRun("current");
        resume.setAnalyzeStatus(AsyncTaskStatus.PROCESSING);
        when(resumes.findLockedById(1L)).thenReturn(java.util.Optional.of(resume));
        var invalid = new ResumeAnalysisResponse(80,
                new ResumeAnalysisResponse.ScoreDetail(10, 10, 15, 11, 34),
                "summary", List.of(), List.of(), "test");
        var error = assertThrows(IllegalArgumentException.class, () -> service.transitionAnalysis(
                1L, "current", AsyncTaskStatus.COMPLETED, null, invalid));
        assertTrue(error.getMessage().contains("expressionScore"));
        verifyNoInteractions(analyses);
        assertEquals(AsyncTaskStatus.PROCESSING, resume.getAnalyzeStatus());
    }

    @Test void computeTotalFromValidatedComponents() throws Exception {
        ChatModel model = mock(ChatModel.class);
        when(model.call(any(Prompt.class))).thenReturn(reply(GOOD.replace("100", "48")));
        var service = new ResumeGradingService(ChatClient.builder(model),
                new StructuredOutputInvoker(new StructuredOutputProperties(), null),
                new ResumeAnalysisProperties(), new DefaultResourceLoader());
        assertEquals(100, service.analyzeResume("test").overallScore());
        verify(model).call(any(Prompt.class));
    }

    @Test
    @EnabledIfEnvironmentVariable(named="QA_ACCURACY_REPLAY", matches=".+")
    void verifyAccuracyReportAgainstService() throws Exception {
        var folder = Path.of(System.getenv("QA_ACCURACY_REPLAY"));
        var json = new ObjectMapper();
        var expected = json.readTree(Files.readString(folder.resolve("accuracy.json")))
                .get("after").get("samples");
        var rows = Files.readAllLines(folder.resolve("outputs.jsonl"));
        assertEquals(30, rows.size());
        ChatModel model = mock(ChatModel.class);
        var service = new ResumeGradingService(ChatClient.builder(model),
                new StructuredOutputInvoker(new StructuredOutputProperties(), null),
                new ResumeAnalysisProperties(), new DefaultResourceLoader());
        for (var line : rows) {
            var row = json.readTree(line);
            var scores = expected.get(row.get("id").asText()).get("scores");
            when(model.call(any(Prompt.class))).thenReturn(reply(row.get("output").toString()));
            assertEquals(scores.get(row.get("repeat").asInt()-1).asInt(),
                    service.analyzeResume("replay").overallScore());
        }
        verify(model, times(30)).call(any(Prompt.class));
    }

    @Test void invalidSuggestions() {
        for (String bad : List.of(GOOD.replace("项目", "表达"), GOOD.replace("高", "紧急"),
                GOOD.replace("\"r\"", "\" \""))) {
            assertThrows(IllegalArgumentException.class, () -> converter.convert(bad));
        }
    }

    private ChatResponse reply(String json) {
        return new ChatResponse(List.of(new Generation(new AssistantMessage(json))));
    }

    @ParameterizedTest
    @CsvSource({"true","false"})
    void retry(boolean repaired) throws Exception {
        ChatModel model = mock(ChatModel.class);
        var bad = reply(GOOD.replace("项目", "表达"));
        when(model.call(any(Prompt.class))).thenReturn(bad, repaired ? reply(GOOD) : bad);
        var service = new ResumeGradingService(ChatClient.builder(model),
                new StructuredOutputInvoker(new StructuredOutputProperties(), null),
                new ResumeAnalysisProperties(), new DefaultResourceLoader());
        if (repaired) assertEquals(100, service.analyzeResume("test").overallScore());
        else assertThrows(BusinessException.class, () -> service.analyzeResume("test"));
        verify(model, times(2)).call(any(Prompt.class));
    }

    @Test
    @EnabledIfEnvironmentVariable(named="QA_SCORE_REPLAY", matches=".+")
    void replay() throws Exception {
        var folder = Path.of(System.getenv("QA_SCORE_REPLAY"));
        var json = new ObjectMapper();
        var expected = new HashSet<String>();
        var metrics = json.readTree(Files.readString(folder.resolve("metrics.json")));
        for (var group : metrics.get("metrics")) {
            for (var row : group.get("failures")) expected.add(row.get("id") + "/" + row.get("repeat"));
        }
        var rows = Files.readAllLines(folder.resolve("outputs.jsonl"));
        assertEquals(30, rows.size());
        assertEquals(3, expected.size());
        for (var line : rows) {
            var row = json.readTree(line);
            String key = row.get("id") + "/" + row.get("repeat");
            String output = row.get("output").toString();
            if (expected.remove(key)) assertThrows(IllegalArgumentException.class, () -> converter.convert(output), key);
            else converter.convert(output);
        }
        assertTrue(expected.isEmpty());
    }
}
