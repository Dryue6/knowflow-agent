#!/usr/bin/env bash
# 使用固定原件、真实 Java 组件与 BGE，执行离线评分；原文/完整提示词随临时目录清理。
set -euo pipefail
p=thesis-corpus/phase2-acl-boundary-pilot
cd "$(git rev-parse --show-toplevel)"
out=${1:?请从仓库内调用并传入输出 JSON 的绝对路径}
[[ "$out" == /* ]]
tmp=$(mktemp -d)
pid=
cleanup() {
  if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; fi
  rm -rf -- "$tmp"
}
trap cleanup EXIT
mkdir -p "$tmp"/{jars,classes,bge,data}
# 依赖下载只用于本地编译，未启动项目 API、数据库或生成模型。
for artifact in \
  org/apache/pdfbox/pdfbox-app/3.0.3/pdfbox-app-3.0.3 \
  org/projectlombok/lombok/1.18.36/lombok-1.18.36 \
  org/springframework/spring-core/6.1.13/spring-core-6.1.13 \
  org/springframework/spring-context/6.1.13/spring-context-6.1.13 \
  org/springframework/boot/spring-boot/3.3.4/spring-boot-3.3.4 \
  com/baomidou/mybatis-plus-annotation/3.5.7/mybatis-plus-annotation-3.5.7 \
  com/fasterxml/jackson/core/jackson-annotations/2.17.2/jackson-annotations-2.17.2; do
  curl -fsSL --retry 2 "https://repo.maven.apache.org/maven2/$artifact.jar" -o "$tmp/jars/${artifact##*/}.jar"
done
curl -fsSL --retry 2 https://static.cninfo.com.cn/finalpage/2025-08-22/1224534498.PDF -o "$tmp/data/FR-FIN.pdf"
curl -fsSL --retry 2 https://static.cninfo.com.cn/finalpage/2025-04-22/1223187279.PDF -o "$tmp/data/FR-SEC.pdf"
repo=https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781
curl -fsSL --retry 2 "$repo/tokenizer.json" -o "$tmp/bge/tokenizer.json"
curl -fsSL --retry 2 "$repo/onnx/model_quantized.onnx" -o "$tmp/bge/model_quantized.onnx"
(cd "$tmp/bge"; sha256sum -c <<'SUM'
15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc  model_quantized.onnx
48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26  tokenizer.json
SUM
)
python3 -m venv "$tmp/venv"
"$tmp/venv/bin/pip" -q install numpy==2.5.5 onnxruntime==1.23.2 tokenizers==0.22.1
d=document-service/src/main/java/com/example/knowledgeagent
c=knowflow-common/src/main/java/com/example/knowledgeagent/common
r=rag-service/src/main/java/com/example/knowledgeagent/rag
export JAVA=${JAVA:-java} PILOT_CLASSPATH="$tmp/jars/*:$tmp/classes"
"${JAVAC:-javac}" -cp "$PILOT_CLASSPATH" -processorpath "$tmp/jars/lombok-1.18.36.jar" -d "$tmp/classes" \
  "$c"/{api/ErrorCode,exception/BusinessException,util/TextSanitizer}.java \
  "$d"/{config/OcrProperties,document/enums/FileType,document/ocr/OcrService,document/ocr/OcrItem,document/ocr/OcrResult,document/parser/DocumentParser,document/parser/ParsedDocument,document/parser/impl/PdfDocumentParser,document/splitter/DocumentSplitterService,document/splitter/SimpleDocumentSplitterService,document/splitter/TextChunk}.java \
  "$r"/{prompt/RagPromptBuilder,vo/RagSearchItemVO,dto/ChatHistoryMessage}.java \
  "$p"/{ExportAclPilot,BuildAclPrompt}.java
"$JAVA" -cp "$PILOT_CLASSPATH" ExportAclPilot parse "$tmp/data" FR-FIN "$tmp/data/FR-FIN.pdf" FR-SEC "$tmp/data/FR-SEC.pdf"
# 端口必须是本轮自己的向量进程，避免复用手工启动的其他模型。
if curl -fsS --max-time 2 http://127.0.0.1:18091/ >/dev/null 2>&1; then
  echo 'BGE 试验端口已占用' >&2; exit 1
fi
PHASE1_BGE_PATH="$tmp/bge" "$tmp/venv/bin/python" thesis-corpus/phase1/local_bge_bridge.py >"$tmp/bge.log" 2>&1 &
pid=$!
for _ in $(seq 1 40); do
  kill -0 "$pid"
  if curl -fsS http://127.0.0.1:18091/ >/dev/null 2>&1; then break; fi
  sleep 1
done
kill -0 "$pid"
"$tmp/venv/bin/python" "$p/pilot.py" "$tmp/data" "$out"
