# Phase 1.1 试点复现

- 先看[问题与处理实验日志](../../docs/rag-evidence-quality-log.md)。本阶段不加入权限规则。
- 固定 [Phase 1 云配置](../phase1/cloud-profile.md)，仓库根目录下载来源，使用项目 PDFBox 对原件运行 [页级导出](../phase1/ExportParserPages.java)。不要对 PDF 提取器生成的文本先做换行转码再计算范围。
- 在两个独立空知识库上进行复跑：`python thesis-corpus/phase1-1/replay.py --pages <PDFBox 页目录> --output <仓库之外的新目录>`。只校标注可加 `--evidence-only`。评估日志和隔离帐号不得提交。
- 在试点服务打开 `RAG_EVIDENCE_TRACE=true`，用输出的问句指纹和知识库 ID 关联 SEARCH/ASK/SSE 的阶段。生产环境默认不打开。
- 金标单片对照使用现有 `RagPromptBuilder`：把 `BuildGoldPrompt.java` 以含项目 RAG 类和运行依赖的类路径编译，再运行 `gold_control.py --pages <PDFBox 页目录> --classpath <已编译诊断类与项目类路径>`。环回模型固定为同一 0.5B 配置；输出仅供私下人工核对。
- `verified-spans.json` 保存元数据。部分试点用例仍使用原有关键词规则，不能外推为论文正式的证据金标。

## 同环境配对比较

1. 冻结诊断版 jar，完成两个空知识库的检索，并记录实际 Embedding 请求。确认环回兼容服务返回真实 512 维且没有降级；只看数据库 1,024 维不足以确认。将原始输出保留在非仓库、权限隔离的路径。
2. 停止诊断版 RAG 服务，启动独立构建的候选版，保持其他服务、模型、语料、知识库和索引不变。执行 `replay.py --pages <页目录> --output <新目录> --paired-with <基线输出目录> --search-only`。两库配对的意义是比较同一索引下的行为，而不是重复记录一份库。
3. 执行 `replay.py --pages <页目录> --output <同一输出目录> --resume-answers --only-runs 1 --only-cases Q01 Q03 Q11 Q12` 逐个生成；失败单列，不计为内容正确。真实前端代理启动后可执行 `browser_regression.py <同一输出目录>`。浏览器输出含用户界面的原始回答，不提交。
4. 用 `summarize_trace.py <输出目录> <同版本 RAG 日志>` 关联阶段，给出文档简称、块序、候选位置和引用计数。公开报告只写可复现的摘要；自然语言答案、范围与引用是否真的支持结论仍须人工核对。
5. 若在端到端验证前崩溃，不把故障计为检索下降。最保守的做法是用同一版本从空库重新开始；已确认索引完整且元数据未变时才用 `--first-existing` 恢复首库。

本轮实际试过 `RAG_ORDINARY_CONTEXT_MAX_CHARS=4500` 与 `2200`；前者是复跑档，后者仅是缩小普通上下文的诊断。不得把两档的答复混成同一配置结果。通过项与未通过项见[阶段验证结论](results.md)。
