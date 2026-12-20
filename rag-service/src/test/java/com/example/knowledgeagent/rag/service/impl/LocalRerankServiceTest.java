package com.example.knowledgeagent.rag.service.impl;

import com.example.knowledgeagent.config.RagProperties;
import com.example.knowledgeagent.rag.service.QueryRewriteResult;
import com.example.knowledgeagent.rag.vo.RagSearchItemVO;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class LocalRerankServiceTest {
    /** 证据更充分的切片不能因为两个展示分都饱和为 1 而丢掉优先级。 */
    @Test
    void saturatedDisplayScoresStillOrderByRawRelevance() {
        var properties = new RagProperties(1800, 300, 5, 0.8, 2, 8, 12, 8, 30, 0.2, 0.6, null, null);
        var service = new LocalRerankService(properties);
        var weak = new RagSearchItemVO(1L, "测试制度", 10L, 3, "差旅报销规则、票据", 1.0);
        var strong = new RagSearchItemVO(1L, "测试制度", 20L, 4, "差旅报销规则、票据和审批", 1.0);
        var rewrite = new QueryRewriteResult("差旅报销票据审批", List.of(),
                List.of("差旅", "报销", "票据", "审批"), List.of(), List.of());

        var result = service.rerank(rewrite.originalQuery(), rewrite, List.of(weak, strong));
        assertThat(result).extracting(RagSearchItemVO::chunkId).containsExactly(20L, 10L);
        assertThat(result).extracting(RagSearchItemVO::score).containsExactly(1.0, 1.0);
    }

    /** 完全同分时使用固定的文档、片段顺序，而非依赖候选的进入顺序。 */
    @Test
    void tiesAreIndependentOfInputOrder() {
        var properties = new RagProperties(1800, 300, 5, 0.8, 2, 8, 12, 8, 30, 0.2, 0.6, null, null);
        var service = new LocalRerankService(properties);
        var first = new RagSearchItemVO(1L, "制度", 10L, 3, "差旅规则", 1.0);
        var second = new RagSearchItemVO(1L, "制度", 20L, 4, "差旅规则", 1.0);
        var rewrite = new QueryRewriteResult("差旅", List.of(), List.of("差旅"), List.of(), List.of());
        assertThat(service.rerank("差旅", rewrite, List.of(second, first)))
                .extracting(RagSearchItemVO::chunkId).containsExactly(10L, 20L);
    }
}
