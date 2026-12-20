# Phase 1.4：逐子问生成与同次引文核查

从 `f2c847f` 派生，仅验证生成方式，不改变召回或权限，不将实验设为默认。[实验日志](../../docs/rag-evidence-quality-log.md)

- **G0**：原整块 Prompt、同模型，一次生成，明确输出上限 96。
- **G1**：同一批整块输入，每个子问得到来源编号、短答和短引文。最多 3 次调用，分摊同一 96 生成预算，不重新检索；分不清的保留整题。
- **G2**：应用同一 G1 模型输出，检查引文编号与连续原文，不追加模型调用。应用只返回核对后视图。G1 只能由隔离私有审计回放，不是对外 API。
- 字符串定位只证明引文存在，不保证其中主体、职责、否定或数额支持短答。人工判分见[评分口径](scoring-rubric.md)。

## 隔离复现

1. 按 [Phase 1.3 环境](../phase1-3/README.md)启动同模型、数据库、向量与前端，固定 0.80、候选 30、直接命中 2、普通原文软上限 4,500。**不开旧选句或条款选择**。下载公开来源，运行 Phase 1.1 的 PDFBox 和双库脚本；独立 E01–E06 索引见 Phase 1.3。P01 正文来自本目录。
2. 仅在受保护的本地隔离目录显式设置 `RAG_EVIDENCE_TRACE=true`、`RAG_GROUNDED_AUDIT_DIR=<真实存在的私有目录>`。G0 测量模式使用 `RAG_GROUNDED_BASELINE_MEASURE=true`，G2 使用 `RAG_GROUNDED_ENABLED=true`，分别运行 `replay_generation.py --base <试点目录> --log <该次RAG日志> --audit <隔离审计> --out <私有输出> --mode G0或G2`。同一次 G2 请求之后的私有文件同时提供 G1/G2，脚本核对 G2 真实返回和审计一致。输出必须在 Git 工作树外。
3. 固定前端的真实代理使用 `BACKEND_API_URL=http://127.0.0.1:8080/api`。用 `browser_cases.py` 从新会话跑 Q09/Q11/P01，监督 SSE 完结和首段核对正文。官方同版本 Headless Shell 在隔离环境可加 `--single-process`。
4. `audit.py` 发布脱敏逐题指标：候选顺序、输入指纹相等、同次生成、括号内实际 token 使用和人工语义评分。只发布公开来源锚点与脱敏统计，不发布 PDF、模型、私有输入/回复、隔离会话或原始审计。
