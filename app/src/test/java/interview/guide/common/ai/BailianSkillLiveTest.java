package interview.guide.common.ai;

import interview.guide.common.config.LlmProviderProperties;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.ai.model.tool.ToolCallingManager;
import org.springframework.core.io.DefaultResourceLoader;

import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

@EnabledIfEnvironmentVariable(named = "QA_LIVE_AGENT", matches = "1")
class BailianSkillLiveTest {
    @Test @Timeout(150)
    void actualToolRoundTrip() {
        var tool = new AgentUtilsConfiguration(new DefaultResourceLoader(),
                new AgentUtilsProperties()).interviewSkillsToolCallback();
        var config = new LlmProviderProperties();
        var provider = new LlmProviderProperties.ProviderConfig();
        provider.setBaseUrl("http://127.0.0.1:21589");
        provider.setApiKey(System.getenv("QA_RELAY"));
        provider.setModel(System.getenv("AI_MODEL"));
        config.setProviders(Map.of("dashscope", provider));
        var client = new LlmProviderRegistry(config, ToolCallingManager.builder().build(),
                null, tool).getDefaultChatClient();
        String answer = client.prompt()
                .system("你是面试官。出题前必须调用一次工具加载匹配的岗位技能。函数名只能是 Skill，岗位技能标识仅作为 command 参数传入，禁止作为函数名。收到工具结果后直接出题，不再调用。")
                .user("请为测试开发岗位设计一道登录接口自动化面试题。只输出一道中文问题，包含登录和接口两个词。")
                .call().content();
        assertNotNull(answer);
        assertTrue(answer.contains("登录") && answer.contains("接口"));
    }
}
