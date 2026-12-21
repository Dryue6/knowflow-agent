package com.example.knowledgeagent.rag.service.impl;

import com.alibaba.nacos.common.utils.StringUtils;
import com.example.knowledgeagent.common.api.ErrorCode;
import com.example.knowledgeagent.common.exception.BusinessException;
import com.example.knowledgeagent.config.RagProperties;
import com.example.knowledgeagent.rag.dto.ChatHistoryMessage;
import com.example.knowledgeagent.rag.dto.RagAskRequest;
import com.example.knowledgeagent.rag.dto.RagSearchRequest;
import com.example.knowledgeagent.rag.prompt.RagPromptBuilder;
import com.example.knowledgeagent.rag.service.ChatModelService;
import com.example.knowledgeagent.rag.service.QueryRewriteResult;
import com.example.knowledgeagent.rag.service.QueryRewriteService;
import com.example.knowledgeagent.rag.service.RagService;
import com.example.knowledgeagent.rag.service.RerankService;
import com.example.knowledgeagent.rag.vo.CitationVO;
import com.example.knowledgeagent.rag.vo.RagAnswerVO;
import com.example.knowledgeagent.rag.vo.RagSearchItemVO;
import com.example.knowledgeagent.rag.vo.RagSearchResponseVO;
import com.example.knowledgeagent.rag.vo.RagStreamResult;
import com.example.knowflow.contract.client.DocumentClient;
import com.example.knowflow.contract.dto.DocumentAdjacentContextCommand;
import com.example.knowflow.contract.dto.DocumentFixedContextCommand;
import com.example.knowflow.contract.dto.DocumentKeywordSearchCommand;
import com.example.knowflow.contract.dto.DocumentVectorSearchCommand;
import com.example.knowflow.contract.dto.RagSearchItem;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.apache.poi.util.StringUtil;
import org.springframework.stereotype.Service;
import org.springframework.beans.factory.annotation.Value;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.ArrayList;
import java.util.UUID;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Objects;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

@Service
@RequiredArgsConstructor
@Slf4j
/**
 * 定义 RagServiceImpl 组件，承载对应模块的业务职责。
 */
public class RagServiceImpl implements RagService {
    // 只检查回答开头的明确整体弃答，不将正文中的局部缺失或否定事实当作弃答。
    private static final int ANSWER_PREFIX_LIMIT = 256;
    private static final Pattern NO_EVIDENCE = Pattern.compile(
            "^(?:(?:根据|基于)(?:提供的|给定的)?(?:知识库|上下文|文档|资料)(?:上下文)?[，,:：]?)?"
                    + "(?:当前(?:的)?知识库(?:中|内|里)?|(?:提供的)?上下文(?:中|内|里)?"
                    + "|(?:提供的|现有的?|这些|当前的?)?(?:文档|资料)(?:中|内|里)?)?"
                    + "(?:(?:没有|未)(?:找到|发现|提到|提及|提供|给出|包含|检索到)|找不到|未能找到)"
                    + "(?:关于[^。！？]{1,90}的)?(?:任何|相关|可靠|明确|具体|直接|该问题的)*"
                    + "(?:依据|信息|答案|资料|规定|说明|记录)");

    private final DocumentClient documentClient;
    private final QueryRewriteService queryRewriteService;
    private final RerankService rerankService;
    private final RagProperties ragProperties;
    private final RagPromptBuilder promptBuilder;
    private final ChatModelService chatModelService;
    private final LocalFallbackChatService localFallbackChatService;
    // 仅实验环境显式开启，避免日常记录候选信息；只输出编号、阶段和数值，不输出原文。
    @Value("${rag.evidence-trace:false}")
    private boolean evidenceTrace;
    // 小上下文模型可限制普通证据的总字符；0 保留原行为，不改变固定资料预算或检索 Top-K。
    @Value("${rag.ordinary-context-max-chars:0}")
    private int ordinaryContextMaxChars;
    // 只对照普通证据表达：默认关闭，固定资料和既有召回路径均不受此实验开关影响。
    @Value("${rag.sentence-evidence-enabled:false}")
    private boolean sentenceEvidenceEnabled;
    // 新增实验档默认关闭，保留 Phase 1.2 的整块与旧选句路径。
    @Value("${rag.article-evidence-mode:off}")
    private String articleEvidenceMode;
    @Value("${rag.grounded-enabled:false}")
    private boolean groundedEnabled;
    // Phase 1.5 仅做证据直出；默认关闭，不修改现有检索或模型行为。
    @Value("${rag.server-evidence-enabled:false}")
    private boolean serverEvidenceEnabled;
    @Value("${rag.grounded-audit-dir:}")
    private String groundedAuditDir;
    @Value("${rag.grounded-baseline-measure:false}")
    private boolean groundedBaselineMeasure;
    private static final int GROUNDED_OUTPUT_LIMIT = 96;
    private static final ObjectMapper PRIVATE_AUDIT_MAPPER = new ObjectMapper();

