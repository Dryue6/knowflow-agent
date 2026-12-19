# 隔离云电脑验证配置

这是 CPU 云电脑验证配置，不是项目默认部署，不是论文正式模型配置。原默认向量模型 Qwen3 Embedding 已独立返回过真实 1,024 维向量，但在此环境对长正文按 8 条批处理，接口超过 90 秒后项目回退到确定性向量；这类运行不得计作成功的语义向量基线。

## 验证配置

- 后端 JDK 17、Maven 3.9.11；前端基线 e2c82a5。独立 PostgreSQL 17.12、pgvector 0.8.0、Redis 8；S3 适配实测使用 Garage 1.1.0，不在云上替代验证 MinIO 本体。Java 服务直接启动，Nacos/Sentinel/Seata 关闭，仅在 loopback 用 Spring Cloud 静态服务发现连接网关与五个业务服务。Agent 服务不在本轮验证。
- Embedding：BGE-small-zh-v1.5 的 [固定 ONNX 模型版本](https://huggingface.co/Xenova/bge-small-zh-v1.5/tree/75c43b069aac4d136ba6bc1122f995fedcfd2781)，下载该版本的 `onnx/model_quantized.onnx` 与 `tokenizer.json` 到工作目录，保留文件名。局部窗口最多 510 token，逐窗口用 CLS 归一化向量，文档输入跨窗时取均值并再次归一化。服务输出真实 512 维，项目既有适配补零到 pgvector 1,024 维，两轮统一模型和输入逻辑。不混用默认模型的旧索引。
- Chat：llama.cpp b8189，OpenAI 兼容主回答接口。Qwen2.5 1.5B 能独立生成并调用改写桥，但约 5,694 Token 的第一道真实问答触发 150 秒超时，不计为问答通过。缩小的 CPU 复跑档使用 Qwen2.5 0.5B、温度 0、模型上下文 6,144、最多 96 个生成 token，采用规则快路径（关闭生成式改写）；普通检索命中上限 2，原有邻片补充仍执行。两档均为 chunk 1,800／重叠 300、验证搜索 Top-K 5、规则重排与原有词法门槛不变、文字 PDF 关闭 OCR。改写桥只转换 Ollama 协议，不合成模型响应。
- 模型文件 SHA-256：ONNX `15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc`；tokenizer `48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26`；[Qwen2.5:1.5b](https://ollama.com/library/qwen2.5:1.5b) GGUF 层 `183715c435899236895da3869489cc30ac241476b4971a20285b1a462818a5b4`；[Qwen2.5:0.5b](https://ollama.com/library/qwen2.5:0.5b) GGUF 层 `c5396e06af294bd101b30dce59131a76d2b773e76950acc870eda801d3ab0515`。
- 不使用真实的第三方模型 API Key。OpenAI 兼容客户端需非空配置时，本地无鉴权服务只用环回测试占位值。云环境禁止无验证地把服务监听地址调整成面向外网。

## 重现指引

1. 先启动 PostgreSQL／pgvector、Redis、S3，初始化 SQL 仅运行 00–40（新库）。按项目配置为兼容存储准备桶与隔离凭据。
2. 如需使用此 CPU 配置，安装 `onnxruntime==1.23.2`、`tokenizers==0.22.1`、`numpy==2.5.5`，设置 `PHASE1_BGE_PATH` 指向模型文件目录，运行 `python thesis-corpus/phase1/local_bge_bridge.py`。如本机有官方 Ollama 与足够资源，可走默认模型，切勿把两种配置的评估结果并列成同一次数据。
3. Qwen2.5 GGUF 由 llama-server 在环回 18092 端口提供接口，使用与实际模型相同的别名，例如 `qwen2.5:0.5b`。启动 `python thesis-corpus/phase1/local_rewrite_bridge.py`，改写协议服务运行于环回 18093。Embedding 基地址为 `http://127.0.0.1:18091/v1`；Chat 基地址为 `http://127.0.0.1:18092/v1`；改写基地址为 `http://127.0.0.1:18093`。注意将环境变量 `AI_EMBEDDING_MODEL_NAME` 和 `AI_CHAT_MODEL_NAME`、`RAG_QUERY_REWRITE_MODEL_NAME` 设为当前实际加载模型。
4. Spring Boot 本地配置可使用 `spring.cloud.discovery.client.simple.instances.<服务名>[0].uri` 指向相应环回地址，并让 `RAG_STREAM_BASE_URL` 指向本地 RAG 实例。具体默认端口与可替代的 Compose 运行方式见仓库根 README。
5. 执行本目录验证脚本。发布报告只包括统计与来源位置，不提交完整模型输出、原件或凭据。
