# Phase 2 权限边界离线试点

[结果与限制](results.md) · [逐题配对数据](paired-results.json) · [连续尝试记录](../../docs/rag-evidence-quality-log.md)

这是毕设开发试点，不是生产 ACL 实现。工作分支基于 Phase 1.4 的 `d43a249`，不继承 Phase 1.5 后端原文直出代码。既有 T51–T56 与页内定位只作为研究记录保留。这里不修改任何 Java 服务源文件、数据库、身份提供方或部署默认值。

## 复跑

需要 JDK 17、Python 3.12（版本实测）、curl、可用的本机 18091 端口及可下载的公开依赖。仓库根目录执行：

```bash
bash thesis-corpus/phase2-acl-boundary-pilot/replay.sh /tmp/knowflow-acl-result.json
diff -u thesis-corpus/phase2-acl-boundary-pilot/paired-results.json /tmp/knowflow-acl-result.json
python3 thesis-corpus/phase2-acl-boundary-pilot/test_pilot.py
```

脚本固定 PDFBox 3.0.3、BGE ONNX 模型修订版与文件哈希、NumPy 2.5.5、ONNX Runtime 1.23.2 和 Tokenizers 0.22.1。原件与旧金标页哈希变化即停止。默认仅调用环回的 BGE 向量适配器；验收不调用生成模型。运行结束会清理临时原件、模型、全文与提示词，并停止向量进程。

## 文件分工

- `design.json`：四个模拟角色、全文区间、12 个开发案例；角色不是企业真实权限。费用资料的另一个充分出处按同一材料事实计，不因换页重复计分。
- `prior-anchors.json`：从历史试验保留的开发标注，包括原件及页哈希、页内 UTF-16 半开区间。它不是权限配置，也不是正式测试答案。
- `ExportAclPilot.java`：复用原 PDF 解析与结构切块器，传递源坐标。D 在权限连续区域内分段调用切块器，重叠不能跨区域。
- `pilot.py`：核验坐标，按授权范围做离线索引、BGE Top-5 和上下文对照，固定单题授权证据分母。
- `BuildAclPrompt.java`：复用仓库的实际 `RagPromptBuilder`；不发送生成请求。
- `paired-results.json`：逐题角色、授权事实、三层证据、命中的替代出处、当轮块 ID、提示词哈希与无权限原文计数。每组块 ID 独立，不能直接跨组比数字。原文和完整提示词不入库。
