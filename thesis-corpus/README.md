# 中文企业制度研究语料

本目录服务于 KnowFlowAgent 的细粒度访问控制实验，与后端功能解耦。首批入选 8 份由上市公司公开披露的中文制度。文档原件来自巨潮资讯；没有确认原件可以再次公开分发，故公开仓库保存逐份来源和本地获取脚本，不提交 PDF 二进制。下载文件在本目录 `pdf/`，默认被 Git 忽略。

## 获取首批原件

在仓库根目录运行（Windows 也可用 `py -3` 替代 `python`）：

```shell
python thesis-corpus/download_sources.py
```

脚本只使用 Python 3 标准库，从清单中的披露链接获取原版 PDF，打印各文件的 SHA-256 供复现核对。不需要登录。也可直接点击下表手动下载。选题、数据集和补充企业原件见 [备选资料](ALTERNATIVES.md)。

| ID | 企业制度 | 候选取用场景 |
| --- | --- | --- |
| FR-FIN | [福瑞医疗 · 财务管理制度](https://static.cninfo.com.cn/finalpage/2025-08-22/1224534498.PDF) | 费用报销材料、财务审核和采购付款 |
| FR-SEC | [福瑞医疗 · 重大信息内部保密制度](https://static.cninfo.com.cn/finalpage/2025-04-22/1223187279.PDF) | 董事会秘书与业务部门的保密职责 |
| FR-REP | [福瑞医疗 · 重大信息内部报告制度](https://static.cninfo.com.cn/finalpage/2025-12-18/1224884184.PDF) | 报告对象、时限和业务事项 |
| TL-FIN | [太力科技 · 财务管理制度](https://static.cninfo.com.cn/finalpage/2025-10-29/1224754074.PDF) | 差旅审批、报销期限和凭证 |
| TL-AUD | [太力科技 · 内部审计制度](https://static.cninfo.com.cn/finalpage/2025-10-29/1224754068.PDF) | 审计机构职责、审计程序 |
| TL-SEC | [太力科技 · 内幕信息知情人登记管理制度](https://static.cninfo.com.cn/finalpage/2025-10-29/1224754070.PDF) | 知情人登记和信息保密 |
| LZ-CTRL | [立中集团 · 内部控制制度](https://static.cninfo.com.cn/finalpage/2024-08-29/1221024944.PDF) | 第 25 章物资采购，适合作为长文档 |
| DS-FIN | [达实智能 · 财务管理制度](https://static.cninfo.com.cn/finalpage/2025-08-15/1224485633.PDF) | 出差审批及紧急补办 |

## 研究边界

- 这些是真实且已经公开的文档，不含公司在实际知识库中设置的访问控制清单。研究需另建模拟的角色和条款权限，不把公开披露内容描述为企业内部机密。
- 统一保留来源 ID、披露日期、PDF 实际页序、条款号和规范化正文的证据范围。同一证据不使用会随切块方法改变的 chunk ID 作为真值。
- 本目录是选材池，不是已完成的问答集或已冻结的验证/测试集。先检验正文抽取，再以公司为单位划分正式数据，关联制度、历史版本和同事实改写题不跨集合。