    @Override
    /**
     * 执行 RAG 检索流程。
     *
     * <p>关键词召回先行，能够快速判断知识库是否存在明显相关资料；向量召回只使用主查询做补充，
     * 避免本地 embedding 对多个改写问法逐条推理导致整体回答变慢。</p>
     */
    public RagSearchResponseVO retrieve(RagSearchRequest request) {
        return retrieve(request, "SEARCH");
    }

    /** 分开记录搜索、普通问答及流式问答的检索阶段，不改变候选算法及预算。 */
    private RagSearchResponseVO retrieve(RagSearchRequest request, String path) {
        int topK = request.topK() == null ? ragProperties.topK() : request.topK();
        int candidateTopK = Math.max(topK, ragProperties.candidateTopK());
        QueryRewriteResult rewrite = queryRewriteService.rewrite(request.query());
        List<RagSearchItemVO> keywordCandidates = keywordCandidates(request, rewrite, candidateTopK);
        trace(request, path, "keyword", keywordCandidates,
                "topK=" + topK + ",candidateTopK=" + candidateTopK + ",keywordMin=" + ragProperties.keywordMinScore()
                        + ",finalMin=" + ragProperties.finalMinScore() + ",vectorMin="
                        + (request.minScore() == null ? ragProperties.minScore() : request.minScore()));
        if (keywordCandidates.isEmpty()) {
            trace(request, path, "vector", List.of(), "SKIPPED_EMPTY_KEYWORD");
            // 没有关键词命中时通常代表知识库缺少相关资料，直接进入本地通用回答分支，
            // 避免无资料问题仍触发本地 embedding 推理导致长时间等待。
            log.info("Keyword retrieval found no candidates, skip vector retrieval and use no-context answer path");
            return new RagSearchResponseVO(request.query(), List.of());
        }
        List<RagSearchItemVO> vectorCandidates = vectorCandidates(request, rewrite, candidateTopK, path);
        var merged = mergeCandidates(vectorCandidates, keywordCandidates);
        trace(request, path, "merged", merged, "");
        var ranked = rerankService.rerank(request.query(), rewrite, merged);
        trace(request, path, "rerank_before_threshold", ranked, "");
        var eligible = ranked.stream()
                .filter(item -> item.score() >= ragProperties.finalMinScore()).toList();
        trace(request, path, "rerank_after_threshold", eligible, "");
        List<RagSearchItemVO> chunks = eligible.stream()
                .limit(topK)
                .toList();
        trace(request, path, "direct", chunks, "");
        return new RagSearchResponseVO(request.query(), chunks);
    }

    @Override
    /**
     * 执行非流式问答，先检索上下文再调用聊天模型生成答案。
     */
    public RagAnswerVO ask(RagAskRequest request, List<ChatHistoryMessage> history) {
        var searchRequest = new RagSearchRequest(request.knowledgeBaseId(), request.question(), ragProperties.maxContextChunks(), ragProperties.minScore());
        List<RagSearchItemVO> chunks = retrieve(searchRequest, "ASK").chunks();
        RagContext context = buildContext(request.knowledgeBaseId(), request.question(), chunks);
        traceContext(searchRequest, "ASK", chunks, context);
        if (useServerEvidence(context, history, request.question())) {
            var selected = extractSourceEvidence(searchRequest, context, "ASK");
            return new RagAnswerVO(selected.answer(), selected.citations());
        }
        String prompt = promptBuilder.build(request.question(), history, context.systemConstraints(), context.pinnedContext(), context.retrievedContext());
        if (useGrounded(context, history, request.question())) {
            var output = grounded(request, context, "ASK");
            return new RagAnswerVO(output.checkedAnswer(), groundedCitations(context, output));
        }
        if (groundedBaselineMeasure && groundedAuditDir != null && !groundedAuditDir.isBlank()
                && context.hasAnswerContext()) {
            var measured = chatModelService.chatWithBudget(prompt, GROUNDED_OUTPUT_LIMIT);
            var baseline = new RagAnswerVO(measured.text(), buildAnswerCitations(context, measured.text()));
            appendGroundedAudit(request, "ASK", null, List.of(asUsage(measured, GROUNDED_OUTPUT_LIMIT)));
            return baseline;
        }
        String answer = answerWithSelectedModel(prompt, context);
        return new RagAnswerVO(answer, buildAnswerCitations(context, answer));
    }

