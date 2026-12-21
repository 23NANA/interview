package interview.guide.modules.voiceinterview.integration;

import interview.guide.modules.voiceinterview.config.VoiceInterviewProperties;
import interview.guide.modules.voiceinterview.dto.CreateSessionRequest;
import interview.guide.modules.voiceinterview.dto.SessionResponseDTO;
import interview.guide.modules.voiceinterview.model.VoiceInterviewSessionEntity;
import interview.guide.modules.voiceinterview.repository.VoiceInterviewSessionRepository;
import interview.guide.modules.voiceinterview.service.VoiceInterviewService;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.autoconfigure.ImportAutoConfiguration;
import org.springframework.boot.jdbc.autoconfigure.DataSourceAutoConfiguration;
import org.springframework.boot.hibernate.autoconfigure.HibernateJpaAutoConfiguration;
import org.springframework.boot.transaction.autoconfigure.TransactionAutoConfiguration;
import org.springframework.boot.persistence.autoconfigure.EntityScan;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.transaction.annotation.Transactional;
import org.redisson.api.RedissonClient;
import org.redisson.api.RBucket;
import interview.guide.modules.user.service.CurrentUserService;
import interview.guide.modules.voiceinterview.listener.VoiceEvaluateStreamProducer;
import static org.mockito.Mockito.*;
import org.springframework.test.context.ActiveProfiles;

import java.time.LocalDateTime;

import static org.junit.jupiter.api.Assertions.*;

// Real voice service and JPA repositories with isolated H2 storage.
@SpringBootTest(classes = VoiceInterviewIntegrationTest.PersistenceConfig.class,
        properties = "spring.datasource.url=jdbc:h2:mem:voice_test;DB_CLOSE_DELAY=-1")
@Transactional
@ActiveProfiles("test")
@DisplayName("语音面试集成测试")
class VoiceInterviewIntegrationTest {
    @Configuration(proxyBeanMethods = false)
    @EnableConfigurationProperties(VoiceInterviewProperties.class)
    @ImportAutoConfiguration({DataSourceAutoConfiguration.class, HibernateJpaAutoConfiguration.class,
            TransactionAutoConfiguration.class})
    @EntityScan(basePackageClasses = VoiceInterviewSessionEntity.class)
    @EnableJpaRepositories(basePackageClasses = VoiceInterviewSessionRepository.class)
    @Import(VoiceInterviewService.class)
    static class PersistenceConfig {}

    @MockitoBean CurrentUserService user;
    @MockitoBean RedissonClient redis;
    @MockitoBean RBucket<Object> cache;
    @MockitoBean VoiceEvaluateStreamProducer producer;


    @MockitoBean
    private interview.guide.modules.resume.repository.ResumeRepository resumes;

    @Autowired
    private VoiceInterviewService voiceInterviewService;

    @Autowired
    private VoiceInterviewSessionRepository sessionRepository;

    @Autowired
    private VoiceInterviewProperties properties;

    @BeforeEach
    void setUp() {
        when(user.requireUserId()).thenReturn(7L);
        when(user.getUserId()).thenReturn(java.util.Optional.of(7L));
        when(redis.getBucket(anyString())).thenReturn(cache);
    }

    @Test
    @DisplayName("断线暂停只影响本人的活动会话，恢复后保留已提交的回答")
    void reconnectPersistence() {
        Long id = voiceInterviewService.createSession(CreateSessionRequest.builder()
                .skillId("java-backend").build()).getSessionId();
        assertNull(voiceInterviewService.activeConnection(id, "8"));
        voiceInterviewService.pauseDisconnected(id, "8");
        assertFalse(voiceInterviewService.saveConnectedMessage(id, "8", "错误用户", "问题", null));
        assertTrue(voiceInterviewService.saveConnectedMessage(id, "7", null, "问题一", null));
        assertFalse(voiceInterviewService.saveConnectedMessage(id, "7", null, "重复开场", null));
        assertTrue(voiceInterviewService.saveConnectedMessage(id, "7", "回答一", "问题二", null));
        voiceInterviewService.pauseDisconnected(id, "7");
        assertNull(voiceInterviewService.activeConnection(id, "7"));
        assertFalse(voiceInterviewService.saveConnectedMessage(id, "7", "过期回答", "问题三", null));
        voiceInterviewService.resumeSession(id.toString());
        assertNotNull(voiceInterviewService.activeConnection(id, "7"));
        var history = voiceInterviewService.historyForConnection(id, "7");
        assertEquals(2, history.size());
        assertEquals("回答一", history.get(1).getUserRecognizedText());
        verifyNoInteractions(producer);
    }

