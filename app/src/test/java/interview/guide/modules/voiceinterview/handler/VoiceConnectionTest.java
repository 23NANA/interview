package interview.guide.modules.voiceinterview.handler;

import com.fasterxml.jackson.databind.ObjectMapper;
import interview.guide.common.security.PlatformUserPrincipal;
import interview.guide.modules.voiceinterview.config.VoiceInterviewProperties;
import interview.guide.modules.voiceinterview.model.VoiceInterviewMessageEntity;
import interview.guide.modules.voiceinterview.model.VoiceInterviewSessionEntity;
import interview.guide.modules.voiceinterview.service.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;

import java.net.URI;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Consumer;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

@SuppressWarnings("unchecked")
@Timeout(15)
class VoiceConnectionTest {
    private final VoiceInterviewService interviews = mock(VoiceInterviewService.class);
    private final QwenAsrService asr = mock(QwenAsrService.class);
    private final QwenTtsService tts = mock(QwenTtsService.class);
    private final DashscopeLlmService llm = mock(DashscopeLlmService.class);
    private final VoiceInterviewSessionEntity entity = VoiceInterviewSessionEntity.builder().id(5L).userId("7").build();
    private final VoiceInterviewProperties config = new VoiceInterviewProperties();
    private final VoiceInterviewWebSocketHandler handler = new VoiceInterviewWebSocketHandler(
            new ObjectMapper(), asr, tts, llm, interviews, config, mock(ObjectProvider.class));
    private final List<String> outbound = new CopyOnWriteArrayList<>();
    private final CountDownLatch delivered = new CountDownLatch(1);

    @BeforeEach void prepare() {
        config.setLlmStreamingEnabled(false);
        when(interviews.activeConnection(5L, "7")).thenReturn(entity);
        when(interviews.historyForConnection(5L, "7")).thenReturn(List.of(
            VoiceInterviewMessageEntity.builder().aiGeneratedText("如何测试？").build()));
        when(interviews.saveConnectedMessage(eq(5L), eq("7"), any(), any(), any())).thenReturn(true);
    }

    @AfterEach void close() {
        handler.destroy();
    }

    private WebSocketSession connect(String id, long owner) throws Exception {
        var socket = mock(WebSocketSession.class);
        var principal = new PlatformUserPrincipal(owner, "demo", "", "ACTIVE", "USER");
        when(socket.getPrincipal()).thenReturn(UsernamePasswordAuthenticationToken.authenticated(principal, "", List.of()));
        when(socket.getUri()).thenReturn(URI.create("ws://localhost/ws/voice-interview/5"));
        when(socket.getId()).thenReturn(id);
        when(socket.isOpen()).thenReturn(true);
        doAnswer(call -> {
            String payload = call.<TextMessage>getArgument(0).getPayload();
            outbound.add(payload);
            if (payload.contains("\"error\"") || payload.contains("text_only") || payload.contains("\"type\":\"audio\"")) delivered.countDown();
            return null;
        }).when(socket).sendMessage(any());
        handler.afterConnectionEstablished(socket);
        return socket;
    }

    private void audio(WebSocketSession session) throws Exception {
        handler.handleTextMessage(session, new TextMessage("{\"type\":\"audio\",\"data\":\"AAAAAA==\"}"));
    }

    @Test @DisplayName("未授权建连或旧连接延迟关闭不影响新连接")
    void replacement() throws Exception {
        var older = connect("old", 7);
        audio(older);
        var current = connect("active", 7);
        var rejected = connect("rejected", 8);
        verify(rejected).close(argThat(status -> status.getCode() == 1008));
        handler.afterConnectionClosed(older, CloseStatus.NORMAL);
        handler.afterConnectionClosed(rejected, CloseStatus.NORMAL);
        audio(older);
        audio(current);
        verify(asr).sendAudio(eq("old"), any());
        verify(asr).sendAudio(eq("active"), any());
        verify(asr, never()).stopTranscription("active");
        verify(interviews, never()).endSession(any());
        verify(interviews, never()).pauseDisconnected(any(), any());
    }

    @Test @DisplayName("断线后 30 秒内重连保留原会话，旧识别回调失效")
    void reconnect() throws Exception {
        AtomicReference<Consumer<String>> callback = new AtomicReference<>();
        doAnswer(call -> {
            callback.set(call.getArgument(1));
            return null;
        }).when(asr).startTranscription(eq("old"), any(), any(), any());
        var socket = connect("old", 7);
        audio(socket);
        handler.afterConnectionClosed(socket, CloseStatus.SERVER_ERROR);
        var next = connect("new", 7);
        callback.get().accept("STALE-MARKER");
        assertFalse(outbound.toString().contains("STALE-MARKER"));
        audio(next);
        verify(asr).stopTranscription("old");
        verify(asr).sendAudio(eq("new"), any());
        verify(interviews, never()).endSession(any());
    }