    @Override
    /**
     * 执行流式问答，边生成模型输出边返回引用信息。
     */
    public RagStreamResult askStream(RagAskRequest request, List<ChatHistoryMessage> history, Consumer<String> tokenConsumer) {
        var searchRequest = new RagSearchRequest(request.knowledgeBaseId(), request.question(), ragProperties.maxContextChunks(), ragProperties.minScore());
        List<RagSearchItemVO> chunks = retrieve(searchRequest, "SSE").chunks();
        RagContext context = buildContext(request.knowledgeBaseId(), request.question(), chunks);
        traceContext(searchRequest, "SSE", chunks, context);
        if (useServerEvidence(context, history, request.question())) {
            var selected = extractSourceEvidence(searchRequest, context, "SSE");
            tokenConsumer.accept(selected.answer());
            return new RagStreamResult(selected.citations());
        }
        String prompt = promptBuilder.build(request.question(), history, context.systemConstraints(), context.pinnedContext(), context.retrievedContext());
        if (useGrounded(context, history, request.question())) {
            var output = grounded(request, context, "SSE");
            // 实验流先完成原文核对，再展示整批子答；未核对过的正文不进入 SSE。
            tokenConsumer.accept(output.checkedAnswer());
            return new RagStreamResult(groundedCitations(context, output));
        }
        // SSE 增量照常转发，仅保留极短前缀供流结束时筛除明确弃答的引用。
        var answerPrefix = new StringBuilder();
        streamWithSelectedModel(prompt, context, delta -> {
            int left = ANSWER_PREFIX_LIMIT - answerPrefix.length();
            if (delta != null && left > 0) {
                answerPrefix.append(delta, 0, Math.min(left, delta.length()));
            }
            tokenConsumer.accept(delta);
        });
        return new RagStreamResult(buildAnswerCitations(context, answerPrefix.toString()));
    }

    /** 仅普通整块候选的新会话参与；真实历史、固定资料和旧实验保持原有路径。 */
    private boolean useServerEvidence(RagContext context, List<ChatHistoryMessage> history, String question) {
        return serverEvidenceEnabled && !groundedEnabled && hasNoEarlierExchange(history, question)
                && context.systemConstraints().isEmpty() && context.pinnedContext().isEmpty()
                && !sentenceEvidenceEnabled && !"article".equals(articleEvidenceMode) && !"coverage".equals(articleEvidenceMode);
    }

    /**
     * 只发布原样核对过的普通候选范围。保留按子问的模糊与缺证据结果，
     * 不调用模型，不将切片内位置伪装为 PDF 页码。
     */
    private ExtractedEvidence extractSourceEvidence(RagSearchRequest request, RagContext context, String entry) {
        var candidates = context.retrievedContext();
        var source = candidates.stream().collect(Collectors.toMap(RagSearchItemVO::chunkId, x -> x, (x, y) -> x));
        var selected = ServerEvidenceSelector.select(request.query(), candidates);
        var rangesByChunk = new LinkedHashMap<Long, List<ServerEvidenceSelector.Span>>();
        List<String> details = new ArrayList<>();
        List<String> answer = new ArrayList<>();
        for (int i = 0; i < selected.items().size(); i++) {
            var item = selected.items().get(i);
            var accepted = item.state() == ServerEvidenceSelector.State.SUPPORTED ? item.spans().stream()
                    .filter(span -> exactOrigin(span, source.get(span.chunkId()))).toList() : List.<ServerEvidenceSelector.Span>of();
            String state;
            String text;
            if (!accepted.isEmpty()) {
                state = "SUPPORTED";
                text = accepted.stream().map(ServerEvidenceSelector.Span::text).distinct().collect(Collectors.joining("\n\n"));
                for (var span : accepted) rangesByChunk.computeIfAbsent(span.chunkId(), ignored -> new ArrayList<>()).add(span);
            } else if (item.state() == ServerEvidenceSelector.State.AMBIGUOUS) {
                state = "AMBIGUOUS";
                text = "这一项的证据有歧义，暂不引用。";
            } else {
                state = "NONE";
                text = "这一项未找到可靠依据。";
            }
            details.add((i+1) + ":" + state + ":" + accepted.stream()
                    .map(span -> span.chunkId() + ":" + span.start() + ":" + span.end()).collect(Collectors.joining("|")));
            answer.add((selected.items().size() > 1 ? (i+1) + ". " : "") + text);
        }
        List<CitationVO> citations = new ArrayList<>();
        for (var entryByChunk : rangesByChunk.entrySet()) {
            var parent = source.get(entryByChunk.getKey());
            var spans = entryByChunk.getValue().stream().distinct().toList();
            var preview = spans.stream().map(ServerEvidenceSelector.Span::text).collect(Collectors.joining(" / "));
            var ranges = spans.stream().map(span -> "[" + span.start() + "," + span.end() + ")").collect(Collectors.joining(", "));
            citations.add(new CitationVO(parent.documentId(), parent.documentName(), parent.chunkId(), parent.chunkIndex(),
                    preview(preview), parent.score(), null, null, null, "切片内 UTF-16 " + ranges));
        }
        trace(request, entry, "server_evidence", candidates,
                "modelCalls=0,items=" + String.join(";", details));
        String body = citations.isEmpty() && details.stream().noneMatch(x -> x.contains(":AMBIGUOUS:"))
                ? RagGroundedSubanswers.NO_EVIDENCE : String.join("\n\n", answer);
        return new ExtractedEvidence(body, citations);
    }

