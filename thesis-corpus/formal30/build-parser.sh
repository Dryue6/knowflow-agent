#!/usr/bin/env bash
# 只编译原始项目的 PDF 解析依赖和离线验收入口。
set -euo pipefail
root=${1:?请输入含 jars/ 和 classes/ 的依赖工作目录}
d=document-service/src/main/java/com/example/knowledgeagent
c=knowflow-common/src/main/java/com/example/knowledgeagent/common
"${JAVAC:-javac}" -cp "$root/jars/*" -processorpath "$root/jars/lombok-1.18.36.jar" -d "$root/classes" \
    "$c"/{api/ErrorCode,exception/BusinessException,util/TextSanitizer}.java \
    "$d"/{config/OcrProperties,document/enums/FileType,document/ocr/OcrService,document/ocr/OcrItem,document/ocr/OcrResult,document/parser/DocumentParser,document/parser/ParsedDocument,document/parser/impl/PdfDocumentParser,document/splitter/DocumentSplitterService,document/splitter/SimpleDocumentSplitterService,document/splitter/TextChunk}.java \
    thesis-corpus/phase2-acl-boundary-pilot/ExportAclPilot.java \
    thesis-corpus/formal30/ParseCorpusBatch.java
