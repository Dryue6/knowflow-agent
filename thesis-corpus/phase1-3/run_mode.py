#!/usr/bin/env python3
"""对同一真实知识库串行回放；完整问答和切块标识只写入私有结果。"""
import argparse
import json
from pathlib import Path
import re
import sys
from time import monotonic

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"phase1-2"))
from sweep import replay

TRACE=re.compile(r"RAG_EVIDENCE kb=(\d+) q=(\w+) path=ASK stage=(\w+) detail=(.*?) items=\[(.*)]")
RANGES=re.compile(r"utf16ChunkRanges=\[([^]]*)]")
KEYS=("Q01","Q03","Q08","Q09","Q11","Q12")


def save(path,value):
    """原子更新，供长跑查询进度，不产生半份私有结果。"""
    tmp=path.with_suffix(".work")
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
    tmp.replace(path)


def read_trace(log,offset,kb,query):
    """按库和 Java 问句哈希提取本次问答阶段，不混用其他会话。"""
    result={}
    key=replay.java_hash(query)
    with log.open("rb") as file:
        file.seek(offset)
        for line in file.read().decode(errors="replace").splitlines():
            m=TRACE.search(line)
            if m and m[1]==str(kb) and m[2]==key:
                items=[e.split(":") for e in m[5].split(", ") if e]
                result[m[3]]={"detail":m[4],"chunks":[r[2] for r in items]}
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--log",type=Path,required=True)
    p.add_argument("--library",type=int,default=1)
    p.add_argument("--cases",nargs="+",default=KEYS)
    p.add_argument("--custom",type=Path,help="补充评测题列表，字段 id 和 q")
    p.add_argument("--replicate-out",type=Path,help="两库逐题依次回放，保持四组相同顺序")
    a=p.parse_args()
    all_runs=json.loads((a.base/"replay-private.json").read_text())
    selected=[(all_runs[a.library-1],a.out,[])]
    if a.replicate_out:
        selected.append((all_runs[1],a.replicate_out,[]))
    client=replay.Client("http://127.0.0.1:8080")
    client.token=client.request("/api/auth/login",json.loads((a.base/"browser-session.json").read_text()))["token"]
    questions=replay.FIXTURE["questions"] if not a.custom else json.loads(a.custom.read_text())
    by_key={q["id"]:q for q in questions}
    for name in a.cases:
        q=by_key[name]
        for run,path,out in selected:
            off=a.log.stat().st_size
            start=monotonic()
            row={"case":name}
            try:
                response=client.request("/api/rag/ask",{"knowledgeBaseId":run["kb"],"question":q["q"]},timeout=195)
                row.update(answer=response["answer"],citation_chunk_ids=[str(x["chunkId"]) for x in (response.get("citations") or [])])
            except (RuntimeError,TimeoutError,OSError) as exc:
                row["error"]=str(exc)
            row["elapsed_ms"]=round((monotonic()-start)*1000)
            row["trace"]=read_trace(a.log,off,run["kb"],q["q"])
            out.append(row)
            save(path,out)
            stage=row["trace"].get("sentence_evidence",{})
            print(run.get("attempt",1),name,"error" in row,"elapsed",row["elapsed_ms"],stage.get("detail","")[-140:],flush=True)
if __name__=="__main__":
    main()
