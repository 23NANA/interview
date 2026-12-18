package interview.guide.modules.voiceinterview.service;

import interview.guide.modules.interview.skill.InterviewSkillService;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.core.io.DefaultResourceLoader;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.stream.IntStream;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class VoiceInterviewPromptServiceTest {
    private static InterviewSkillService skills;
    private static VoiceInterviewPromptService prompts;

    @BeforeAll
    static void loadSkills() throws Exception {
        skills = new InterviewSkillService(null, null, new DefaultResourceLoader());
        ReflectionTestUtils.invokeMethod(skills, "loadPresetSkills");
        prompts = new VoiceInterviewPromptService(skills);
    }

    @ParameterizedTest
    @ValueSource(strings = {"ali-backend", "bytedance-backend", "java-backend-tencent",
            "java-backend", "frontend", "test-development", "algorithm", "python-backend",
            "ai-agent-dev", "system-design"})
    void loadsRealPersonaAndVoiceConstraints(String id) {
        String persona = skills.getSkill(id).persona();
        assertFalse(persona.isBlank());
        String text = prompts.generateSystemPromptWithContext(id, null);
        assertTrue(text.startsWith(persona));
        assertTrue(text.contains("只问 1 个主问题"));
        assertFalse(text.contains("【简历解析文本】"));
        assertFalse(text.contains("sk-"));
        assertEquals(text, prompts.generateSystemPromptWithContext(id, ""));
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = {"missing", "JAVA-BACKEND", "../unknown", "未知岗位"})
    void invalidSkillFallsBack(String id) {
        String text = prompts.generateSystemPromptWithContext(id, "项目A");
        assertTrue(text.startsWith("你是一位专业的面试官"));
        assertTrue(text.contains("只问 1 个主问题"));
        assertTrue(text.endsWith("【简历解析文本】\n项目A"));
    }

    @Test void blankPersonaFallsBack() {
        var service = mock(InterviewSkillService.class);
        var skill = mock(InterviewSkillService.SkillDTO.class);
        when(service.getSkill("blank")).thenReturn(skill);
        when(skill.persona()).thenReturn(" ");
        assertTrue(new VoiceInterviewPromptService(service)
                .generateSystemPromptWithContext("blank", null).startsWith("你是一位专业的面试官"));
    }

    @Test void longUnknownIdFallsBack() {
        invalidSkillFallsBack("x".repeat(1024));
    }

    @Test void reloadingTemplatesKeepsPromptStable() {
        String before = prompts.generateSystemPromptWithContext("java-backend", null);
        ReflectionTestUtils.invokeMethod(skills, "loadPresetSkills");
        assertEquals(before, prompts.generateSystemPromptWithContext("java-backend", null));
    }

    @Test void concurrentCallsKeepResumeContextIsolated() {
        String base = prompts.generateSystemPromptWithContext("test-development", null);
        IntStream.range(0, 100).parallel().forEach(i -> {
            String resume = "candidate-" + i;
            String text = prompts.generateSystemPromptWithContext("test-development", resume);
            assertTrue(text.startsWith(base));
            assertEquals(text.indexOf("candidate-"), text.lastIndexOf("candidate-"));
            assertTrue(text.endsWith(resume));
        });
    }
}
