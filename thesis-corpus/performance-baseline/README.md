# 隔离云环境：真实接口性能与离线 RAG 基线

[测量报告](REPORT.md) · [配置](profiles.json) · [真实检索逐请求](search-metrics.json) · [真实网页流式逐请求](browser-metrics.json) · [模型阶段摘要](model-stage-metrics.json) · [离线四组比较与排名证明](offline-rerun-summary.json)

只使用旧开发原件，不涉及正式的 35 份 PDF。脚本仅访问隔离实例，业务写入限于临时测试账号、知识库和聊天会话。不要指向生产或外部模型，不发布临时数据、答案原文或凭据。配置文件分列真实链路和论文离线四组；两条证据链不能互相代替。

## 真实链路复测入口

1. 以 Maven 3.9.11 和 JDK 17 从配置所示提交构建六个微服务（Gateway、Auth、Knowledge、Document、RAG、Chat）。隔离环境若需代理，给 Maven 提供正式代理及系统 CA；不关闭证书校验。启动环回 PostgreSQL 17.12＋pgvector 0.8.0、Redis 8.0.2、S3 兼容 Garage 1.1.0。仅对新库跑 infra/db 的 00 至 40 初始化。S3 region 为 us-east-1。使用静态服务发现，关闭 Nacos 配置／发现、Sentinel 流控集成和 Seata；不构成生产部署测试。
2. [既有云复现档案](../phase1/cloud-profile.md)列出模型固定来源；逐项按配置启动本地 CPU BGE 和 Qwen。BGE 向量服务沿用 phase1/local_bge_bridge.py。ollama_stream_bridge.py 将真实 Qwen SSE 增量转成本地兜底 Ollama 行协议，只在环回，不缓存或合成答案。Qwen 预置预测上限 96、三槽每槽 6144、关闭提示词缓存。原文直出和实验性选段开关都关闭。
3. 暂存原件 FR-FIN、FR-SEC、TL-FIN、TL-AUD 为相应 ID 的 PDF。真实网关启动后，从仓库根调用：

```bash
python3 thesis-corpus/performance-baseline/bench.py --pdf /tmp/kf-pdf --out /tmp/kf-search.json --private-browser /tmp/kf-browser-private.json --search-only
```

4. 固定前端提交见配置。其 npm ci + npm run build 后在同一个隔离网络运行，设置 BACKEND_API_URL=http://127.0.0.1:8080/api，真实模式；通过 loopback-front.cjs 约束监听。安装 Playwright 1.57 和 Chrome Headless Shell 143.0.7499.192。浏览器每次新建标签和聊天会话，只测开始发送至首条可见 SSE 内容、首个 DOM 回答、正常 EOF。同一个隔离账号可复用浏览器 context；单进程 Chrome 下反复关闭 context 再重建会失效。

```bash
python3 thesis-corpus/performance-baseline/browser_perf.py --context /tmp/kf-browser-private.json --questions thesis-corpus/acl-dev-four-arm/questions.json --chrome /path/to/chrome-headless-shell --output /tmp/kf-browser.json --n 12 --concurrency 1,3 --cases C01,C02,M01,M03,N01,N02 --timeout 140
```

5. 发布前核对 BGE 日志的成功响应和应用层原始维数，排除确定性向量降级，不附账号、会话 ID 或完整回答。换机器复测需分列环境，不能复用旧时延。四项计时协议可离线单测：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 thesis-corpus/performance-baseline/test_bench.py
```

## 离线证据归因

在临时工作树应用 offline-rank-trace.patch（仅附加排名诊断，不改变 Top-5 或评分），按[开发四组说明](../acl-dev-four-arm/README.md)复跑。生成模型只在单独的真实问答路径调用。离线记录固定角色、授权分母、原文锚点和输入哈希；输出含候选排名与预算去留。正式实验须固定运行环境并先在同一机器重复基准，以免跨环境排序漂移。