    /** 防止开发阶段偏移或关联错误：只认同一个候选的真实连续原文。 */
    private static boolean exactOrigin(ServerEvidenceSelector.Span span, RagSearchItemVO parent) {
        return parent != null && Objects.equals(span.documentId(), parent.documentId()) && parent.content() != null
                && span.start() >= 0 && span.end() > span.start() && span.end() <= parent.content().length()
                && parent.content().substring(span.start(), span.end()).equals(span.text());
    }

    private record ExtractedEvidence(String answer, List<CitationVO> citations) {}

    /** 仅用于无历史、无固定资料的新会话；否则完整保留原 Prompt 与行为。 */
    private boolean useGrounded(RagContext context, List<ChatHistoryMessage> history, String question) {
        return groundedEnabled && hasNoEarlierExchange(history, question)
                && context.systemConstraints().isEmpty() && context.pinnedContext().isEmpty()
                && !(sentenceEvidenceEnabled
                || "article".equals(articleEvidenceMode) || "coverage".equals(articleEvidenceMode));
    }

    /**
     * 聊天服务先落库再发送历史，新会话也可能包含本轮问题的单条回声；
     * 原样保留所有真实历史的兼容路径，不能将任意一条旧消息当作回声。
     */
    static boolean hasNoEarlierExchange(List<ChatHistoryMessage> history, String question) {
        if (history == null || history.isEmpty()) return true;
        if (history.size() != 1 || question == null) return false;
        ChatHistoryMessage last = history.get(0);
        return last != null && "USER".equalsIgnoreCase(last.role()) && question.equals(last.content());
    }

    /** 在同一批普通候选上生成一次，再分别取得核对前后视图。 */
    private RagGroundedSubanswers.Result grounded(RagAskRequest request, RagContext context, String entry) {
        var usage = new ArrayList<GroundedUsage>();
        var result = RagGroundedSubanswers.run(request.question(), context.retrievedContext(), GROUNDED_OUTPUT_LIMIT,
                (prompt, limit) -> {
                    try {
                        var reply = chatModelService.chatWithBudget(prompt, limit);
                        usage.add(asUsage(reply, limit));
                        return reply.text();
                    } catch (RuntimeException ex) {
                        usage.add(new GroundedUsage(limit, null, null, "request_error"));
                        throw ex;
                    }
                });
        appendGroundedAudit(request, entry, result, usage);
        return result;
    }

    private static GroundedUsage asUsage(ChatModelService.BudgetedReply reply, int limit) {
        return new GroundedUsage(limit, reply.inputTokens(), reply.outputTokens(), reply.finishReason());
    }

    /** 输出引用仅使用已定位原文的父块；空集不生成相关性猜测。 */
    private List<CitationVO> groundedCitations(RagContext context, RagGroundedSubanswers.Result output) {
        var keys = Set.copyOf(output.checkedCitationIds());
        return buildCitations(context.retrievedContext().stream().filter(item -> keys.contains(item.chunkId())).toList());
    }

    /**
     * 显式启用的隔离实验私有记录，非应用日志；文件权限限制为当前账户。
     * 不生成文件夹、不改变默认路径；保存失败不改变用户结果。外部输出只发布脱敏摘要。
     */
    private void appendGroundedAudit(RagAskRequest request, String entry, RagGroundedSubanswers.Result result,
                                     List<GroundedUsage> usage) {
        if (!evidenceTrace || groundedAuditDir == null || groundedAuditDir.isBlank()) return;
        Path temp = null;
        try {
            Path target = Path.of(groundedAuditDir);
            if (!Files.isDirectory(target)) return;
            var perms = PosixFilePermissions.fromString("rw-------");
            String auditId = UUID.randomUUID().toString();
            temp = Files.createTempFile(target, ".grounded-", ".tmp", PosixFilePermissions.asFileAttribute(perms));
            PRIVATE_AUDIT_MAPPER.writeValue(temp.toFile(),
                    new GroundedAudit(auditId, entry, request.knowledgeBaseId(),
                            Integer.toUnsignedString(request.question().hashCode(), 16), result, usage));
            Files.move(temp, target.resolve(auditId + ".json"), StandardCopyOption.ATOMIC_MOVE);
        } catch (IOException | RuntimeException ex) {
            log.warn("Grounded private audit write failed: {}", ex.getClass().getSimpleName());
        } finally {
            if (temp != null) {
                try { Files.deleteIfExists(temp); } catch (IOException ignored) { /* 不覆盖用户答复。 */ }
            }
        }
    }

    private record GroundedUsage(int budget, Integer inputTokens, Integer outputTokens, String finishReason) {}
    private record GroundedAudit(String generationId, String entry, Long knowledgeBaseId, String questionHash,
                                 RagGroundedSubanswers.Result result, List<GroundedUsage> usage) {}

