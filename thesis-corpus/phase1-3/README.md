# Phase 1.3：验证多子问证据保全

从 `d2b99c9` 开出的只读语料验证分支。不做真正的权限比较，不改主分支默认运行行为。计划、样本和结论见本目录与[论文实验日志](../../docs/rag-evidence-quality-log.md)。

## 四档配置

固定上一轮云设置：PostgreSQL 17.12、pgvector 0.8.0、Redis 8、隔离 S3、JDK 17、前端 `e2c82a5`、BGE-small-zh-v1.5 与 Qwen2.5 0.5B。普通上下文软限 4,500 字符，直接命中 2、候选预算 30、向量最低分 0.80、最终 0.60。保持同一库索引不变，模型缓存不是延迟对照条件。

- A：`RAG_SENTENCE_EVIDENCE_ENABLED=false`，`RAG_ARTICLE_EVIDENCE_MODE=off`。
- B：`RAG_SENTENCE_EVIDENCE_ENABLED=true`，`RAG_ARTICLE_EVIDENCE_MODE=off`。
- C：关闭旧选句，`RAG_ARTICLE_EVIDENCE_MODE=article`。
- D：关闭旧选句，`RAG_ARTICLE_EVIDENCE_MODE=coverage`。
- 0.70 是单独的组合复核，只有 D 过主验收才触发；不把上一轮的 90% 直接当成本轮数字。

## 复现与评分

1. 下载来源，在隔离运行环境用项目 `ExportParserPages.java` 导出原版 PDF 各页。原件不进 Git。启用 `RAG_EVIDENCE_TRACE=true`，服务只监听隔离通道或环回。
2. 用 `../phase1-1/replay.py --search-only` 新建两空库仿真；原 12 题都记录搜索结果，复跑时对同一索引使用 `--paired-with`。用 `evaluate.py --gold-only` 重新定位冻结 PDFBox 证据，偏移不能套用到其他解析器。
3. 对每档运行 `run_mode.py --base <试点私有目录> --log <同档RAG实时日志> --out <私有JSON> --replicate-out <第二库私有JSON>`，复跑 Q01/Q03/Q08/Q09/Q11/Q12。保持同题两库顺序一致，候选中的来源原文仍需核对。用 `evaluate.py --run-dir ... --library 1或2` 记录不同事实在实际 Prompt 和实际引用中的支持率；若候选、门槛或模型配置变动，不应把结果归因于选段。
4. `prepare_holdout.py` 验证独立复核题所依赖的原文是否在索引中。题与金标在看答案前冻结。追加的复核题首先用于工程门槛，不是论文正式留出。不能用这些问题编辑算法的特例词或写提示词答案。
5. 用 `browser_cases.py --cases Q09 Q11` 走真实前端新会话；Express 的上游基地址为 `http://127.0.0.1:8080/api`。固定 Chrome 143 官方 Headless Shell，隔离环境可加 `--single-process`。HTTP、流完成、事实与引用分别验收；SSE 成功不等于内容正确。
6. 发布时仅保留来源偏移、匿名事实 ID、脱敏逐题指标与文字结论。完整 prompt、模型输出、SQL 运行产物、账户与真实文档不推送。
