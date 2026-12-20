package com.example.knowledgeagent.rag.service;

import java.util.function.Consumer;

/**
 * 定义 ChatModelService 接口，约定该模块对外提供的能力。
 */
public interface ChatModelService {
    /**
     * 根据 Prompt 生成完整文本回答。
     */
    String chat(String prompt);

    /**
     * 根据 Prompt 生成回答，并通过回调输出流式片段。
     */
    void streamChat(String prompt, Consumer<String> tokenConsumer);

    /** 实验档需要服务端硬性输出预算，未实现的模型不得悄悄忽略限制。 */
    default BudgetedReply chatWithBudget(String prompt, int outputLimit) {
        throw new UnsupportedOperationException("该模型连接未实现有界生成");
    }

    record BudgetedReply(String text, Integer inputTokens, Integer outputTokens, String finishReason) {}
}
