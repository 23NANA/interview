package interview.guide.common.ai;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.ai.chat.model.ToolContext;
import org.springframework.ai.tool.ToolCallback;
import org.springframework.ai.tool.definition.ToolDefinition;
import org.springframework.ai.tool.metadata.ToolMetadata;

import java.util.function.Predicate;
import java.util.regex.Pattern;

/** 对两个回调入口执行相同的参数校验，避免将非法请求交给 SkillsTool。 */
final class ValidatedSkillCallback implements ToolCallback {
    private static final ObjectMapper JSON = new ObjectMapper()
            .enable(DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY)
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    private static final Pattern NAME = Pattern.compile("[a-zA-Z0-9_-]+");
    private static final String ERROR = "Invalid Skill arguments: expected only command "
            + "with a registered skill name.";
    private final ToolCallback delegate;
    private final Predicate<String> registered;

    ValidatedSkillCallback(ToolCallback delegate, Predicate<String> registered) {
        this.delegate = delegate;
        this.registered = registered;
    }

    private boolean valid(String input) {
        if (input == null) return false;
        try {
            var args = JSON.readTree(input);
            if (!args.isObject() || args.size() != 1 || !args.path("command").isTextual()) {
                return false;
            }
            String command = args.get("command").textValue();
            return NAME.matcher(command).matches() && registered.test(command);
        } catch (JsonProcessingException e) {
            return false;
        }
    }

    @Override public ToolDefinition getToolDefinition() {
        return delegate.getToolDefinition();
    }

    @Override public ToolMetadata getToolMetadata() {
        return delegate.getToolMetadata();
    }

    @Override public String call(String input) {
        return valid(input) ? delegate.call(input) : ERROR;
    }

    @Override public String call(String input, ToolContext context) {
        return valid(input) ? delegate.call(input, context) : ERROR;
    }
}
