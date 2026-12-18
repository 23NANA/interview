package interview.guide.modules.knowledgebase;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.extern.slf4j.Slf4j;
import org.slf4j.MDC;
import org.springframework.ai.chat.metadata.Usage;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.UUID;

/** 固定事件结构。只记录阶段、状态、耗时和用量，禁止携带请求内容。 */
@Component
@Order(1)
@Slf4j
public class RagTrace extends OncePerRequestFilter {
    public static final String KEY = "ragTraceId";

    public static String id(String candidate) {
        return candidate != null && candidate.matches("[a-f0-9]{32}")
                ? candidate : UUID.randomUUID().toString().replace("-", "");
    }

    public static String current() {
        return id(MDC.get(KEY));
    }

    public static void record(String stage, long start, boolean success, Usage usage) {
        log.info("{} {} {} {} {} {}", current(), stage, success ? "ok" : "error",
                System.nanoTime() - start,
                usage == null || usage.getPromptTokens() == null ? 0 : usage.getPromptTokens(),
                usage == null || usage.getCompletionTokens() == null ? 0 : usage.getCompletionTokens());
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        String path = request.getRequestURI();
        return !(path.endsWith("/knowledgebase/upload") || path.endsWith("/knowledgebase/query"));
    }

    @Override
    protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain)
            throws ServletException, IOException {
        long start = System.nanoTime();
        String trace = id(null);
        res.setHeader("X-Trace-Id", trace);
        try (var ignored = MDC.putCloseable(KEY, trace)) {
            boolean returned = false;
            try {
                chain.doFilter(req, res);
                returned = true;
            } finally {
                record(req.getRequestURI().endsWith("/upload") ? "upload" : "query",
                        start, returned && res.getStatus() < 400, null);
            }
        }
    }
}