    /**
     * 使用主查询做向量补召回，并按 chunkId 合并重复候选。
     */
    private List<RagSearchItemVO> vectorCandidates(RagSearchRequest request, QueryRewriteResult rewrite, int candidateTopK, String path) {
        double minScore = request.minScore() == null ? ragProperties.minScore() : request.minScore();
        var variants = primaryQueryVariants(request, rewrite);
        var response = documentClient.vectorSearch(new DocumentVectorSearchCommand(request.knowledgeBaseId(), variants, candidateTopK, minScore));
        if (!ErrorCode.SUCCESS.getCode().equals(response.code())) {
            // 向量召回失败不能影响关键词召回，保留混合检索链路的可用性。
            log.warn("Vector retrieval failed through document-service, continue with keyword candidates: {}", response.message());
            trace(request, path, "vector", List.of(), "ERROR,variants=" + variants.size());
            return List.of();
        }
        var result = toVoList(response.data());
        trace(request, path, "vector", result, "OK,variants=" + variants.size());
        return result;
    }

    /**
     * 只保留一个主查询给向量检索，减少本地 embedding 推理次数。
     *
     * <p>查询改写产生的短语词、核心词和扩展词仍用于关键词召回；这里压缩向量查询数量，
     * 是为了在本地 embedding 模型推理时优先保证问答响应速度。</p>
     */
    private List<String> primaryQueryVariants(RagSearchRequest request, QueryRewriteResult rewrite) {
        if (rewrite.queryVariants() != null && !rewrite.queryVariants().isEmpty()) {
            List<String> selectedVariants = rewrite.queryVariants().stream()
                    .filter(StringUtils::hasText)
                    .limit(5)
                    .toList();
            if (!selectedVariants.isEmpty()) {
                // 输出实际参与向量召回的查询变体，便于排查多路 embedding 召回效果和耗时。
                for (int i = 0; i < selectedVariants.size(); i++) {
                    log.info("当前查询变体[{}]: {}", i + 1, selectedVariants.get(i));
                }
                return selectedVariants;
            }
        }
        log.info("Vector retrieval query variant fallback: {}", request.query());
        return List.of(request.query());
    }

    /** 导出隔离试验的阶段性元数据，保留顺序以便核对重排及最终上下文。 */
    private void trace(RagSearchRequest request, String path, String stage, List<RagSearchItemVO> items, String detail) {
        if (!evidenceTrace) {
            return;
        }
        var ids = items.stream().map(item -> item.documentId() + ":" + item.chunkIndex()
                + ":" + item.chunkId() + ":" + item.score()).toList();
        log.info("RAG_EVIDENCE kb={} q={} path={} stage={} detail={} items={}",
                request.knowledgeBaseId(), Integer.toUnsignedString(request.query().hashCode(), 16),
                path, stage, detail, ids);
    }

    /** 将直接命中、邻片和固定资料分别记录，便于核对入模内容而非只核对搜索结果。 */
    private void traceContext(RagSearchRequest request, String path, List<RagSearchItemVO> direct, RagContext ctx) {
        if (!evidenceTrace) {
            return;
        }
        var ids = direct.stream().map(RagSearchItemVO::chunkId).collect(Collectors.toSet());
        trace(request, path, "system", ctx.systemConstraints(), "");
        trace(request, path, "pinned", ctx.pinnedContext(), "");
        trace(request, path, "adjacent", ctx.retrievedContext().stream()
                .filter(item -> !ids.contains(item.chunkId())).toList(), "");
        trace(request, path, "context", ctx.allChunks(), "");
        if (sentenceEvidenceEnabled || ctx.articleEvidence() != null) {
            // 只记录切片内偏移，不写入制度正文或伪造原 PDF 页码。
            var ranges = ctx.sourceRanges().stream().map(range -> range.chunkId() + ":"
                    + range.utf16Start() + ":" + range.utf16End()).toList();
            var coverage = ctx.articleEvidence();
            String detail = coverage == null ? "" : ",mode=" + articleEvidenceMode
                    + ",targets=" + coverage.requested() + ",covered=" + coverage.covered()
                    + ",fallback=" + coverage.fallback();
            trace(request, path, "sentence_evidence", ctx.retrievedContext(),
                    "utf16ChunkRanges=" + ranges + ",ordinaryChars=" + ctx.retrievedContext().stream()
                            .map(RagSearchItemVO::content).mapToInt(value -> value == null ? 0 : value.length()).sum() + detail);
        }
    }

    /**
     * 通过 document-service 执行关键词召回，RAG 服务不再直接访问文档表。
     */
    private List<RagSearchItemVO> keywordCandidates(RagSearchRequest request, QueryRewriteResult rewrite, int candidateTopK) {
        var response = documentClient.keywordSearch(new DocumentKeywordSearchCommand(
                request.knowledgeBaseId(),
                rewrite.phraseTerms(),
                rewrite.coreTerms(),
                rewrite.expandedTerms(),
                candidateTopK,
                ragProperties.keywordMinScore()));
        if (!ErrorCode.SUCCESS.getCode().equals(response.code())) {
            throw new BusinessException(ErrorCode.INTERNAL_ERROR, response.message());
        }
        return toVoList(response.data());
    }

