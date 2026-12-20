#!/usr/bin/env python3
"""在同一真实索引上保留问答、来源或超时供人工验收；结果文件仅供隔离环境查看。"""
import argparse
import json
from pathlib import Path
import re
from time import monotonic
from sweep import replay, normalized


def extract_ask_trace(log, offset):
    """核对入模块与 UTF-16 句段，不能仅凭引用 chunkId 推断原文入模。"""
    with log.open("rb") as fh:
        fh.seek(offset)
        lines = fh.read().decode("utf-8",errors="replace").splitlines()
    output = {}
    for line in lines:
        if m := re.search(r"RAG_EVIDENCE .* path=ASK stage=(\w+) detail=(.*?) items=\[(.*)]",line):
            output[m[1]] = (m[2], [r.split(":")[2] for r in m[3].split(", ") if r])
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",type=Path,required=True)
    p.add_argument("--pages",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--log",type=Path,required=True)
    p.add_argument("--cases",nargs="+",default=("Q01","Q03","Q08","Q09","Q11","Q12"))
    a = p.parse_args()
    refs = replay.evidence(a.pages)
    run = json.loads((a.base / "replay-private.json").read_text())[0]
    creds = json.loads((a.base / "browser-session.json").read_text())
    rows = json.loads((a.base / "chunks-1-private.json").read_text())
    sources = {str(c["id"]):(d,c["content"]) for d,chunks in rows.items() for c in chunks}
    c = replay.Client("http://127.0.0.1:8080")
    c.token=c.request("/api/auth/login",creds)["token"]
    out=[]
    for q in (q for q in replay.FIXTURE["questions"] if q["id"] in a.cases):
        row={"case":q["id"]}
        off=a.log.stat().st_size
        start=monotonic()
        try:
            r=c.request("/api/rag/ask",{"knowledgeBaseId":run["kb"],"question":q["q"]})
            row.update(answer=r["answer"],citation_chunk_ids=[str(x["chunkId"]) for x in r.get("citations",[])])
        except (RuntimeError, TimeoutError, OSError) as exc:
            row["error"]=str(exc)
        row["elapsed_ms"]=round((monotonic()-start)*1000)
        stage=extract_ask_trace(a.log,off)
        row["trace"]=stage
        # 选段版有精确块内区间；整块版只在日志列出的普通证据范围内验证。
        final=stage.get("context",("",[]))[1]
        evidence_segments=[]
        if "sentence_evidence" in stage and (m:=re.search(r"utf16ChunkRanges=\[([^]]*)\]",stage["sentence_evidence"][0])):
            for entry in m[1].split(", "):
                if entry:
                    cid,lo,hi=entry.split(":")
                    doc,text=sources[cid]
                    txt=text.encode("utf-16-le")[2*int(lo):2*int(hi)].decode("utf-16-le")
                    evidence_segments.append((doc,txt))
        if not evidence_segments:
            evidence_segments=[sources[cid] for cid in final]
        row["source_chars"]=sum(len(t) for _,t in evidence_segments)
        row["input_evidence"]=[fact for fact in q["expected"] if any(
            alt["doc"]==doc and normalized(alt["text"]) in normalized(txt)
            for alt in refs.get("S1_FULL" if q["id"]=="Q09" and fact=="S1" else fact,[]) for doc,txt in evidence_segments)]
        out.append(row)
        a.out.write_text(json.dumps(out,indent=2,ensure_ascii=False)+"\n")
        print(q["id"],"facts",row["input_evidence"],"chars",row["source_chars"],"citations",len(row.get("citation_chunk_ids",[])),row.get("error",""),flush=True)
if __name__ == "__main__":
    main()
