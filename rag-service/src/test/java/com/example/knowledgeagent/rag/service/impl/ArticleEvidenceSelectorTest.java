package com.example.knowledgeagent.rag.service.impl;

import com.example.knowledgeagent.rag.vo.RagSearchItemVO;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class ArticleEvidenceSelectorTest {
    /** 示例条款复用真实数据结构，验证块内定位。 */
    private static RagSearchItemVO chunk(long id, String text) {
        return new RagSearchItemVO(id, "制度.pdf", id, 0, text, .9);
    }

    @Test
    void preservesListQualifierAndHalfOpenOffsets() {
        String expected = "第一条 设备申报材料依次包含：\n（一）带签名的技术表。\n（二）检测证明。\n但是，借用设备不得自行申报。";
        String raw = "\n" + expected + "\n第二条 食堂窗口营业时间另行公布。";
        var result = ArticleEvidenceSelector.select("设备申报材料包含哪些？",List.of(chunk(1,raw)),false);
        assertThat(result.items()).extracting(RagSearchItemVO::content).containsExactly(expected);
        assertThat(result.ranges()).containsExactly(new SentenceEvidenceSelector.SourceRange(1L,1,expected.length()+1));
        assertThat(result.fallback()).isEqualTo("none");
    }

    @Test
    void coversEachTargetFromSeparateCandidatesInOriginalOrder() {
        var finance = chunk(8,"第三条 申请单未登记时，财务必须重新核验原始凭证。");
        var operations = chunk(9,"第七条 设备巡检由运维组负责。故障时由值班组代办。");
        var result = ArticleEvidenceSelector.select("设备巡检由谁负责？如果申请单未登记，财务如何核验？",
                List.of(finance,operations),true);
        assertThat(result.items()).containsExactly(finance,operations);
        assertThat(result.requested()).isEqualTo(2);
        assertThat(result.covered()).isEqualTo(2);
        assertThat(result.fallback()).isEqualTo("none");
    }

    @Test
    void fallsBackToAlreadyBudgetedWholeChunksWhenSecondTargetHasNoSignal() {
        var first = chunk(1,"第一条 设备巡检由运维组负责。\n第二条 生产系统定期备份。");
        var second = chunk(2,"第三条 图书借阅期限为两周。");
        var result = ArticleEvidenceSelector.select("设备巡检由谁负责？玄武岩的放射性同位素如何测定？",
                List.of(first,second),true);
        assertThat(result.items()).containsExactly(first,second);
        assertThat(result.ranges()).containsExactly(new SentenceEvidenceSelector.SourceRange(1L,0,first.content().length()),
                new SentenceEvidenceSelector.SourceRange(2L,0,second.content().length()));
        assertThat(result.requested()).isEqualTo(2);
        assertThat(result.covered()).isEqualTo(1);
        assertThat(result.fallback()).isEqualTo("weak_target_signal");
    }

    @Test
    void preservesOriginalNoCandidatePath() {
        var result = ArticleEvidenceSelector.select("设备巡检由谁负责？",List.of(),true);
        assertThat(result.items()).isEmpty();
        assertThat(result.ranges()).isEmpty();
        assertThat(result.fallback()).isEqualTo("no_candidates");
    }

    @Test
    void doesNotSilentlyDropTheFifthTarget() {
        var first = chunk(1,"第一条 设备巡检由运维组负责。");
        var result=ArticleEvidenceSelector.select("巡检谁负责？哪天巡检？如何登记？能否补录？还有谁复查？",List.of(first),true);
        assertThat(result.requested()).isEqualTo(5);
        assertThat(result.fallback()).isEqualTo("too_many_targets");
        assertThat(result.items()).containsExactly(first);
    }
}
