# 35 份正式中文语料：来源验收报告

**目标达到：从 62 份候选中锁定 35 份（35 家公司、6 类制度、399 个物理 PDF 页）。** 入围文件均来自公司官网或公司在交易所／巨潮资讯公开披露的制度原件。原先 8 份开发 PDF 不计入，新选文件没有用于调参或试跑问答。

| 主题 | 入围 | 公司与公开制度原件 |
| --- | ---: | --- |
| 差旅与费用报销 | 6 | [大庆华科](https://static.cninfo.com.cn/finalpage/2025-09-10/1224648077.PDF#page=3)、[天津中绿电](https://static.cninfo.com.cn/finalpage/2024-04-30/1219916518.PDF#page=1)、[德尔未来](https://static.cninfo.com.cn/finalpage/2025-08-30/1224620716.PDF#page=6)、[巨轮智能](https://disc.static.szse.cn/disc/disk03/finalpage/2024-08-23/c929421e-b3b6-4dff-b718-569267b13329.PDF#page=49)、[真视通](https://static.cninfo.com.cn/finalpage/2025-06-27/1223998925.PDF#page=6)、[昊志机电](https://static.cninfo.com.cn/finalpage/2025-10-30/1224758891.PDF#page=25) |
| 采购与付款 | 5 | [日科化学](https://static.cninfo.com.cn/finalpage/2025-10-23/1224725830.PDF#page=14)、[公元股份](https://static.cninfo.com.cn/finalpage/2025-07-29/1224317254.PDF#page=2)、[易联众](https://static.cninfo.com.cn/finalpage/2024-12-07/1221957044.PDF#page=3)、[中南传媒](https://static.cninfo.com.cn/finalpage/2025-04-26/1223317783.PDF#page=2)、[北大荒农业](https://static.cninfo.com.cn/finalpage/2023-08-29/1217678193.PDF#page=2) |
| 内部审计 | 6 | [华联控股](https://static.cninfo.com.cn/finalpage/2025-10-31/1224769001.PDF#page=13)、[苏泊尔](https://static.cninfo.com.cn/finalpage/2025-12-13/1224874577.PDF#page=7)、[祥源新材](https://static.cninfo.com.cn/finalpage/2025-12-22/1224892449.PDF#page=7)、[哈尔斯](https://static.cninfo.com.cn/finalpage/2026-08-18/1225478958.PDF#page=6)、[南华仪器](https://static.cninfo.com.cn/finalpage/2026-08-29/1225525606.PDF#page=6)、[路通视信](https://disc.static.szse.cn/download/disc/disk03/finalpage/2026-02-06/e8d7082b-738a-4989-bd9f-7dc9b5315466.PDF#page=4) |
| 信息报送与保密 | 6 | [福蓉科技](https://static.cninfo.com.cn/finalpage/2025-08-27/1224575429.PDF#page=2)、[分众传媒](https://static.cninfo.com.cn/finalpage/2026-04-29/1225251528.PDF#page=6)、[顺网科技](https://disc.static.szse.cn/disc/disk03/finalpage/2025-08-22/cb03f496-dc94-446e-95bb-ecc498cf002a.PDF#page=5)、[浙江震元](https://disc.static.szse.cn/disc/disk03/finalpage/2025-11-29/0895e57c-66bf-4bfb-a921-7d74d416a2d7.PDF#page=2)、[红旗连锁](https://disc.static.szse.cn/disc/disk03/finalpage/2025-12-15/cb5defe5-56e3-4dfd-a8b3-2e93a5887d06.PDF#page=2)、[中海油田服务](https://static.cninfo.com.cn/finalpage/2025-12-20/1224888386.PDF#page=4) |
| 资金与担保 | 6 | [博瑞传播](https://static.cninfo.com.cn/finalpage/2025-10-17/1224716364.PDF#page=4)、[华大九天](https://static.cninfo.com.cn/finalpage/2025-12-09/1224863628.PDF#page=6)、[长青科技](https://static.cninfo.com.cn/finalpage/2025-10-31/1224776117.PDF#page=1)、[兆日科技](https://static.cninfo.com.cn/finalpage/2025-09-09/1224645389.PDF#page=4)、[天玑科技](https://static.cninfo.com.cn/finalpage/2025-08-28/1224594378.PDF#page=4)、[快意电梯](https://static.cninfo.com.cn/finalpage/2026-04-22/1225140567.PDF#page=2) |
| 档案与印章 | 6 | [日上集团](https://static.cninfo.com.cn/finalpage/2025-10-28/1224742868.PDF#page=5)、[恒铭达](https://static.cninfo.com.cn/finalpage/2026-08-24/1225490061.PDF#page=2)、[德恩精工](https://static.cninfo.com.cn/finalpage/2025-04-22/1223192322.PDF#page=4)、[荣盛石化](https://static.cninfo.com.cn/finalpage/2025-10-30/1224767808.PDF#page=4)、[天津膜天膜科技集团](https://static.cninfo.com.cn/finalpage/2026-08-26/1225505350.PDF#page=5)、[广东宝丽华新能源](https://static.cninfo.com.cn/finalpage/2025-10-29/1224756647.PDF#page=13) |

## 怎么验收

1. **查来源与公司。** 检查公开 PDF 内容和目标制度，再用项目原解析器编译并抽取。旧开发文件和同一原件不重复计量。入围 35 份均在前三页确认公司标识，在目标条款可核对；年份不同不意味着是不同制度版本。巨轮智能从原件标题定名《财务管理制度》，只计一个文件。
2. **查是否能重定位。** 实际用 KnowFlowAgent 的 PDF 解析器、PDFBox 3.0.3，禁用 OCR 和模型；35 份均无低于 15 个汉字的稀疏页。每份复核两个有业务含义的条款，70 个位置全部从全文 UTF-16 坐标回读、首尾页范围验证并核验哈希。抽样的跨页和层级条件按原文核对；未把扫描件或图表里的费率当已验证证据。每份主样本的政策含义见来源锁中的复核说明。
3. **查模板重合。** 整份文件同时检查原件 SHA-256 和归一化文字 5 字片段相似度，预警线为 Jaccard 0.40；入围候选条款与旧开发以及其他入围条款用 0.58，且参与的片段集合均不少于 50、长度比例不超过 1.5。结合人工看其实质差异；例如荣盛石化、天元宠物和新锦动力的部分档案流程表述相近，本批只选荣盛石化。自动未触发阈值不证明不存在语义重合，正式标注仍要按同一事实去重。
4. **保持隔离。** 模拟权限尚未标注，不将实际审批职责等同于知识库阅读权。已选公司在正式跑分前不再用于调参；干跑用旧开发集。没有调用大模型，没有运行论文四组实验。

## 未入围

- 2 份仅取得公司原件镜像，保留替补，不计入（陕西兴化化学、国光股份）。
- 2 份档案模板相似，保留替补，不计入（天元宠物、新锦动力）。
- 1 份原件尝试下载未成功，暂不入围（中国建材集团）。
- 22 份已解析，但未完成入围所需的双条款复核或因主题配额留为储备。宁波中车差旅在重试后可读，仍只作储备。待审的储备不宣传为正式语料。

**下一阶段：** 先用旧开发文档跑通模拟权限区间和标注表，再为 35 份正式语料标注问题、角色与证据，安排独立复核。只有题集和运行参数都冻结后才跑四组。本报告的 399 页是文件物理页数，不是独立实验样本或题数。
