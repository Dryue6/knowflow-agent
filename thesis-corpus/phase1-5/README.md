# Phase 1.5 后端定位原文与权限实验准备

验证分支从 `d43a249` 起步；不改默认行为，不是正式 ACL 实验。[完整实验日志](../../docs/rag-evidence-quality-log.md)

1. 按 [Phase 1.3 隔离配置](../phase1-3/README.md)启动 PostgreSQL 17.12、pgvector 0.8.0、Redis 8、Garage S3、后端 JDK 17、固定前端与本地 BGE/Qwen。使用项目 PDFBox 导出公开 PDF 并重建两库。`RAG_EVIDENCE_TRACE=true`，向量门槛 0.80、最终 0.60、候选 30、问答直接命中 2、原文软上限 4,500，关闭其它切块与生成试验。
2. **A**：按 [上一轮 G0 用法](../phase1-4/README.md)跑同一固定整块和模型，测量请求设置 96 输出 token。**B**：对同一库开启 `RAG_SERVER_EVIDENCE_ENABLED=true`，用 `replay_evidence.py --base <私有双库> --pages <页目录> --log <实时RAG日志> --out <私有逐题> --public <可发布摘要>` 跑真实 API。B 不调用模型；输出匹配的原文和引用。逐组校对实际直接候选、原文指纹和引用的原始范围。
3. 同一索引复跑 12 道搜索题，不以 Recall@5 代替回答验收；使用 `../phase1-4/browser_cases.py --cases Q09 Q11 P01` 在新会话中验证实际前端 SSE。SSE 现有外部 DTO 不暴露逐子问 UTF-16 字段；普通 API 的来源位置和脱敏实验轨迹用来核对刷出的原文，不能把网页整体引用当作语义证明。
4. C 和额外 E01–E06 的问答评分以 B 的开发门槛为前提。独立的[权限实验准备](acl-experiment-prep.md)只包含离线方案和标注样表。报告仅公布范围与脱敏统计，不公布私有审计、模型回复或 PDF 原件。
