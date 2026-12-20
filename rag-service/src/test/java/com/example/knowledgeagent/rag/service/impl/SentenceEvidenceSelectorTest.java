package com.example.knowledgeagent.rag.service.impl;

import com.example.knowledgeagent.rag.vo.RagSearchItemVO;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class SentenceEvidenceSelectorTest {
    /** 用正文问法而非来源标题打分，保留原引用身份和 UTF-16 块内范围。 */
    @Test
    void selectVerbatimSentenceAndPreserveSourceIdentity() {
        var item = source(21L, "😀第三条 中心主任主持例会。\n第四条 林工负责设备巡检。\n第五条 沿用旧表。");
        var title = source(22L, "办公规程\n办公规程是本办公室制度。");
        var selected = SentenceEvidenceSelector.select("办公规程中，谁负责设备巡检？", List.of(title, item));

        assertThat(selected.items()).hasSize(1);
        var excerpt = selected.items().get(0);
        assertThat(excerpt.content()).isEqualTo("第四条 林工负责设备巡检。");
        assertThat(excerpt.documentId()).isEqualTo(item.documentId());
        assertThat(excerpt.documentName()).isEqualTo(item.documentName());
        assertThat(excerpt.chunkId()).isEqualTo(item.chunkId());
        assertThat(excerpt.chunkIndex()).isEqualTo(item.chunkIndex());
        assertThat(excerpt.score()).isEqualTo(item.score());
        assertThat(selected.sourceRanges()).hasSize(1);
        var range = selected.sourceRanges().get(0);
        assertThat(range.chunkId()).isEqualTo(21L);
        assertThat(range.utf16Start()).isGreaterThan(0);
        assertThat(item.content().substring(range.utf16Start(), range.utf16End())).isEqualTo(excerpt.content());
    }

    /** 不在分号或跨行编号内切断条件，同时保留随后对同一条规则的例外或否定。 */
    @Test
    void preservesExceptionAndNegation() {
        var item = source(31L, "各部门每周召开例会。\n第六条 工单可由本组复核；仅限当日已登记。"
                + "但存档工单不得再复核。\n第七条 归还办公室钥匙。");

        var selected = SentenceEvidenceSelector.select("已登记工单可以复核吗？", List.of(item));

        assertThat(selected.items()).singleElement().extracting(RagSearchItemVO::content)
                .isEqualTo("第六条 工单可由本组复核；仅限当日已登记。但存档工单不得再复核。");
    }

    /** 短清单的领起句与全部并列列项共同保留，不只抽中含问题词的领起句。 */
    @Test
    void keepsOrderedListWithItsLead() {
        var item = source(51L, "第四条 交接材料包含：\n1.签收凭据\n2.编号单\n3.移交目录\n第五条 出入访客需登记。");

        var selected = SentenceEvidenceSelector.select("交接材料包含什么？", List.of(item));

        assertThat(selected.items()).singleElement().extracting(RagSearchItemVO::content)
                .isEqualTo("第四条 交接材料包含：\n1.签收凭据\n2.编号单\n3.移交目录");
    }

    /** 两个独立问题对应不同切片；重复命中词的候选不挤掉另一事实。 */
    @Test
    void retainsMultipleFactsFromDifferentSources() {
        var first = source(61L, "猫舍执行日常记录。设备巡检由后勤组执行。");
        var duplicate = source(62L, "设备巡检由后勤组执行。");
        var second = source(63L, "到访前无需通知。接驳车辆不得驶入内院。");

        var selected = SentenceEvidenceSelector.select("谁执行设备巡检？接驳车辆能否驶入内院？",
                List.of(second, duplicate, first));

        assertThat(selected.items()).extracting(RagSearchItemVO::chunkId).containsExactly(63L, 62L);
        assertThat(selected.items()).extracting(RagSearchItemVO::content)
                .containsExactly("接驳车辆不得驶入内院。", "设备巡检由后勤组执行。");
    }

    /** 无共享线索时退回相同候选，不假定语义召回提供的证据一定无效。 */
    @Test
    void fallsBackWhenNoLexicalEvidence() {
        var items = List.of(source(71L, "接驳车辆不得驶入内院。"));
        var selected = SentenceEvidenceSelector.select("怎么申报奖学金？", items);
        assertThat(selected.items()).containsExactlyElementsOf(items);
        assertThat(selected.sourceRanges()).isEmpty();
        assertThat(SentenceEvidenceSelector.select("缺资料？", List.of()).items()).isEmpty();
    }

    /** 构建带文档和切片元数据的通用示例，不使用试点问句或金标。 */
    private static RagSearchItemVO source(long chunkId, String evidence) {
        return new RagSearchItemVO(11L, "示例制度", chunkId, 1, evidence, 0.91);
    }
}
