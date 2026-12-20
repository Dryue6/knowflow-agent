# Phase 1.2：召回门槛与句段选择

本目录是开发验证，不是正式权限对照实验。先读[实验过程](../../docs/rag-evidence-quality-log.md)和[上一轮报告](../phase1-1/results.md)。起点为 Phase 1.1 的 `88f4547`；不提交 PDF、模型、完整提示词、答案、访问凭据或数据库文件。

## 复跑顺序

1. 按[隔离云配置](../phase1/cloud-profile.md)启动仅限环回的 PostgreSQL 17 + pgvector、Redis、兼容 S3 和前后端。启用 `RAG_EVIDENCE_TRACE=true`，向量最低分 0.80、关键词 0.20、最终 0.60、候选预算 30、问答直接命中上限 2、普通上下文软限 4,500 字符。Embedding 已配环回占位认证；验证 BGE 真实 512 维输出及项目 1,024 维数据库适配，不把正常写入向量表等同于真实模型运行。关闭生成式查询改写，保留规则路径。前端固定 `e2c82a5`、使用真实代理。不要连接生产库。
2. 通过 `../phase1/ExportParserPages.java` 导出 FR-FIN、FR-SEC、LZ-CTRL 和额外资料 TL-FIN、TL-AUD、DS-FIN 的 PDFBox 逐页原文。运行前确认协议中的页序、定位和范围。用 `../phase1-1/replay.py --pages <页目录> --output <私有试点目录> --search-only` 在同一环境新建两库。
3. 从仓库根运行 `python thesis-corpus/phase1-2/sweep.py --pages <页目录> --base <私有试点目录> --log <RAG实时日志> --db <隔离库DSN> --out <结果文件>`。依赖 `psycopg[binary]`。该脚本要求独占 RAG 搜索流量，按请求前后的日志位置读取实际变体与阶段；原始日志不公开。向量精确排序只读、按同一库和同一嵌入变体计算，故意不使用近似索引作为排序真值。正常路径另记 EXPLAIN。
4. `python thesis-corpus/phase1-2/holdout.py --base <私有试点目录> --pages <页目录> --out <结果文件>` 新建额外中文制度库。问题与原文锚点在协议中固定，不用来反复选阈值。这四题是工程复核，不计入最终测试；相同公司、关联版本与题目不能进入未来正式留出评估。
5. 对同一 RAG 构建依次设置 `RAG_SENTENCE_EVIDENCE_ENABLED=false` 和 `true`，等待服务健康后分别运行 `answers.py --base <私有试点目录> --pages <页目录> --log <该档RAG实时日志> --out <该档私有结果>`。原问题、两库数据和缓存条件不变；若候选阶段排序不同，不计为句段选择的纯配对。人工核查完整命题、额外事实、拒答及出处。保留单次模型错误/超时，不能以空结果替代。每档使用 `browser_compare.py --base <私有试点目录> --out <私有浏览器结果> --browser <Chrome可执行文件>` 从真实前端新会话复跑 Q03/Q11；若当前沙箱不支持完整 Chrome 的单实例套接字，固定同版本官方 Headless Shell 并加 `--single-process`。Express 去除前端请求前缀，因此代理配置应为 `BACKEND_API_URL=http://127.0.0.1:8080/api`。完成后可用 `summarize_answers.py` 输出不含问答正文的指标摘要，内容是否受来源支持仍须人工复核。

## 分开读三类结果

- **候选**：正确片段在向量、关键词还是合并前消失；查看实际门槛、Top 30 截断、SQL 计划和精确排名。
- **最终上下文**：选段的直接命中保持不变；按切片内 UTF-16 半开范围重取原句，不能用引用 ID 代替正文核验。
- **生成**：正例以每个要点都受支持为通过；反例明确无依据且没有无关引用。网络或模型失败另列。逐次记录追加至原日志，不覆盖失败及回退。
