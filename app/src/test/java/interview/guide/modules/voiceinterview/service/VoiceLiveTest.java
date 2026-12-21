package interview.guide.modules.voiceinterview.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import interview.guide.modules.voiceinterview.config.VoiceInterviewProperties;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;

import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;

import static org.junit.jupiter.api.Assertions.*;

@EnabledIfEnvironmentVariable(named = "QA_VOICE_LIVE", matches = "1")
class VoiceLiveTest {
    @Test
    @Timeout(115)
    @DisplayName("百炼真实语音往返与追问，使用合成回答")
    void roundTrip() throws Exception {
        String key = System.getenv("AI_BAILIAN_API_KEY");
        var props = new VoiceInterviewProperties();
        props.getQwen().getTts().setApiKey(key);
        props.getQwen().getAsr().setApiKey(key);
        props.getQwen().getAsr().setTurnDetectionSilenceDurationMs(2000);
        var tts = new QwenTtsService(props);
        var asr = new QwenAsrService(props);
        tts.init();
        asr.init();
        long start = System.nanoTime();
        byte[] pcm = tts.synthesize("我负责接口自动化测试，主要验证登录和文件上传功能。");
        System.out.printf("VOICE_INPUT bytes=%d elapsedMs=%d%n", pcm.length, (System.nanoTime()-start)/1000000);
        assertTrue(pcm.length > 24000, "TTS failed");
        // 24 kHz PCM16 -> 16 kHz PCM16, trailing silence for server VAD.
        byte[] input = new byte[pcm.length / 6 * 4 + 96000];
        for (int i = 0; i < pcm.length / 6 * 2; i++)
            System.arraycopy(pcm, (i * 3 / 2) * 2, input, i * 2, 2);
        String id = UUID.randomUUID().toString();
        var result = new CompletableFuture<String>();
        String answer;
        try {
            asr.startTranscription(id, result::complete, result::completeExceptionally);
            for (int i = 0; i < input.length && !result.isDone(); i += 4096) {
                asr.sendAudio(id, Arrays.copyOfRange(input, i, i+4096));
                Thread.sleep(128);
            }
            answer = result.get(12, TimeUnit.SECONDS);
        } finally {
            asr.stopTranscription(id);
        }
        System.out.println("VOICE_ASR " + answer);
        assertTrue(answer.contains("登录") && answer.contains("上传"));
        var mapper = new ObjectMapper();
        var body = Map.of("model","qwen-plus","max_tokens",120,"messages",
                List.of(Map.of("role","user","content","作为测试开发面试官，根据回答追问一个具体问题，限四十字。回答：" + answer)));
        var request = HttpRequest.newBuilder(URI.create("https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"))
                .timeout(Duration.ofSeconds(20)).header("Authorization", "Bearer " + key)
                .header("Content-Type", "application/json").POST(HttpRequest.BodyPublishers.ofString(mapper.writeValueAsString(body))).build();
        var response = HttpClient.newHttpClient().send(request, HttpResponse.BodyHandlers.ofString());
        assertEquals(200, response.statusCode());
        String followUp = mapper.readTree(response.body()).at("/choices/0/message/content").asText();
        System.out.println("VOICE_QUESTION " + followUp);
        assertFalse(followUp.isBlank());
        int size = tts.synthesize(followUp).length;
        System.out.println("VOICE_REPLY bytes=" + size);
        assertTrue(size > 24000);
    }
}
