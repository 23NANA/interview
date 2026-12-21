package interview.guide.modules.knowledgebase.service;

import org.springframework.ai.document.Document;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/** 只在同一次、同权限范围的向量检索结果内，按并列子问题分配上下文。 */
record MultiPartRetrieval(int topK, List<String> parts) {
    private static final int MAX_CANDIDATES = 32;
    private static final int MAX_PARTS = 4;
    private static final Pattern SEPARATOR = Pattern.compile("以及|[与和、]|\\band\\b");
    private static final Pattern SUFFIX = Pattern.compile("分别|各自|各为|各是|是多少|是什么|[?？]");
    private static final Pattern PREFIX = Pattern.compile("^(?:请问|请列出|请查询|请比较|查询|比较|对比)\\s*");

    static MultiPartRetrieval plan(String question, int topK, boolean enabled) {
        var plain = new MultiPartRetrieval(topK, List.of());
        if (!enabled || topK < 2 || question.length() > 512) {
            return plain;
        }
        String text = question.strip().toLowerCase(Locale.ROOT);
        var suffix = SUFFIX.matcher(text);
        int end = suffix.find() ? suffix.start() : text.length();
        String body = PREFIX.matcher(text.substring(0, end)).replaceFirst("");
        String[] pieces = SEPARATOR.split(body, MAX_PARTS + 1);
        if (pieces.length < 2 || pieces.length > Math.min(MAX_PARTS, topK)) {
            return plain;
        }
        boolean explicit = text.contains("分别") || text.contains("各自") || text.contains("各是")
                || text.contains("各为") || text.contains(" respectively");
        var parts = new LinkedHashSet<String>();
        for (String piece : pieces) {
            String part = piece.strip();
            if (part.length() < 2 || part.length() > 80 || (!explicit && !part.contains("的"))) {
                return plain;
            }
            parts.add(part);
        }
        return parts.size() < 2 ? plain : new MultiPartRetrieval(topK, List.copyOf(parts));
    }

    int candidateCount() {
        return parts.isEmpty() || topK >= MAX_CANDIDATES ? topK : Math.min(MAX_CANDIDATES, 3 * topK);
    }

    List<Document> select(List<Document> candidates) {
        if (parts.isEmpty() || candidates.isEmpty()) {
            return candidates;
        }
        List<String> texts = new ArrayList<>(candidates.size());
        for (Document doc : candidates) {
            String text = doc.getText();
            texts.add(text == null ? "" : text.toLowerCase(Locale.ROOT));
        }
        // 同一段可同时回答多个问题。相同匹配强度保留原向量顺序。
        var chosen = new LinkedHashSet<Integer>();
        for (String part : parts) {
            int split = part.lastIndexOf('的');
            int best = -1;
            for (int i = 0; i < texts.size(); i++) {
                String text = texts.get(i);
                if (text.contains(part)) {
                    best = i;
                    break;
                }
                if (best < 0 && split >= 2 && split < part.length() - 1
                        && text.contains(part.substring(0, split).strip())
                        && text.contains(part.substring(split + 1).strip())) {
                    best = i;
                }
            }
            if (best >= 0) chosen.add(best);
        }
        for (int i = 0; i < candidates.size() && chosen.size() < topK; i++) {
            chosen.add(i);
        }
        return chosen.stream().map(candidates::get).toList();
    }
}
