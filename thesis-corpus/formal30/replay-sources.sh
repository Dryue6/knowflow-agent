#!/usr/bin/env bash
# 在已检出的仓库根目录运行；依赖、公开 PDF 和解析全文只放选定的本地实验目录。
set -euo pipefail
root=${1:?提供绝对工作目录，如 /tmp/kf-corpus-replay}
[[ "$root" == /* ]]
p=thesis-corpus/formal30
mkdir -p "$root"/{jars,classes,work}
for artifact in \
  org/apache/pdfbox/pdfbox-app/3.0.3/pdfbox-app-3.0.3 \
  org/projectlombok/lombok/1.18.36/lombok-1.18.36 \
  org/springframework/spring-core/6.1.13/spring-core-6.1.13 \
  org/springframework/spring-context/6.1.13/spring-context-6.1.13 \
  org/springframework/boot/spring-boot/3.3.4/spring-boot-3.3.4 \
  com/baomidou/mybatis-plus-annotation/3.5.7/mybatis-plus-annotation-3.5.7 \
  com/fasterxml/jackson/core/jackson-annotations/2.17.2/jackson-annotations-2.17.2; do
   jar="$root/jars/${artifact##*/}.jar"
   [[ -s "$jar" ]] || curl -fsSL --retry 2 "https://repo.maven.apache.org/maven2/$artifact.jar" -o "$jar"
done
bash "$p/build-parser.sh" "$root"
export PARSER_CP="$root/jars/*:$root/classes"
export PYTHONDONTWRITEBYTECODE=1
python3 "$p/screen.py" "$root/work"
python3 "$p/lock_sources.py" "$root/work" "$root/sources-lock.json"
cmp "$p/sources-lock.v1.json" "$root/sources-lock.json"
