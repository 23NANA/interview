package interview.guide.modules.voiceinterview.service;

import com.alibaba.dashscope.audio.omni.OmniRealtimeConversation;
import interview.guide.modules.voiceinterview.model.VoiceInterviewMessageEntity;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class VoiceTurnTest {
    @Test
    @DisplayName("识别服务就绪前暂存首帧，按原始顺序只发送一次")
    void firstFrames() throws Exception {
        var transport = mock(OmniRealtimeConversation.class);
        var session = new QwenAsrService.AsrSession(transport, ignored -> {}, null, ignored -> {});
        session.appendAudio("aaaa");
        session.appendAudio("bbbb");
        assertThrows(IllegalStateException.class, () -> session.appendAudio("a".repeat(220_000)));
        verifyNoInteractions(transport);
        session.flushAudio();
        session.flushAudio();
        session.appendAudio("cccc");
        var ordered = inOrder(transport);
        ordered.verify(transport).appendAudio("aaaa");
        ordered.verify(transport).appendAudio("bbbb");
        ordered.verify(transport).appendAudio("cccc");
        verifyNoMoreInteractions(transport);
    }

    @Test
    @DisplayName("报告按上一轮提问配对，不为尚未回答的追问打分")
    void questionAlignment() {
        var service = mock(VoiceInterviewEvaluationService.class, CALLS_REAL_METHODS);
        var opening = VoiceInterviewMessageEntity.builder().aiGeneratedText("请介绍项目").build();
        assertTrue(service.buildQaRecords(List.of(opening)).isEmpty());
        var records = service.buildQaRecords(List.of(opening,
                VoiceInterviewMessageEntity.builder().userRecognizedText("语音面试").aiGeneratedText("如何评测？").build(),
                VoiceInterviewMessageEntity.builder().userRecognizedText("标注集").aiGeneratedText("如何扩充？").build()));
        assertEquals(2, records.size());
        assertEquals("请介绍项目", records.getFirst().question());
        assertEquals("项目深挖", records.getFirst().category());
        assertEquals("语音面试", records.getFirst().userAnswer());
        assertEquals("如何评测？", records.getLast().question());
        assertEquals("标注集", records.getLast().userAnswer());
    }
}
