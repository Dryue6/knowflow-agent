# KnowFlowAgent 中文 RAG 基线试点

范围：公开中文文档、小样本、现有无 ACL 的 RAG。角色字段是下一阶段使用的人工模拟标签，不代表企业真实授权。试点使用福瑞医疗、立中集团；两家公司及其关联版本作为开发用语料，不能进入最终测试集。

## 输入和测试入口

1. 从仓库根目录运行 `python thesis-corpus/download_sources.py`，以 `sources.json` 为来源，PDF 不提交。试点使用 FR-FIN、FR-SEC、LZ-CTRL。
2. 按根目录 README 启动**隔离**后端、存储、向量模型与主回答模型。新库只执行基础初始化 00–40；90/95 是旧库迁移，须按旧库版本另行检查。不要在生产库运行。
3. 先执行 `python thesis-corpus/phase1/verify_baseline.py --evidence-only --output <全新的仓库外结果目录>`。需要 Poppler 的 `pdftotext`，也可用 `--page-text-dir` 提供实际项目 PDFBox 逐页导出，文件命名为 `<docId>-<1基页序>.txt`。`ExportParserPages.java` 用项目解析器关闭 OCR 后生成该文件；需将 document-service 类、公共类和 Maven 运行依赖置于 Java classpath。页内偏移采用 UTF‑16、左闭右开，绑定该页导出字节的 SHA‑256；两种解析器产生的偏移不可互换。
4. 运行 `python thesis-corpus/phase1/verify_baseline.py --api http://127.0.0.1:8080 --output <另一个仓库外结果目录>`。它会注册一个全新的本地测试用户，建两个新知识库，从普通上传开始跑索引、原始片段、12 道检索题、第一轮问答、重建索引与 SSE。CPU 时间有限时可附 `--ask Q01 Q02 Q03 Q11`，两轮全部检索仍执行，仅缩小生成样本。重复运行只会新建试点记录，不自动删库。需要界面冒烟时，用独立本地测试账户打开真实前端；也可用 `python thesis-corpus/phase1/verify_frontend.py <前一步结果目录>`，需要 Python Playwright 与 Chromium，真实代理模式前端监听本机 3000。脚本可以自行注册临时账户、用独立单源知识库跑正向对照，并校验 UI 回答词、引用与 SSE 完结。不把运行中的账号数据放进 Git。
5. 检索只以应命中的同一文档和锚点核对证据，输出的首轮回答词检查不是自动准确率。入模上下文和切片引用并不等价；复跑按证据 ID 比较，不比两轮动态 chunk ID 或措辞。无证据题不进入 Recall@K 分母。
6. 原始响应、账号、规范化完整正文、企业 PDF、日志、模型和数据库文件均只留验证环境；报告仅提交汇总、短定位锚点与来源信息。

## 识别结果边界

- `preview-text` 对 PDF 的原设计是拒绝并提示用原文件预览。从原 PDF 核对条款，用实际项目解析器／切片证明不是页面显示差异。切片横跨页时，现有引用页码是切片起始页，不保证就是答案所在页。
- 默认 Compose 不等于隔离云验证配置。必须记录模型、维度、阈值、OCR、存储与服务发现实际采用的配置；无主回答模型或发生降级必须单列。
- 同义无字面命中时记录原项目关键词门槛行为；本轮不修改召回、重排或模型提示词。正式角色授权留下一阶段。
