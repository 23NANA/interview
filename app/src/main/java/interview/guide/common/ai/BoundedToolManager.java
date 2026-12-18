package interview.guide.common.ai;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.ai.chat.messages.AssistantMessage;
import org.springframework.ai.chat.messages.ToolResponseMessage;
import org.springframework.ai.chat.messages.UserMessage;
import org.springframework.ai.chat.model.ChatResponse;
import org.springframework.ai.chat.prompt.Prompt;
import org.springframework.ai.model.tool.ToolCallingChatOptions;
import org.springframework.ai.model.tool.ToolCallingManager;
import org.springframework.ai.model.tool.ToolExecutionResult;
import org.springframework.ai.tool.definition.ToolDefinition;

import java.util.HashSet;
import java.util.List;

/** Bound a single user turn, without shared counters on cached chat clients. */
record BoundedToolManager(ToolCallingManager delegate) implements ToolCallingManager {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final int MAX_CALLS = 2;

    @Override
    public List<ToolDefinition> resolveToolDefinitions(ToolCallingChatOptions options) {
        return delegate.resolveToolDefinitions(options);
    }

    @Override
    public ToolExecutionResult executeToolCalls(Prompt prompt, ChatResponse response) {
        var seen = new HashSet<Invocation>();
        int count = 0;
        boolean hasReply = false;
        for (var message : prompt.getInstructions()) {
            if (message instanceof UserMessage) {
                seen.clear();
                count = 0;
                hasReply = false;
            } else if (message instanceof AssistantMessage assistant) {
                for (var call : assistant.getToolCalls()) {
                    seen.add(key(call));
                    count++;
                }
            } else if (message instanceof ToolResponseMessage) {
                hasReply = true;
            }
        }
        // With history disabled Spring retains only the tool reply. Fail closed.
        if (hasReply && count == 0) {
            throw new IllegalStateException("Tool call history unavailable");
        }
        // Validate the whole batch before dispatching any parallel call.
        for (var generation : response.getResults()) {
            for (var call : generation.getOutput().getToolCalls()) {
                if (!seen.add(key(call))) throw new IllegalStateException("Repeated tool call blocked");
                if (++count > MAX_CALLS) throw new IllegalStateException("Tool call budget exceeded");
            }
        }
        return delegate.executeToolCalls(prompt, response);
    }

    private record Invocation(String name, Object arguments) {}

    private static Invocation key(AssistantMessage.ToolCall call) {
        String args = call.arguments();
        try {
            return new Invocation(call.name(), args == null ? null : JSON.readTree(args));
        } catch (JsonProcessingException ignored) {
            return new Invocation(call.name(), args);
        }
    }
}
