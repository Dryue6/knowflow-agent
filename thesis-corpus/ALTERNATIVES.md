# 中文企业语料：后续备选

首批原件索引见 [README](README.md)。以下只列来源和选用条件，暂不下载、不列入正式测试。

## 可追加的企业原件

| 优先级 | 来源 | 适用场景 | 取舍依据 |
| --- | --- | --- | --- |
| 高 | [福蓉科技：外部信息报送和使用管理制度](https://static.cninfo.com.cn/finalpage/2025-08-27/1224575429.PDF) | 对外报送、保密承诺、知情人处理 | 可补跨组织角色。附件为样表，空字段不作为事实。 |
| 高 | [福瑞医疗：信息披露管理制度](https://static.cninfo.com.cn/finalpage/2025-04-22/1223187280.PDF) | 披露范围和新闻采访权限 | 可与首批保密、内部报告做跨文档题；必须与同公司材料同组。 |
| 高 | [博苑股份：关联交易管理制度](https://static.cninfo.com.cn/finalpage/2025-08-20/1224517899.PDF) | 采购、销售、关联交易与审议 | 条款清晰。先选正文可定位的题，不先做复杂金额计算。 |
| 中 | [华为供应商社会责任行为准则](https://www.huawei.com/cn/sustainability/sustainability-report/huawei-supplier-social-responsibility-code-of-conduct) | 审核、采购准入、诚信廉洁 | 适合供应商问答或对照；网页需保存取用日期。 |
| 中 | [联想供应商行为准则](https://p4-ofp.static.pub/ShareResource/ww/docs/Supplier-Code-of-Conduct-v1.7_CN.pdf) · [宁德时代行为准则](https://www.catl.com/uploads/1/file/public/202512/20251222142321_t6id69o8gh.pdf) | 供应链合规、员工与供应商角色 | 跨公司类似术语可用作干扰。公开准则本身不代表内部阅读权限。 |
| 低 | [中国移动 2024 年可持续发展报告](https://www.chinamobileltd.com/sc/ir/sse_filings/sca250321c.pdf) | 采购准入、供应链治理 | 报告描述往往不是完整流程，不当作具体审批要求的唯一依据。 |

## 可复用的中文数据集

| 来源 | 使用方式 | 限制 |
| --- | --- | --- |
| [CFQA（Gan 等）](https://github.com/ygan/CFQA) | 答案、证据页码和官方公司划分，用于补做真实年报问答 | 原 PDF 按公司和年份到披露渠道获取，缺条款权限和段落级真值。 |
| [FinLongEval](https://github.com/valuesimplex/FinLongEval) | 多种长金融文档的问答候选 | 正式纳入前检查下载路径和具体文件许可；不提供本任务所需的段落权限。 |
| [FinRAGBench-V 中文部分](https://huggingface.co/datasets/zhaosuifeng/FinRAGBench-V/tree/main) | 以后单独测视觉版面和页级引用 | 不把复杂表格/OCR 表现混入本轮权限切块对照。 |
| [FinCorpus-for-RAG](https://github.com/sgyaqing/FinCorpus-for-RAG) | 少量相似中文公告作检索干扰 | 不替代标准答案。整理版本与原文权利需分别核查。 |

只有真实公开资料无法覆盖内部报价、项目周报等场景时，才补少量明确标记的虚构中文材料，与公开文档结果分开统计。公开可读不是再发布许可，新增原件也先记录来源与版本，不默认存入 Git。
