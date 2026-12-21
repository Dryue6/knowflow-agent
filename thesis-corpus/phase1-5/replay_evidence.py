#!/usr/bin/env python3
"""两库真实 API 串行复跑；先验证范围与引用，再用冻结原文评分。私有正文不发布。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from time import monotonic

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"phase1-3"))
from run_mode import replay, read_trace, save
from evaluate import ANNOTATION, build_refs, normalized

CASES=("Q01","Q03","Q08","Q09","Q11","Q12","P01")


def extract(trace, source, answer, citations):
    """必须由运行轨迹里的区间取回原文，拒绝伪造角色或跨块拼接。"""
    v=trace["server_evidence"]["detail"]
    if not v.startswith("modelCalls=0,items="):
        raise ValueError("本次响应没有走纯原文档")
    spans=[]
    for part in v.split("items=",1)[1].split(";"):
        if not part:
            continue
        index,state,decl=part.split(":",2)
        segments=[]
        for s in decl.split("|"):
            if s:
                cid,lo,hi=s.split(":")
                doc,text=source[cid]
                raw=text.encode("utf-16-le")
                lo,hi=int(lo),int(hi)
                assert 0<=lo<hi<=len(raw)//2
                excerpt=raw[2*lo:2*hi].decode("utf-16-le")
                assert excerpt in answer, "真实正文没有对应选择的原文"
                segments.append({"doc":doc,"chunk":cid,"start":lo,"end":hi,"text":excerpt})
        if (state=="SUPPORTED")!=bool(segments):
            raise ValueError("有证据标记与实际区间不一致")
        spans.append({"index":int(index),"state":state,"spans":segments})
    assert set(citations)=={t["chunk"] for e in spans for t in e["spans"]}
    return spans


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",type=Path,required=True)
    p.add_argument("--pages",type=Path,required=True)
    p.add_argument("--log",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--public",type=Path,required=True)
    p.add_argument("--cases",nargs="+",default=CASES)
    a=p.parse_args()
    runs=json.loads((a.base/"replay-private.json").read_text())
    bylib=[]
    for i,run in enumerate(runs,1):
        raw=json.loads((a.base/f"chunks-{i}-private.json").read_text())
        bylib.append((run,{str(c["id"]):(d,c["content"]) for d,cs in raw.items() for c in cs}))
    refs,_=build_refs(a.pages)
    expected={**ANNOTATION["pilot"],"P01":["S1_LEAD"]}
    questions={q["id"]:q["q"] for q in replay.FIXTURE["questions"]+
        json.loads((HERE.parent/"phase1-4/partial-cases.json").read_text())["cases"]}
    client=replay.Client("http://127.0.0.1:8080")
    client.token=client.request("/api/auth/login",json.loads((a.base/"browser-session.json").read_text()))["token"]
    out,public=[],[]
    for case in a.cases:
        q=questions[case]
        for i,(run,source) in enumerate(bylib,1):
            kb=run["kb"]; offset=a.log.stat().st_size; started=monotonic()
            row={"case":case,"library":i}
            short=dict(row)
            try:
                result=client.request("/api/rag/ask",{"knowledgeBaseId":kb,"question":q},timeout=100)
                trace=read_trace(a.log,offset,kb,q)
                ids=[str(x["chunkId"]) for x in (result.get("citations") or [])]
                spans=extract(trace,source,result["answer"],ids)
                live=[source[cid] for cid in trace["context"]["chunks"]]
                row.update(answer=result["answer"],citation_chunk_ids=ids,trace=trace,parts=spans,
                    input_fingerprint=hashlib.sha256(json.dumps(live,ensure_ascii=False).encode()).hexdigest())
                hits=[f for f in expected[case] if any(span["doc"]==doc and needle in normalized(span["text"])
                      for u in spans for span in u["spans"] for doc,needle in refs[f])]
                short.update(expected=expected[case],located=hits,selected_span_count=sum(len(x["spans"]) for x in spans),
                             part_states=[x["state"] for x in spans],citation_count=len(ids),model_calls=0)
            except (ValueError,KeyError,TimeoutError,RuntimeError,AssertionError,OSError) as exc:
                row["error"]=str(exc)
                short["error_class"]=type(exc).__name__
            short["elapsed_ms"]=round((monotonic()-started)*1000)
            out.append(row); public.append(short)
            save(a.out,out)
            save(a.public,public)
            print(i,case,short.get("located"),short.get("part_states"),short.get("error_class","ok"),flush=True)
if __name__=="__main__":
    main()
