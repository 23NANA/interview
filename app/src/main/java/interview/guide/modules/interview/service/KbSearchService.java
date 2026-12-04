package interview.guide.modules.interview.service;

import interview.guide.modules.knowledgebase.service.KnowledgeBaseVectorService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.ai.document.Document;
import org.springframework.stereotype.Service;

import java.util.List;

/**
 * 知识库检索服务 — 面试模块的 KB 查询封装
 * <p>
 * 在出题和评估阶段，按技能分类名检索用户知识库中的文档片段，
 * 以 Markdown 格式返回，追加到 {@code referenceSection} / {@code referenceContext}。
 * 检索失败时静默降级返回空字符串，不影响面试主流程。
 */
@Service
public class KbSearchService {

    private static final Logger log = LoggerFactory.getLogger(KbSearchService.class);

    private static final int MAX_DOC_CHARS = 500;

    private final KnowledgeBaseVectorService vectorService;

    public KbSearchService(KnowledgeBaseVectorService vectorService) {
        this.vectorService = vectorService;
    }

    /**
     * 按查询词列表检索知识库，返回格式化后的 Markdown 参考内容。
     *
     * @param kbIds    知识库 ID 列表（为空时直接返回空字符串）
     * @param queries  搜索关键词列表（如 ["Java 基础", "MySQL"]）
     * @param maxChars 总截断上限
     * @return Markdown 格式的参考内容，检索失败或无需检索时返回空字符串
     */
    public String searchInterviewContext(List<Long> kbIds, List<String> queries, int maxChars) {
        if (kbIds == null || kbIds.isEmpty() || queries == null || queries.isEmpty()) {
            return "";
        }

        int docsPerQuery = Math.max(1, 3000 / (queries.size() * MAX_DOC_CHARS + 200));
        if (docsPerQuery < 1) {
            docsPerQuery = 1;
        }

        StringBuilder sb = new StringBuilder();
        for (String query : queries) {
            if (sb.length() >= maxChars) {
                break;
            }
            try {
                List<Document> docs = vectorService.similaritySearch(query, kbIds, docsPerQuery, 0.25);
                for (Document doc : docs) {
                    String text = doc.getText();
                    if (text == null || text.isBlank()) {
                        continue;
                    }
                    if (text.length() > MAX_DOC_CHARS) {
                        text = text.substring(0, MAX_DOC_CHARS) + "…";
                    }
                    sb.append("- ").append(text).append("\n\n");
                    if (sb.length() >= maxChars) {
                        break;
                    }
                }
            } catch (Exception e) {
                log.warn("KB 检索失败: query={}, kbIds={}, error={}", query, kbIds, e.getMessage());
            }
        }

        if (sb.isEmpty()) {
            return "";
        }

        String result = "## 知识库参考\n" + sb;
        if (result.length() > maxChars) {
            result = result.substring(0, maxChars) + "\n...（知识库内容已截断）";
        }
        log.info("KB 检索完成: queries={}, chars={}", queries.size(), result.length());
        return result;
    }
}