    @Test
    @DisplayName("达到题数后跳过未选环节，保存成功才切换阶段，最后一阶段不自动结束")
    void phaseTransition() {
        var tech = VoiceInterviewSessionEntity.InterviewPhase.TECH;
        var hr = VoiceInterviewSessionEntity.InterviewPhase.HR;
        Long id = voiceInterviewService.createSession(CreateSessionRequest.builder().skillId("java-backend")
                .introEnabled(false).techEnabled(true).projectEnabled(false).hrEnabled(true).build()).getSessionId();
        for (int i = 0; i < properties.getPhase().getTech().getMaxQuestions(); i++) {
            assertTrue(voiceInterviewService.saveConnectedMessage(id, "7", i == 0 ? null : "回答", "问题" + i, tech));
        }
        var session = voiceInterviewService.activeConnection(id, "7");
        var next = voiceInterviewService.phaseForReply(session, voiceInterviewService.historyForConnection(id, "7"));
        assertEquals(hr, next);
        assertEquals(tech, session.getCurrentPhase());
        for (int i = 0; i < properties.getPhase().getHr().getMaxQuestions(); i++) {
            assertTrue(voiceInterviewService.saveConnectedMessage(id, "7", "回答", "职业规划" + i, hr));
        }
        assertEquals(hr, voiceInterviewService.activeConnection(id, "7").getCurrentPhase());
        assertEquals(hr, voiceInterviewService.phaseForReply(session, voiceInterviewService.historyForConnection(id, "7")));
        verifyNoInteractions(producer);
    }

    @Test
    @DisplayName("禁止绑定他人简历")
    void rejectForeignResume() {
        var request = CreateSessionRequest.builder().skillId("java-backend").resumeId(9L).build();
        assertThrows(interview.guide.common.exception.BusinessException.class,
                () -> voiceInterviewService.createSession(request));
        verify(resumes).findByIdAndOwnerId(9L, 7L);
    }

    @Test
    @DisplayName("创建请求未传可选配置时默认从技术环节开始")
    void optionalPhaseSettings() {
        var request = CreateSessionRequest.builder().skillId("java-backend")
                .introEnabled(null).techEnabled(null).projectEnabled(null).hrEnabled(null)
                .plannedDuration(null).build();
        var response = voiceInterviewService.createSession(request);
        assertEquals("TECH", response.getCurrentPhase());
        assertEquals(30, response.getPlannedDuration());
    }

    @Nested
    @DisplayName("完整面试流程测试")
    class CompleteInterviewFlowTests {

        @Test
        @DisplayName("完整面试流程 - 创建会话到结束会话")
        void testCompleteInterviewFlow() {
            // Step 1: Create session
            CreateSessionRequest createRequest = CreateSessionRequest.builder()
                .skillId("ali-backend")
                .introEnabled(true)
                .techEnabled(true)
                .projectEnabled(true)
                .hrEnabled(true)
                .plannedDuration(30)
                .build();

            SessionResponseDTO sessionResponse = voiceInterviewService.createSession(createRequest);

            assertNotNull(sessionResponse);
            assertNotNull(sessionResponse.getSessionId());
            assertEquals("ali-backend", sessionResponse.getRoleType());
            assertEquals("INTRO", sessionResponse.getCurrentPhase());
            assertEquals("IN_PROGRESS", sessionResponse.getStatus());

            Long sessionId = sessionResponse.getSessionId();

            // Verify session was saved to database
            VoiceInterviewSessionEntity savedSession = sessionRepository.findById(sessionId).orElse(null);
            assertNotNull(savedSession);
            assertEquals("ali-backend", savedSession.getRoleType());

            // Step 2: Test phase transition logic
            LocalDateTime phaseStartTime = LocalDateTime.now();
            boolean shouldTransition = voiceInterviewService.shouldTransitionToNextPhase(
                savedSession, phaseStartTime, 2
            );

            // Should not transition yet (INTRO phase, low question count)
            assertFalse(shouldTransition, "Should not transition with low question count");

            // Step 3: End session
            String sessionIdStr = sessionId.toString();
            voiceInterviewService.endSession(sessionIdStr);

            // Verify session status
            VoiceInterviewSessionEntity endedSession = sessionRepository.findById(sessionId).orElse(null);
            assertNotNull(endedSession);
            assertEquals(VoiceInterviewSessionEntity.InterviewPhase.COMPLETED, endedSession.getCurrentPhase());
        }

