# 四组开发干跑

此目录只使用已经用于开发的四份公开企业制度（福瑞医疗财务／保密、太力科技财务／审计）。使用仓库自己的 PDFBox 解析器、结构切块器、BGE 512 维 CPU 向量、同一 Top-5 与固定提示词正文预算，输出真实 Java 提示词模板的内容供离线核对。**不启动问答 API，不调用生成模型，不接触锁定的 35 份正式 PDF。**

## 文件

- [报告](REPORT.md)、[逐角色结果](paired-cases.json)：四组和三个阶段的检查，不能当作正式论文效果。
- [标注字段模板](annotation-template.json)、[开发题](questions.json)：仅普通业务问法及其模拟角色状态。
- [开发权限与证据范围](design.json)：对象从 PDFBox 保护的全文区间审计。新证据锚点保存物理页内 UTF-16 半开区间与对应文字哈希。旧证据继承上一轮已核对出处。一份证据允许有一个或多个充分的替代出处，不能跨出处混拼。
- B 组的公司文件角色授权写死在设计文件，由文档粒度公开范围决定，不随题目、分数或排序改变。C/D 对同一来源字符使用同样的权限规则，D 按连续同权限区间切块、重叠不跨边界。
- [连续实验日志](../../docs/rag-evidence-quality-log.md) 从 T66 记录配置、失败及结论。

## 云端复跑

从仓库根运行，准备 JDK 17、Python 3.12、curl。可将 `JAVA`、`JAVAC` 指向已安装的版本。

```bash
bash thesis-corpus/acl-dev-four-arm/prepare-offline.sh /tmp/kf-acl-dry
PATH="/tmp/kf-acl-dry/venv/bin:$PATH" bash thesis-corpus/acl-dev-four-arm/run-offline.sh /tmp/kf-acl-dry /tmp/kf-acl-dry/result.json
PYTHONDONTWRITEBYTECODE=1 python thesis-corpus/acl-dev-four-arm/test_dryrun.py
```

只在本机读写 PDF、全文及完整提示词。运行器核对 BGE 文件、新旧证据、源文档哈希、范围与正文一致性，结束关闭环回向量进程。无需运行任何线上 ACL 路由。