    @Test @DisplayName("多段转写校正后提交一次，使用历史，空语音回退为文字")
    void correctedTranscript() throws Exception {
        doAnswer(call -> {
            Consumer<String> complete = call.getArgument(1);
            Consumer<String> partial = call.getArgument(2);
            complete.accept("我先");
            partial.accept("验正");
            complete.accept("验正");
            return null;
        }).when(asr).startTranscription(any(), any(), any(), any());
        when(llm.chat(anyString(), eq(entity), anyList())).thenReturn("如何复测？");
        var socket = connect("active", 7);
        audio(socket);
        assertTrue(outbound.toString().contains("我先验正"));
        handler.handleTextMessage(socket, new TextMessage(
            "{\"type\":\"control\",\"action\":\"submit\",\"data\":{\"text\":\"我先验证\"}}"));
        assertTrue(delivered.await(5, TimeUnit.SECONDS));
        verify(llm).chat("我先验证", entity, List.of("AI：如何测试？"));
        verify(interviews).saveConnectedMessage(5L, "7", "我先验证", "如何复测？", null);
        assertTrue(outbound.stream().anyMatch(m -> m.contains("\"isFinal\":true")));
        assertTrue(outbound.toString().contains("text_only"));
    }

    @Test @DisplayName("无需麦克风即可提交，语音结果返回 WAV")
    void typedAnswer() throws Exception {
        when(llm.chat(anyString(), eq(entity), anyList())).thenReturn("下一题");
        when(tts.synthesize("下一题")).thenReturn(new byte[]{0, 0, 1, 0});
        var socket = connect("active", 7);
        handler.handleTextMessage(socket, new TextMessage(
            "{\"type\":\"control\",\"action\":\"submit\",\"data\":{\"text\":\"文字回答\"}}"));
        assertTrue(delivered.await(5, TimeUnit.SECONDS));
        verifyNoInteractions(asr);
        assertTrue(outbound.toString().contains("UklGR"));
    }

    @Test @DisplayName("流式回答按句合成，切换阶段时同步新阶段并仅保存一次")
    void streamingReply() throws Exception {
        config.setLlmStreamingEnabled(true);
        var phase = VoiceInterviewSessionEntity.InterviewPhase.PROJECT;
        when(interviews.phaseForReply(eq(entity), anyList())).thenReturn(phase);
        when(llm.chatStreamSentences(anyString(), any(), any(), eq(entity), anyList())).thenAnswer(call -> {
            Consumer<String> token = call.getArgument(1);
            Consumer<String> sentence = call.getArgument(2);
            token.accept("讲讲项目");
            sentence.accept("讲讲项目。");
            sentence.accept("如何验证？");
            return "讲讲项目。如何验证？";
        });
        when(tts.synthesize(anyString())).thenReturn(new byte[]{0, 0});
        var socket = connect("active", 7);
        handler.handleTextMessage(socket, new TextMessage(
                "{\"type\":\"control\",\"action\":\"submit\",\"data\":{\"text\":\"回答\"}}"));
        assertTrue(delivered.await(5, TimeUnit.SECONDS));
        verify(tts, times(2)).synthesize(anyString());
        verify(interviews).saveConnectedMessage(5L, "7", "回答", "讲讲项目。如何验证？", phase);
        assertTrue(outbound.toString().contains("PROJECT"));
        assertTrue(outbound.toString().contains("UklGR"));
    }

    @Test @DisplayName("模型故障不会生成虚假追问或触发合成")
    void failedTurn() throws Exception {
        when(llm.chat(anyString(), eq(entity), anyList())).thenThrow(new RuntimeException("PRIVATE-MARKER"));
        var socket = connect("active", 7);
        handler.handleTextMessage(socket, new TextMessage(
                "{\"type\":\"control\",\"action\":\"submit\",\"data\":{\"text\":\"草稿\"}}"));
        assertTrue(delivered.await(5, TimeUnit.SECONDS));
        assertFalse(outbound.toString().contains("PRIVATE-MARKER"));
        verify(interviews, never()).saveConnectedMessage(any(), any(), any(), any(), any());
        verifyNoInteractions(tts);
    }

    @Test @DisplayName("非法消息不回显原文或内部异常")
    void privateError() throws Exception {
        var socket = connect("active", 7);
        handler.handleTextMessage(socket, new TextMessage("PRIVATE-MARKER"));
        assertTrue(outbound.toString().contains("\"error\""));
        assertFalse(outbound.toString().contains("PRIVATE-MARKER"));
    }
}