    /**
     * 将 document-service 返回的跨服务 DTO 转成 RAG 内部 VO。
     */
    private List<RagSearchItemVO> toVoList(List<RagSearchItem> items) {
        if (items == null || items.isEmpty()) {
            return List.of();
        }
        return items.stream()
                .map(item -> new RagSearchItemVO(item.documentId(), item.documentName(), item.chunkId(), item.chunkIndex(), item.content(), item.score()))
                .toList();
    }

    @SafeVarargs
    /**
     * 合并多路候选结果，同一切片保留分数最高的一条。
     */
    private final List<RagSearchItemVO> mergeCandidates(List<RagSearchItemVO>... groups) {
        return List.of(groups).stream()
                .flatMap(List::stream)
                .collect(Collectors.toMap(RagSearchItemVO::chunkId, item -> item, (a, b) -> a.score() >= b.score() ? a : b))
                .values()
                .stream()
                .toList();
    }

    /**
     * 构建最终喂给模型的上下文，固定约束优先于普通召回内容。
     */
    private RagContext buildContext(Long knowledgeBaseId, String question, List<RagSearchItemVO> retrievedContext) {
        List<RagSearchItemVO> systemConstraints = fixedContext(knowledgeBaseId, "SYSTEM", ragProperties.systemConstraintMaxChunks());
        List<RagSearchItemVO> pinnedContext = fixedContext(knowledgeBaseId, "PINNED", ragProperties.pinnedMaxChunks());
        Set<Long> fixedChunkIds = new LinkedHashSet<>();
        systemConstraints.forEach(item -> fixedChunkIds.add(item.chunkId()));
        pinnedContext.forEach(item -> fixedChunkIds.add(item.chunkId()));
        // 普通召回中如果已经包含系统约束或固定资料，需要去重，避免模型上下文重复放大同一段内容。
        List<RagSearchItemVO> expandedRetrievedContext = expandRetrievedContext(knowledgeBaseId, retrievedContext);
        List<RagSearchItemVO> ordinary = expandedRetrievedContext.stream()
                .filter(item -> !fixedChunkIds.contains(item.chunkId()))
                .toList();
        var directIds = retrievedContext.stream().map(RagSearchItemVO::chunkId).collect(Collectors.toSet());
        List<RagSearchItemVO> budgeted = budgetOrdinaryContext(ordinary, directIds, ordinaryContextMaxChars);
        // 两个实验档只处理已预算的普通候选，不接触固定资料或改变召回结果。
        var article = ("article".equals(articleEvidenceMode) || "coverage".equals(articleEvidenceMode))
                ? ArticleEvidenceSelector.select(question, budgeted, "coverage".equals(articleEvidenceMode)) : null;
        var evidence = article != null ? new SentenceEvidenceSelector.Selection(article.items(), article.ranges())
                : sentenceEvidenceEnabled ? SentenceEvidenceSelector.select(question, budgeted)
                : new SentenceEvidenceSelector.Selection(budgeted, List.of());
        List<RagSearchItemVO> normalContext = evidence.items();
        List<RagSearchItemVO> allChunks = dedupe(systemConstraints, pinnedContext, normalContext);
        // 系统约束只限制模型行为，不代表当前问题找到了可引用资料；
        // 只有固定资料或普通检索资料命中时，才向前端返回 citations。
        boolean hasAnswerContext = !pinnedContext.isEmpty() || !normalContext.isEmpty();
        return new RagContext(systemConstraints, pinnedContext, normalContext, allChunks, hasAnswerContext, evidence.sourceRanges(), article);
    }

    /**
     * 先给直接命中留容量，再补邻片，最后保持原有编排顺序。
     * 不截断切片正文；若第一条直接证据自身超限，保留它作为软上限例外。
     * 这个字符预算不是模型的 token 级上限，也不作用于 SYSTEM、PINNED 或聊天历史。
     */
    static List<RagSearchItemVO> budgetOrdinaryContext(List<RagSearchItemVO> ordinary, Set<Long> directIds, int cap) {
        if (cap <= 0 || ordinary.isEmpty()) {
            return ordinary;
        }
        var keep = new LinkedHashSet<Long>();
        long used = 0;
        for (var item : ordinary) {
            if (!directIds.contains(item.chunkId())) {
                continue;
            }
            int size = item.content() == null ? 0 : item.content().length();
            if (keep.isEmpty() || used + size <= cap) {
                keep.add(item.chunkId());
                used += size;
            }
        }
        for (var item : ordinary) {
            if (directIds.contains(item.chunkId())) {
                continue;
            }
            int size = item.content() == null ? 0 : item.content().length();
            if (used + size <= cap) {
                keep.add(item.chunkId());
                used += size;
            }
        }
        return ordinary.stream().filter(item -> keep.contains(item.chunkId())).toList();
    }

