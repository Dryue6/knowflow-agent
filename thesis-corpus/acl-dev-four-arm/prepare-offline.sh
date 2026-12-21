#!/usr/bin/env bash
# 只下载四份开发原件和本地解析／向量依赖，不访问正式测试资料。
set -euo pipefail
root=${1:?传入隔离工作目录}
mkdir -p "$root"/{jars,classes,data,bge}
for artifact in \
  org/apache/pdfbox/pdfbox-app/3.0.3/pdfbox-app-3.0.3 \
  org/projectlombok/lombok/1.18.36/lombok-1.18.36 \
  org/springframework/spring-core/6.1.13/spring-core-6.1.13 \
  org/springframework/spring-context/6.1.13/spring-context-6.1.13 \
  org/springframework/boot/spring-boot/3.3.4/spring-boot-3.3.4 \
  com/baomidou/mybatis-plus-annotation/3.5.7/mybatis-plus-annotation-3.5.7 \
  com/fasterxml/jackson/core/jackson-annotations/2.17.2/jackson-annotations-2.17.2; do
  path="$root/jars/${artifact##*/}.jar"
  [[ -s "$path" ]] || curl -fsSL --retry 2 "https://repo.maven.apache.org/maven2/$artifact.jar" -o "$path"
done
python3 - "$root/data" <<'PY'
"""取旧开发清单，不使用 35 份正式来源 URL。"""
import json
from pathlib import Path
import subprocess,sys
sources=json.loads(Path("thesis-corpus/sources.json").read_text())
wanted={"FR-FIN","FR-SEC","TL-FIN","TL-AUD"}
for item in sources:
    if item["id"] not in wanted: continue
    target=Path(sys.argv[1])/(item["id"]+".pdf")
    if not target.exists():
        subprocess.run(["curl","-fsSL","--retry","2",item["url"],"-o",str(target)],check=True)
PY
base=https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781
[[ -s "$root/bge/tokenizer.json" ]] || curl -fsSL --retry 2 "$base/tokenizer.json" -o "$root/bge/tokenizer.json"
[[ -s "$root/bge/model_quantized.onnx" ]] || curl -fsSL --retry 2 "$base/onnx/model_quantized.onnx" -o "$root/bge/model_quantized.onnx"
python3 -m venv "$root/venv"
"$root/venv/bin/pip" -q install numpy==2.5.5 onnxruntime==1.23.2 tokenizers==0.22.1
bash thesis-corpus/formal30/build-parser.sh "$root"
r=rag-service/src/main/java/com/example/knowledgeagent/rag
"${JAVAC:-javac}" -cp "$root/jars/*:$root/classes" -d "$root/classes" \
  "$r"/{prompt/RagPromptBuilder,vo/RagSearchItemVO,dto/ChatHistoryMessage}.java \
  thesis-corpus/phase2-acl-boundary-pilot/BuildAclPrompt.java
