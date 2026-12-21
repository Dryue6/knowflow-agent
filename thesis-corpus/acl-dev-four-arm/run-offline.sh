#!/usr/bin/env bash
# 复跑离线开发试点。已按 README 准备依赖、PDF、JDK 和模型；目录内只保留本地原件。
set -euo pipefail
root=${1:?提供依赖与 data/ 的工作目录}
result=${2:?提供结果 JSON 的输出路径}
p=thesis-corpus/acl-dev-four-arm
export JAVA=${JAVA:-java} PYTHONDONTWRITEBYTECODE=1 PILOT_CLASSPATH="$root/jars/*:$root/classes"
export PHASE1_BGE_PATH="$root/bge"
(cd "$root/bge"; sha256sum -c <<'SHA'
15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc  model_quantized.onnx
48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26  tokenizer.json
SHA
)
"$JAVA" -cp "$PILOT_CLASSPATH" ExportAclPilot parse "$root/data" \
  FR-FIN "$root/data/FR-FIN.pdf" FR-SEC "$root/data/FR-SEC.pdf" \
  TL-FIN "$root/data/TL-FIN.pdf" TL-AUD "$root/data/TL-AUD.pdf"
python3 "$p/bind_design.py" "$root/data" "$root/rebound-design.json"
cmp "$p/design.json" "$root/rebound-design.json"
# 固定使用本轮自己的 BGE 向量服务，不能复用另一试验端口。
if curl -fsS --max-time 2 http://127.0.0.1:18091/ >/dev/null 2>&1; then
  echo 'BGE 端口已被占用' >&2; exit 1
fi
python3 thesis-corpus/phase1/local_bge_bridge.py >"$root/bge.log" 2>&1 &
pid=$!
cleanup() { kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; }
trap cleanup EXIT
for _ in $(seq 1 60); do
    kill -0 "$pid"
    if curl -fsS http://127.0.0.1:18091/ >/dev/null 2>&1; then break; fi
    sleep 1
done
python3 "$p/dryrun.py" "$root/data" "$result"