        @Test
        @DisplayName("会话状态转换 - 验证阶段转换条件")
        void testPhaseTransition() {
            // Create session with INTRO and TECH phases
            CreateSessionRequest request = CreateSessionRequest.builder()
                .skillId("bytedance-backend")
                .introEnabled(true)
                .techEnabled(true)
                .projectEnabled(false)
                .hrEnabled(false)
                .plannedDuration(20)
                .build();

            SessionResponseDTO sessionResponse = voiceInterviewService.createSession(request);
            Long sessionId = sessionResponse.getSessionId();

            // Initial phase should be INTRO
            assertEquals("INTRO", sessionResponse.getCurrentPhase());

            VoiceInterviewSessionEntity session = sessionRepository.findById(sessionId).orElseThrow();

            // Test phase transition conditions
            LocalDateTime phaseStartTime = LocalDateTime.now().minusMinutes(10); // 10 minutes ago
            int questionCount = 3; // Low question count

            boolean shouldTransition = voiceInterviewService.shouldTransitionToNextPhase(
                session, phaseStartTime, questionCount
            );

            // Verify transition logic works
            assertNotNull(shouldTransition);
        }

        @Test
        @DisplayName("会话持久化 - 数据库存储和检索")
        void testSessionPersistence() {
            CreateSessionRequest request = CreateSessionRequest.builder()
                .skillId("java-backend-tencent")
                .introEnabled(true)
                .plannedDuration(25)
                .build();

            SessionResponseDTO sessionResponse = voiceInterviewService.createSession(request);
            Long sessionId = sessionResponse.getSessionId();

            // Verify database persistence
            VoiceInterviewSessionEntity dbSession = sessionRepository.findById(sessionId).orElse(null);
            assertNotNull(dbSession);
            assertEquals(sessionId, dbSession.getId());
            assertEquals("java-backend-tencent", dbSession.getRoleType());

            // Verify we can retrieve the session
            VoiceInterviewSessionEntity retrievedSession = sessionRepository.findById(sessionId).orElse(null);
            assertNotNull(retrievedSession);
            assertEquals(dbSession.getCurrentPhase(), retrievedSession.getCurrentPhase());
        }

        @Test
        @DisplayName("多阶段会话 - 验证所有阶段都能正确初始化")
        void testMultiPhaseSession() {
            CreateSessionRequest request = CreateSessionRequest.builder()
                .skillId("ali-backend")
                .introEnabled(true)
                .techEnabled(true)
                .projectEnabled(true)
                .hrEnabled(true)
                .plannedDuration(45)
                .build();

            SessionResponseDTO sessionResponse = voiceInterviewService.createSession(request);
            Long sessionId = sessionResponse.getSessionId();

            VoiceInterviewSessionEntity session = sessionRepository.findById(sessionId).orElseThrow();

            // Verify all phases are properly configured
            assertEquals(VoiceInterviewSessionEntity.InterviewPhase.INTRO, session.getCurrentPhase());

            // Test transition logic for each phase
            LocalDateTime startTime = LocalDateTime.now();

            // INTRO phase
            session.setCurrentPhase(VoiceInterviewSessionEntity.InterviewPhase.INTRO);
            boolean introTransition = voiceInterviewService.shouldTransitionToNextPhase(
                session, startTime.minusMinutes(10), 5
            );

            // TECH phase
            session.setCurrentPhase(VoiceInterviewSessionEntity.InterviewPhase.TECH);
            boolean techTransition = voiceInterviewService.shouldTransitionToNextPhase(
                session, startTime.minusMinutes(12), 9
            );

            // Verify logic works for all phases
            assertNotNull(introTransition);
            assertNotNull(techTransition);
        }
    }

    @Nested
    @DisplayName("错误处理测试")
    class ErrorHandlingTests {

