package com.example.knowledgeagent.rag.service.impl;

import com.example.knowledgeagent.rag.dto.ChatHistoryMessage;
import com.example.knowledgeagent.rag.vo.RagSearchItemVO;

import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class RagGroundedSubanswersTest {
    /** 固定输入中的本地显示序号 1 对应实际切片 42。 */
    private static final RagSearchItemVO SOURCE = new RagSearchItemVO(
            9L, "制度.pdf", 42L, 0, "设备巡检由运维组负责。\n发现故障必须\n停止设备。", 1);

    @Test
    void splitsOnlyIndependentQuestionsAndPreservesConditions() {
        assertThat(RagGroundedSubanswers.split("谁负责巡检，如果设备异常，应该怎么处置，能否继续使用？"))
                .containsExactly("谁负责巡检？", "如果设备异常，应该怎么处置？", "能否继续使用？");
        assertThat(RagGroundedSubanswers.split("根据本制度，如果设备异常，应当怎么处置？"))
                .containsExactly("根据本制度，如果设备异常，应当怎么处置？");
        assertThat(RagGroundedSubanswers.split("谁负责检查？何时复核？只按书面流程。"))
                .containsExactly("谁负责检查？何时复核？只按书面流程。");
    }

    @Test
    void allocatesSingleTotalBudgetAndReusesEachGenerationForBothViews() {
        var inputs = new ArrayList<String>();
        var budgets = new ArrayList<Integer>();
        var res = RagGroundedSubanswers.run("谁负责巡检，何时停机，能否继续使用？", List.of(SOURCE), 98,
                (p, b) -> {
                    inputs.add(p);
                    budgets.add(b);
                    return switch (inputs.size()) {
                        case 1 -> "1|运维组|设备巡检由运维组负责";
                        case 2 -> "1|发现故障|发现故障必须停止设备";
                        default -> "无依据";
                    };
                });
        assertThat(inputs).hasSize(3).allSatisfy(p -> assertThat(p).contains(SOURCE.content()));
        assertThat(budgets).containsExactly(33, 33, 32);
        assertThat(res.uncheckedAnswer()).isEqualTo(res.checkedAnswer());
        assertThat(res.checkedCitationIds()).containsExactly(42L);
        assertThat(res.subanswers().get(2).status()).isEqualTo(RagGroundedSubanswers.Status.NO_EVIDENCE);
    }

    @Test
    void checksContiguousOriginalQuoteIgnoringOnlyLayoutWhitespace() {
        var valid = RagGroundedSubanswers.run("什么情况下停机？", List.of(SOURCE), 96,
                (p, b) -> "1|发现故障|发现故障必须停止设备");
        var row = valid.subanswers().get(0);
        assertThat(row.status()).isEqualTo(RagGroundedSubanswers.Status.LOCATED);
        assertThat(SOURCE.content().substring(row.quoteStart(), row.quoteEnd())).isEqualTo("发现故障必须\n停止设备");
        var invalid = RagGroundedSubanswers.run("谁负责巡检？", List.of(SOURCE), 96,
                (p, b) -> "1|运维组|设备巡检停止设备");
        assertThat(invalid.uncheckedAnswer()).isEqualTo("运维组");
        assertThat(invalid.uncheckedCitationIds()).containsExactly(42L);
        assertThat(invalid.checkedCitationIds()).isEmpty();
        assertThat(invalid.checkedAnswer()).contains("引文未通过");
    }

    @Test
    void rejectsOutsideSourceAndKeepsIndependentSupportedAnswer() {
        var res = RagGroundedSubanswers.run("谁负责巡检？什么情况下停机？", List.of(SOURCE), 96,
                (p, b) -> p.endsWith("只回答当前问题：谁负责巡检？\n输出：")
                        ? "1|运维组|设备巡检由运维组负责" : "9|发现故障|发现故障必须停止设备");
        assertThat(res.subanswers().get(1).status()).isEqualTo(RagGroundedSubanswers.Status.SOURCE_NOT_IN_INPUT);
        assertThat(res.checkedAnswer()).contains("1. 运维组", "2. 这一项的引文未通过").doesNotContain("发现故障");
        assertThat(res.checkedCitationIds()).containsExactly(42L);
    }

    @Test
    void keepsGenerationFailureSeparateFromLackOfEvidenceAndHonorsCallLimit() {
        var failed = RagGroundedSubanswers.run("谁负责巡检？何时复查？能否使用？是否登记？", List.of(SOURCE), 96,
                (p, b) -> { throw new IllegalStateException("test"); });
        assertThat(failed.splitDecision()).isEqualTo("unsplit_budget_or_target_limit");
        assertThat(failed.subanswers()).singleElement().satisfies(x -> {
            assertThat(x.tokenBudget()).isEqualTo(96);
            assertThat(x.status()).isEqualTo(RagGroundedSubanswers.Status.MODEL_ERROR);
        });
        var absent = RagGroundedSubanswers.run("谁负责巡检？", List.of(), 96, (p, b) -> { throw new AssertionError(); });
        assertThat(absent.checkedAnswer()).isEqualTo(RagGroundedSubanswers.NO_EVIDENCE);
        assertThat(absent.checkedCitationIds()).isEmpty();
    }
    /** 浏览器新会话会带上刚写入的当前用户问题；此前真实消息不能误当回声。 */
    @Test
    void recognizesOnlyTheCurrentQuestionEcho() {
        String question = "谁审批？";
        var echo = new ChatHistoryMessage("USER", question);
        assertThat(RagServiceImpl.hasNoEarlierExchange(List.of(), question)).isTrue();
        assertThat(RagServiceImpl.hasNoEarlierExchange(List.of(echo), question)).isTrue();
        assertThat(RagServiceImpl.hasNoEarlierExchange(List.of(new ChatHistoryMessage("USER", "之前的问题")), question)).isFalse();
        assertThat(RagServiceImpl.hasNoEarlierExchange(List.of(new ChatHistoryMessage("ASSISTANT", question)), question)).isFalse();
        assertThat(RagServiceImpl.hasNoEarlierExchange(List.of(new ChatHistoryMessage("ASSISTANT", "之前回答"), echo), question)).isFalse();
    }
}
