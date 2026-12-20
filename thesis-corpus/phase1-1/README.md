# Phase 1.1 试点复现

- 先看[问题与处理实验日志](../../docs/rag-evidence-quality-log.md)。本阶段不加入权限规则。
- 固定 [Phase 1 云配置](../phase1/cloud-profile.md)，仓库根目录下载来源，使用项目 PDFBox 对原件运行 [页级导出](../phase1/ExportParserPages.java)。不要对 PDF 提取器生成的文本先做换行转码再计算范围。
- 在两个独立空知识库上进行复跑：`python thesis-corpus/phase1-1/replay.py --pages <PDFBox 页目录> --output <仓库之外的新目录>`。只校标注可加 `--evidence-only`。评估日志和隔离帐号不得提交。
- 在试点服务打开 `RAG_EVIDENCE_TRACE=true`，用输出的问句指纹和知识库 ID 关联 SEARCH/ASK/SSE 的阶段。生产环境默认不打开。
- 金标单片对照使用现有 `RagPromptBuilder`：把 `BuildGoldPrompt.java` 以含项目 RAG 类和运行依赖的类路径编译，再运行 `gold_control.py --pages <PDFBox 页目录> --classpath <已编译诊断类与项目类路径>`。环回模型固定为同一 0.5B 配置；输出仅供私下人工核对。
- `verified-spans.json` 保存元数据。部分试点用例仍使用原有关键词规则，不能外推为论文正式的证据金标。