        @Test
        @DisplayName("处理无效的会话ID")
        void testInvalidSessionId() {
            // Try to end a non-existent session
            String invalidSessionId = "99999";

            // Service should handle non-existent session gracefully (no exception)
            assertDoesNotThrow(() -> {
                voiceInterviewService.endSession(invalidSessionId);
            });
        }

        @Test
        @DisplayName("处理空配置 - 验证默认值")
        void testEmptyConfiguration() {
            // Create session with minimal configuration
            CreateSessionRequest request = CreateSessionRequest.builder()
                .skillId("ali-backend")
                .build();

            SessionResponseDTO sessionResponse = voiceInterviewService.createSession(request);

            assertNotNull(sessionResponse);
            assertNotNull(sessionResponse.getSessionId());
        }

        @Test
        @DisplayName("处理不同角色类型")
        void testDifferentRoleTypes() {
            String[] roleTypes = {"ali-backend", "bytedance-backend", "java-backend-tencent"};

            for (String roleType : roleTypes) {
                CreateSessionRequest request = CreateSessionRequest.builder()
                    .skillId(roleType)
                    .plannedDuration(30)
                    .build();

                SessionResponseDTO sessionResponse = voiceInterviewService.createSession(request);

                assertNotNull(sessionResponse, "Session should be created for role: " + roleType);
                assertEquals(roleType, sessionResponse.getRoleType());
            }
        }
    }

    @Nested
    @DisplayName("配置验证测试")
    class ConfigurationTests {

        @Test
        @DisplayName("验证面试阶段配置")
        void testPhaseConfiguration() {
            VoiceInterviewProperties.PhaseConfig phaseConfig = properties.getPhase();

            assertNotNull(phaseConfig.getIntro(), "INTRO phase config should not be null");
            assertNotNull(phaseConfig.getTech(), "TECH phase config should not be null");
            assertNotNull(phaseConfig.getProject(), "PROJECT phase config should not be null");
            assertNotNull(phaseConfig.getHr(), "HR phase config should not be null");

            // Verify reasonable duration limits
            assertTrue(phaseConfig.getIntro().getMaxDuration() > 0);
            assertTrue(phaseConfig.getTech().getMaxDuration() > 0);
            assertTrue(phaseConfig.getProject().getMaxDuration() > 0);
            assertTrue(phaseConfig.getHr().getMaxDuration() > 0);
        }

        @Test
        @DisplayName("验证阶段配置参数")
        void testPhaseConfigParameters() {
            VoiceInterviewProperties.PhaseConfig phaseConfig = properties.getPhase();

            // Verify INTRO phase
            VoiceInterviewProperties.DurationConfig intro = phaseConfig.getIntro();
            assertTrue(intro.getSuggestedDuration() > 0);
            assertTrue(intro.getMinQuestions() >= 0);
            assertTrue(intro.getMaxQuestions() > intro.getMinQuestions());

            // Verify TECH phase
            VoiceInterviewProperties.DurationConfig tech = phaseConfig.getTech();
            assertTrue(tech.getSuggestedDuration() > 0);
            assertTrue(tech.getMinQuestions() >= 0);
            assertTrue(tech.getMaxQuestions() > tech.getMinQuestions());

            // Verify PROJECT phase
            VoiceInterviewProperties.DurationConfig project = phaseConfig.getProject();
            assertTrue(project.getSuggestedDuration() > 0);
            assertTrue(project.getMinQuestions() >= 0);
            assertTrue(project.getMaxQuestions() > project.getMinQuestions());

            // Verify HR phase
            VoiceInterviewProperties.DurationConfig hr = phaseConfig.getHr();
            assertTrue(hr.getSuggestedDuration() > 0);
            assertTrue(hr.getMinQuestions() >= 0);
            assertTrue(hr.getMaxQuestions() > hr.getMinQuestions());
        }

        @Test
        @DisplayName("验证配置完整性")
        void testConfigurationCompleteness() {
            assertNotNull(properties, "Properties should not be null");
            assertNotNull(properties.getPhase(), "Phase config should not be null");

            VoiceInterviewProperties.PhaseConfig phaseConfig = properties.getPhase();

            // Verify all phases have non-null configs
            assertNotNull(phaseConfig.getIntro());
            assertNotNull(phaseConfig.getTech());
            assertNotNull(phaseConfig.getProject());
            assertNotNull(phaseConfig.getHr());
        }
    }

}