    /**
     * 查询系统约束或固定资料文档，按优先级稳定注入问答上下文。
     */
    private List<RagSearchItemVO> fixedContext(Long knowledgeBaseId, String level, int limit) {
        if (knowledgeBaseId == null || limit <= 0) {
            return List.of();
        }
        var response = documentClient.fixedContext(new DocumentFixedContextCommand(knowledgeBaseId, level, limit));
        if (!ErrorCode.SUCCESS.getCode().equals(response.code())) {
            throw new BusinessException(ErrorCode.INTERNAL_ERROR, response.message());
        }
        return toVoList(response.data());
    }

    /**
     * 在最终回答上下文阶段补齐命中 chunk 的前后相邻片段。
     *
     * <p>向量召回仍只负责找相关片段；这里默认各取 1 个相邻 chunk，解决短 chunk 或 OCR chunk
     * 命中后缺少标题、说明文字和上下文的问题。扩展失败时降级为原始命中结果，避免影响问答可用性。</p>
     */
    private List<RagSearchItemVO> expandRetrievedContext(Long knowledgeBaseId, List<RagSearchItemVO> retrievedContext) {
        if (knowledgeBaseId == null || retrievedContext == null || retrievedContext.isEmpty()) {
            return retrievedContext == null ? List.of() : retrievedContext;
        }
        List<DocumentAdjacentContextCommand.Anchor> anchors = retrievedContext.stream()
                .filter(item -> item.documentId() != null && item.chunkIndex() != null)
                .map(item -> new DocumentAdjacentContextCommand.Anchor(item.documentId(), item.chunkIndex(), item.chunkId()))
                .toList();
        if (anchors.isEmpty()) {
            return retrievedContext;
        }
        var response = documentClient.adjacentContext(new DocumentAdjacentContextCommand(
                knowledgeBaseId,
                anchors,
                1,
                Math.max(2, anchors.size() * 2)));
        if (!ErrorCode.SUCCESS.getCode().equals(response.code())) {
            log.warn("Adjacent context retrieval failed, continue with direct hits: {}", response.message());
            return retrievedContext;
        }
        List<RagSearchItemVO> adjacentContext = toVoList(response.data());
        List<RagSearchItemVO> expanded = interleaveAdjacentContext(retrievedContext, adjacentContext);
        log.info("RAG 上下文扩展完成，directHits={}, adjacentHits={}, expandedChunks={}, ocrDirectHits={}",
                retrievedContext.size(), adjacentContext.size(), expanded.size(), ocrHitCount(retrievedContext));
        for (RagSearchItemVO item : retrievedContext) {
            log.info("RAG 命中切片，documentId={}, chunkIndex={}, ocr={}, expandedAdjacent={}",
                    item.documentId(), item.chunkIndex(), isDocxOcrChunk(item), hasAdjacent(item, adjacentContext));
        }
        return expanded;
    }

    /**
     * 按“前文 -> 命中 -> 后文”的顺序组织上下文，保证模型阅读顺序尽量接近原文。
     */
    private List<RagSearchItemVO> interleaveAdjacentContext(List<RagSearchItemVO> directHits, List<RagSearchItemVO> adjacentContext) {
        Map<String, RagSearchItemVO> adjacentByPosition = new HashMap<>();
        for (RagSearchItemVO item : adjacentContext) {
            adjacentByPosition.put(positionKey(item.documentId(), item.chunkIndex()), item);
        }
        Set<Long> seen = new LinkedHashSet<>();
        List<RagSearchItemVO> result = new ArrayList<>();
        for (RagSearchItemVO hit : directHits) {
            addIfPresent(result, seen, adjacentByPosition.get(positionKey(hit.documentId(), hit.chunkIndex() == null ? null : hit.chunkIndex() - 1)));
            addIfPresent(result, seen, hit);
            addIfPresent(result, seen, adjacentByPosition.get(positionKey(hit.documentId(), hit.chunkIndex() == null ? null : hit.chunkIndex() + 1)));
        }
        for (RagSearchItemVO item : adjacentContext) {
            addIfPresent(result, seen, item);
        }
        return result;
    }

    /**
     * 对 chunkId 去重追加上下文，避免关键词召回自带相邻片段时重复进入提示词。
     */
    private void addIfPresent(List<RagSearchItemVO> result, Set<Long> seen, RagSearchItemVO item) {
        if (item != null && item.chunkId() != null && seen.add(item.chunkId())) {
            result.add(item);
        }
    }

