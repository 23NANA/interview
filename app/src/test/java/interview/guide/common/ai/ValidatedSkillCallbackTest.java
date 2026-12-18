package interview.guide.common.ai;

import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.ai.chat.model.ToolContext;
import org.springframework.ai.tool.ToolCallback;

import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;

class ValidatedSkillCallbackTest {
    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"", "null", "[]", "{\"command\":null}", "{\"command\":1}",
            "{\"command\":\"missing\"}", "{\"command\":\"test-development\",\"extra\":true}",
            "{\"command\":\"test-development\",\"command\":\"test-development\"}",
            "{\"command\":\"test-development\"} {}"})
    void rejectsBeforeDispatch(String input) {
        var delegate = mock(ToolCallback.class);
        var tool = new ValidatedSkillCallback(delegate, "test-development"::equals);
        assertTrue(tool.call(input).startsWith("Invalid Skill arguments"));
        assertTrue(tool.call(input, new ToolContext(Map.of())).startsWith("Invalid Skill arguments"));
        verifyNoInteractions(delegate);
    }
}
