package interview.guide.common.ai;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import interview.guide.common.config.LlmProviderProperties;
import org.junit.jupiter.api.*;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.ai.model.tool.ToolCallingManager;
import org.springframework.ai.tool.ToolCallback;
import org.springframework.core.io.DefaultResourceLoader;

import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.CopyOnWriteArrayList;

import static org.junit.jupiter.api.Assertions.*;

@Timeout(20)
class AgentToolTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final DefaultResourceLoader LOADER = new DefaultResourceLoader();
    private static final ToolCallback TOOL = new AgentUtilsConfiguration(LOADER,
            new AgentUtilsProperties()).interviewSkillsToolCallback();
    private final List<JsonNode> requests = new CopyOnWriteArrayList<>();
    private HttpServer server;
    private boolean parallelDuplicate;
    private boolean disableHistory;

    @AfterEach void stop() {
        if (server != null) server.stop(0);
    }

    @Test void schema() throws Exception {
        var def = TOOL.getToolDefinition();
        assertEquals("Skill", def.name());
        var schema = JSON.readTree(def.inputSchema());
        assertEquals("string", schema.at("/properties/command/type").asText());
        assertEquals("command", schema.at("/required/0").asText());
        assertFalse(schema.path("additionalProperties").asBoolean(true));
    }

    @ParameterizedTest(name = "{0}")
    @ValueSource(strings = {"ai-agent-dev", "algorithm", "ali-backend", "bytedance-backend",
            "frontend", "java-backend", "java-backend-tencent", "python-backend",
            "system-design", "test-development"})
    void catalog(String name) throws Exception {
        assertTrue(TOOL.getToolDefinition().description().contains(name));
        String source = LOADER.getResource("classpath:skills/" + name + "/SKILL.md")
                .getContentAsString(StandardCharsets.UTF_8);
        String marker = source.split("# Overview")[1].strip().lines().findFirst().orElseThrow();
        String output = TOOL.call(JSON.writeValueAsString(Map.of("command", name)));
        assertTrue(output.contains(marker), "技能正文不匹配");
    }

    @ParameterizedTest
    @ValueSource(strings = {"{}", "{\"command\":\"missing-qa-skill\"}", "{\"command\":\"\"}",
            "{\"command\":\"test-development\",\"extra\":true}", "{bad"})
    void invalidArguments(String args) {
        String result;
        try {
            result = TOOL.call(args);
        } catch (RuntimeException e) {
            System.out.println("REJECT " + e.getClass().getSimpleName());
            assertFalse(e instanceof NullPointerException, "空指针异常不能作为参数校验");
            return;
        }
        assertNotNull(result);
        assertFalse(result.contains("# Overview"), "非法参数仍加载技能正文");
        assertTrue(result.toLowerCase(Locale.ROOT).matches(
                "(?s).*(error|unknown|invalid|not found|not available|required|missing).*"),
                "未返回可识别的拒绝结果");
    }

    @Test void missingRoot() {
        var props = new AgentUtilsProperties();
        props.setSkillsRoot("classpath:qa-absent-directory");
        assertThrows(IllegalStateException.class,
                () -> new AgentUtilsConfiguration(LOADER, props).interviewSkillsToolCallback());
    }

    // 在 HTTP 边界编排模型返回值。脚本耗尽后只允许终止，防止异常循环。
    private LlmProviderRegistry registry(String... commands) throws Exception {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/v1/chat/completions", exchange -> {
            try (exchange) {
                int round = requests.size();
                requests.add(JSON.readTree(exchange.getRequestBody()));
                Map<String, Object> message = new HashMap<>();
                message.put("role", "assistant");
                String finish = "stop";
                if (round < commands.length) {
                    finish = "tool_calls";
                    String command = commands[round];
                    var fn = Map.of("name", "Skill", "arguments", command.startsWith("{")
                            ? command : JSON.writeValueAsString(Map.of("command", command)));
                    var first = Map.of("type", "function", "function", fn, "id", "call_" + round);
                    message.put("tool_calls", parallelDuplicate ? List.of(first,
                            Map.of("type", "function", "function", fn, "id", "parallel")) : List.of(first));
                } else {
                    message.put("content", "qa-finished");
                }
                var choice = Map.of("index", 0, "message", message, "finish_reason", finish);
                byte[] bytes = JSON.writeValueAsBytes(Map.of("id", "qa-" + round,
                        "object", "chat.completion", "model", "fixture", "created", 1700000000,
                        "choices", List.of(choice), "usage", Map.of("prompt_tokens", 1,
                        "completion_tokens", 1, "total_tokens", 2)));
                exchange.getResponseHeaders().set("Content-Type", "application/json");
                exchange.sendResponseHeaders(200, bytes.length);
                exchange.getResponseBody().write(bytes);
            }
        });
        server.start();
        var props = new LlmProviderProperties();
        var provider = new LlmProviderProperties.ProviderConfig();
        provider.setBaseUrl("http://127.0.0.1:" + server.getAddress().getPort());
        provider.setModel("fixture");
        provider.setApiKey("fixture");
        props.setProviders(Map.of("dashscope", provider));
        if (disableHistory) props.getAdvisors().setToolCallConversationHistoryEnabled(false);
        return new LlmProviderRegistry(props, ToolCallingManager.builder().build(), null, TOOL);
    }

    @Test void plainIsolation() throws Exception {
        var registry = registry();
        var agent = registry.getDefaultChatClient();
        var plain = registry.getPlainChatClient(null);
        assertNotSame(agent, plain);
        assertSame(agent, registry.getChatClientOrDefault(" "));
        assertEquals("qa-finished", plain.prompt().user("你好").call().content());
        assertTrue(requests.getFirst().path("tools").isEmpty());
        assertEquals("qa-finished", agent.prompt().user("你好").call().content());
        assertEquals("Skill", requests.get(1).at("/tools/0/function/name").asText());
        assertEquals(2, requests.size());
    }

    @Test void parallelDuplicates() throws Exception {
        parallelDuplicate = true;
        var client = registry("test-development").getDefaultChatClient();
        var error = assertThrows(IllegalStateException.class,
                () -> client.prompt().user("按技能出题").call().content());
        assertEquals("Repeated tool call blocked", error.getMessage());
        assertEquals(1, requests.size());
    }

    @Test void missingHistoryCannotBypassLimit() throws Exception {
        disableHistory = true;
        var client = registry("test-development", "test-development").getDefaultChatClient();
        var error = assertThrows(IllegalStateException.class,
                () -> client.prompt().user("按技能出题").call().content());
        assertEquals("Tool call history unavailable", error.getMessage());
        assertEquals(2, requests.size());
    }

    @Test void repeatedSkillWithNewCallId() throws Exception {
        var client = registry("test-development", "{ \"command\" : \"test-development\" }")
                .getDefaultChatClient();
        var error = assertThrows(IllegalStateException.class,
                () -> client.prompt().user("按技能出题").call().content());
        assertEquals("Repeated tool call blocked", error.getMessage());
        assertEquals(2, requests.size());
        assertTrue(requests.get(1).path("messages").toString().contains("按技能出题"));
        assertEquals("qa-finished", client.prompt().user("新问题").call().content());
    }

    @Test void distinctCommandsStillHaveABudget() throws Exception {
        var client = registry("test-development", "ai-agent-dev", "another")
                .getDefaultChatClient();
        var error = assertThrows(IllegalStateException.class,
                () -> client.prompt().user("按技能出题").call().content());
        assertEquals("Tool call budget exceeded", error.getMessage());
        assertEquals(3, requests.size());
    }

    @Test void unknownProvider() throws Exception {
        var registry = registry();
        assertThrows(IllegalArgumentException.class, () -> registry.getChatClient("unknown"));
        assertTrue(requests.isEmpty());
    }

    @Test void extraFieldOnWire() throws Exception {
        var agent = registry("{\"command\":\"test-development\",\"extra\":true}")
                .getDefaultChatClient();
        agent.prompt().user("按技能出题").call().content();
        assertEquals(2, requests.size());
        var messages = requests.get(1).path("messages");
        var reply = messages.get(messages.size() - 1);
        assertEquals("tool", reply.path("role").asText());
        assertEquals("call_0", reply.path("tool_call_id").asText());
        assertFalse(reply.path("content").asText().contains("质量意识"),
                "模型传入额外字段后仍收到了技能正文");
        assertTrue(reply.path("content").asText().startsWith("Invalid Skill arguments"));
    }

    @ParameterizedTest
    @ValueSource(ints = {1, 2})
    void toolLoop(int rounds) throws Exception {
        String[] commands = Arrays.copyOf(new String[]{"test-development", "ai-agent-dev"}, rounds);
        var client = registry(commands).getDefaultChatClient();
        assertEquals("qa-finished", client.prompt().user("按技能出题").call().content());
        assertEquals(rounds + 1, requests.size());
        for (int i = 0; i < rounds; i++) {
            var messages = requests.get(i + 1).path("messages");
            var last = messages.get(messages.size() - 1);
            assertEquals("tool", last.path("role").asText());
            assertEquals("call_" + i, last.path("tool_call_id").asText());
            assertTrue(last.path("content").asText().contains(i == 0 ? "质量意识" : "Agent Loop"));
        }
    }
}