    /**
     * 判断命中切片是否已经成功补齐前后相邻 chunk，用于检索日志排障。
     */
    private boolean hasAdjacent(RagSearchItemVO hit, List<RagSearchItemVO> adjacentContext) {
        if (hit.chunkIndex() == null) {
            return false;
        }
        String previous = positionKey(hit.documentId(), hit.chunkIndex() - 1);
        String next = positionKey(hit.documentId(), hit.chunkIndex() + 1);
        return adjacentContext.stream()
                .map(item -> positionKey(item.documentId(), item.chunkIndex()))
                .anyMatch(key -> key.equals(previous) || key.equals(next));
    }

    /**
     * 统计直接命中的 DOCX OCR chunk 数量，方便判断图片文字召回是否需要相邻上下文辅助。
     */
    private long ocrHitCount(List<RagSearchItemVO> chunks) {
        return chunks.stream().filter(this::isDocxOcrChunk).count();
    }

    /**
     * DOCX OCR chunk 使用稳定前缀写入正文，无需跨服务传 metadata 即可识别。
     */
    private boolean isDocxOcrChunk(RagSearchItemVO item) {
        return item != null && item.content() != null && item.content().contains("【图片OCR DOCX");
    }

    /**
     * 生成文档内 chunk 位置 key。
     */
    private String positionKey(Long documentId, Integer chunkIndex) {
        return documentId + ":" + chunkIndex;
    }

    @SafeVarargs
    /**
     * 按 chunkId 对多个上下文分组去重，保持传入分组的优先顺序。
     */
    private final List<RagSearchItemVO> dedupe(List<RagSearchItemVO>... groups) {
        Set<Long> seen = new LinkedHashSet<>();
        List<RagSearchItemVO> result = new ArrayList<>();
        for (List<RagSearchItemVO> group : groups) {
            for (RagSearchItemVO item : group) {
                if (seen.add(item.chunkId())) {
                    result.add(item);
                }
            }
        }
        return result;
    }

    /**
     * 基于召回切片生成引用来源，详细页码和段落后续可继续由 document-service 提供富化接口。
     */
    private List<CitationVO> buildAnswerCitations(RagContext context, String answer) {
        if (!context.hasAnswerContext() || isExplicitAbstention(answer)) {
            return List.of();
        }
        return buildCitations(context.allChunks());
    }

    /** 只抑制模型明确表示缺乏依据时的候选引用，不把该检测等同于事实核验。 */
    static boolean isExplicitAbstention(String answer) {
        if (answer == null || answer.isBlank()) {
            return false;
        }
        String prefix = answer.substring(0, Math.min(ANSWER_PREFIX_LIMIT, answer.length()))
                .replaceAll("[\\s\\p{Z}]+", "").replaceFirst("^[#*「“《‘『]+", "");
        return prefix.startsWith(RagPromptBuilder.NO_EVIDENCE_ANSWER)
                || NO_EVIDENCE.matcher(prefix).find();
    }

    /**
     * 根据是否命中知识库资料选择回答模型。
     *
     * <p>命中知识库时走配置的 Chat Model（当前部署为 DeepSeek API），保证带资料回答质量；
     * 未命中知识库时走本地 qwen2.5，满足“没有相关文档也要给出通用回答”的产品要求。</p>
     */
    private String answerWithSelectedModel(String prompt, RagContext context) {
        if (!context.hasAnswerContext()) {
            log.info("No answer context found in knowledge base, use local fallback chat model");
            return localFallbackChatService.chat(prompt);
        }
        return chatModelService.chat(prompt);
    }

    /**
     * 流式问答沿用同一套模型选择规则，保持 SSE 和非流式接口行为一致。
     */
    private void streamWithSelectedModel(String prompt, RagContext context, Consumer<String> tokenConsumer) {
        if (!context.hasAnswerContext()) {
            log.info("No answer context found in knowledge base, stream with local fallback chat model");
            localFallbackChatService.streamChat(prompt, tokenConsumer);
            return;
        }
        chatModelService.streamChat(prompt, tokenConsumer);
    }

    /**
     * 基于召回切片生成引用来源，详细页码和段落后续可继续由 document-service 提供富化接口。
     */
    private List<CitationVO> buildCitations(List<RagSearchItemVO> chunks) {
        return chunks.stream()
                .map(item -> new CitationVO(item.documentId(), item.documentName(), item.chunkId(), item.chunkIndex(),
                        preview(item.content()), item.score(), null, null, null, null))
                .toList();
    }

    /**
     * 截取引用预览文本，避免聊天响应携带过长上下文。
     */
    private String preview(String content) {
        if (content == null) {
            return "";
        }
        String normalized = content.replaceAll("\\s+", " ").trim();
        return normalized.length() <= 180 ? normalized : normalized.substring(0, 180);
    }

    private record RagContext(
            List<RagSearchItemVO> systemConstraints,
            List<RagSearchItemVO> pinnedContext,
            List<RagSearchItemVO> retrievedContext,
            List<RagSearchItemVO> allChunks,
            boolean hasAnswerContext,
            List<SentenceEvidenceSelector.SourceRange> sourceRanges,
            ArticleEvidenceSelector.Result articleEvidence
    ) {
    }
}
