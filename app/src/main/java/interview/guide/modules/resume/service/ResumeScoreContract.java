package interview.guide.modules.resume.service;

import interview.guide.modules.interview.model.ResumeAnalysisResponse.ScoreDetail;
import interview.guide.modules.interview.model.ResumeAnalysisResponse.Suggestion;

import java.util.List;
import java.util.Set;

final class ResumeScoreContract {
    private static final Set<String> CATEGORIES = Set.of("内容", "格式", "技能", "项目");
    private static final Set<String> PRIORITIES = Set.of("高", "中", "低");

    private ResumeScoreContract() {}

    static int total(ScoreDetail detail) {
        return detail.projectScore() + detail.skillMatchScore() + detail.contentScore()
                + detail.structureScore() + detail.expressionScore();
    }

    static void validate(int total, ScoreDetail detail, List<Suggestion> suggestions) {
        check("overallScore", total, 100);
        if (detail == null) throw new IllegalArgumentException("Missing scoreDetail");
        check("projectScore", detail.projectScore(), 40);
        check("skillMatchScore", detail.skillMatchScore(), 20);
        check("contentScore", detail.contentScore(), 15);
        check("structureScore", detail.structureScore(), 15);
        check("expressionScore", detail.expressionScore(), 10);
        if (suggestions == null) throw new IllegalArgumentException("Missing suggestions");
        for (var item : suggestions) {
            if (item == null || item.category() == null || !CATEGORIES.contains(item.category())) {
                throw new IllegalArgumentException("category 必须为内容、格式、技能或项目");
            }
            if (item.priority() == null || !PRIORITIES.contains(item.priority())) {
                throw new IllegalArgumentException("priority 必须为高、中或低");
            }
            if (item.issue() == null || item.issue().isBlank()
                    || item.recommendation() == null || item.recommendation().isBlank()) {
                throw new IllegalArgumentException("Missing issue or recommendation");
            }
        }
    }

    private static void check(String field, int value, int max) {
        if (value < 0 || value > max) {
            throw new IllegalArgumentException(field + " must be an integer in [0," + max + "]");
        }
    }
}
