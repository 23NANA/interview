package interview.guide.modules.resume.service;

import interview.guide.common.ai.StructuredOutputInvoker;
import interview.guide.common.exception.BusinessException;
import interview.guide.common.exception.ErrorCode;
import interview.guide.modules.interview.model.ResumeAnalysisResponse;
import interview.guide.modules.interview.model.ResumeAnalysisResponse.ScoreDetail;
import interview.guide.modules.interview.model.ResumeAnalysisResponse.Suggestion;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.chat.prompt.PromptTemplate;
import org.springframework.ai.converter.BeanOutputConverter;
import org.springframework.core.io.ResourceLoader;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.List;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.MapperFeature;
import tools.jackson.databind.json.JsonMapper;
import java.util.Map;

/**
 * 简历评分服务
 * 使用Spring AI调用LLM对简历进行评分和建议
 */
@Service
public class ResumeGradingService {
    
    private static final Logger log = LoggerFactory.getLogger(ResumeGradingService.class);
    
    private final ChatClient chatClient;
    private final String systemInstructions;
    private final PromptTemplate userPromptTemplate;
    private final BeanOutputConverter<ResumeAnalysisResponseDTO> outputConverter;
    private final StructuredOutputInvoker structuredOutputInvoker;
    
    // 中间DTO用于接收AI响应
    private record ResumeAnalysisResponseDTO(
        int overallScore,
        ScoreDetail scoreDetail,
        String summary,
        List<String> strengths,
        List<Suggestion> suggestions
    ) {}
    
    static final class ScoreConverter extends BeanOutputConverter<ResumeAnalysisResponseDTO> {
        ScoreConverter() {
            super(ResumeAnalysisResponseDTO.class, JsonMapper.builder()
                .disable(MapperFeature.ALLOW_COERCION_OF_SCALARS)
                .disable(DeserializationFeature.ACCEPT_FLOAT_AS_INT)
                .disable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
                .enable(DeserializationFeature.FAIL_ON_NULL_FOR_PRIMITIVES)
                .enable(DeserializationFeature.FAIL_ON_MISSING_CREATOR_PROPERTIES)
                .build());
        }

        @Override
        public ResumeAnalysisResponseDTO convert(String text) {
            var dto = super.convert(text);
            if (dto == null) throw new IllegalArgumentException("Missing resume analysis");
            ResumeScoreContract.validate(dto.overallScore(), dto.scoreDetail(), dto.suggestions());
            return dto;
        }
    }

    public ResumeGradingService(
            ChatClient.Builder chatClientBuilder,
            StructuredOutputInvoker structuredOutputInvoker,
            ResumeAnalysisProperties properties,
            ResourceLoader resourceLoader) throws IOException {
        this.chatClient = chatClientBuilder.build();
        this.structuredOutputInvoker = structuredOutputInvoker;
        // Static instructions contain literal JSON examples, not template variables.
        this.systemInstructions = resourceLoader.getResource(properties.getSystemPromptPath())
                .getContentAsString(StandardCharsets.UTF_8);
        this.userPromptTemplate = new PromptTemplate(
            resourceLoader.getResource(properties.getUserPromptPath())
                .getContentAsString(StandardCharsets.UTF_8)
        );
        this.outputConverter = new ScoreConverter();
    }
    
    /**
     * 分析简历并返回评分和建议
     * 
     * @param resumeText 简历文本内容
     * @return 分析结果
     */
    public ResumeAnalysisResponse analyzeResume(String resumeText) {
        log.info("开始分析简历，文本长度: {} 字符", resumeText.length());
        
        try {
          String systemPrompt = systemInstructions + "\n\n" + outputConverter.getFormat();
          String userPrompt = userPromptTemplate.render(Map.of("resumeText", resumeText));
          ResumeAnalysisResponseDTO dto = structuredOutputInvoker.invoke(
            chatClient, systemPrompt, userPrompt, outputConverter,
            ErrorCode.RESUME_ANALYSIS_FAILED, "简历分析失败：", "简历分析", log
          );
          ResumeAnalysisResponse result = convertToResponse(dto, resumeText);
          log.info("简历分析完成，总分: {}", result.overallScore());
          return result;
        } catch (BusinessException e) {
          throw e;
        } catch (RuntimeException e) {
          throw new BusinessException(ErrorCode.RESUME_ANALYSIS_FAILED, "简历评分结果处理失败", e);
        }
    }
    
    /**
     * 转换DTO为业务对象
     */
    private ResumeAnalysisResponse convertToResponse(ResumeAnalysisResponseDTO dto, String originalText) {
        return new ResumeAnalysisResponse(ResumeScoreContract.total(dto.scoreDetail()), dto.scoreDetail(), dto.summary(),
                dto.strengths(), dto.suggestions(), originalText);
    }
}
