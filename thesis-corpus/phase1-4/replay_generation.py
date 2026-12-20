#!/usr/bin/env python3
"""串行回放真实 API，用一次生成同时记录 G1/G2；私有文件不得提交。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import monotonic

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"phase1-3"))
from run_mode import replay, read_trace, save

CASES=("Q01","Q03","Q08","Q09","Q11","Q12","P01")


def audit_case(before,audit,kb,q):
    """按本次串行请求的库和问题指纹选择隔离记录；拒绝重复或混入 SSE。"""
    rows=[]
    for p in sorted(set(audit.glob("*.json"))-before):
        obj=json.loads(p.read_text())
        if obj["entry"]=="ASK" and str(obj["knowledgeBaseId"])==str(kb) and obj["questionHash"]==replay.java_hash(q):
            rows.append(obj)
    if len(rows)!=1:
        raise ValueError(f"期望一个私有审计对象，实际 {len(rows)}")
    return rows[0]


def sum_known(rows,key):
    return sum(r[key] for r in rows) if all(r[key] is not None for r in rows) else None


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",type=Path,required=True)
    p.add_argument("--log",type=Path,required=True)
    p.add_argument("--audit",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--mode",choices=("G0","G2"),required=True)
    p.add_argument("--cases",nargs="+",default=CASES)
    p.add_argument("--custom",type=Path,help="额外题 JSON 数组，id 与 q")
    p.add_argument("--only-library",type=int,help="单库诊断用，正常实验不要传")
    a=p.parse_args()
    a.out.mkdir(mode=0o700,parents=True,exist_ok=True)
    runs=json.loads((a.base/"replay-private.json").read_text())
    bylib=[]
    for i,run in enumerate(runs,1):
        raw=json.loads((a.base/f"chunks-{i}-private.json").read_text())
        bylib.append((run,{str(c["id"]):(d,c["content"]) for d,cs in raw.items() for c in cs}))
    client=replay.Client("http://127.0.0.1:8080")
    client.token=client.request("/api/auth/login",json.loads((a.base/"browser-session.json").read_text()))["token"]
    extra=json.loads((HERE/"partial-cases.json").read_text())["cases"]
    questions={q["id"]:q["q"] for q in replay.FIXTURE["questions"]+extra}
    if a.custom:
        questions.update({q["id"]:q["q"] for q in json.loads(a.custom.read_text())})
    outputs={m:[] for m in (("G0",) if a.mode=="G0" else ("G1","G2"))}
    for case in a.cases:
        q=questions[case]
        for i,(run,source) in enumerate(bylib,1):
            if a.only_library and i!=a.only_library:
                continue
            kb=run["kb"]
            before=set(a.audit.glob("*.json"))
            offset=a.log.stat().st_size
            started=monotonic()
            common={"case":case,"library":i}
            try:
                response=client.request("/api/rag/ask",{"knowledgeBaseId":kb,"question":q},timeout=430)
                result=audit_case(before,a.audit,kb,q)
                usage=result["usage"]
                trace=read_trace(a.log,offset,kb,q)
                actual_chunks=trace["context"]["chunks"]
                raw=[source[c] for c in actual_chunks]
                common.update(trace=trace,input_fingerprint=hashlib.sha256(json.dumps(raw,ensure_ascii=False).encode()).hexdigest(),
                              generation_id=result["generationId"],model_call_count=len(usage),
                              input_tokens=sum_known(usage,"inputTokens"),generated_tokens=sum_known(usage,"outputTokens"),
                              output_budget=sum(u["budget"] for u in usage),finish_reasons=[u["finishReason"] for u in usage])
                ids=[str(x["chunkId"]) for x in response.get("citations",[])]
                if a.mode=="G0":
                    outputs["G0"].append(dict(common,answer=response["answer"],citation_chunk_ids=ids))
                else:
                    g=result["result"]
                    assert response["answer"]==g["checkedAnswer"], "真实返回必须等于同次 G2 核对结果"
                    assert set(ids)=={str(v) for v in g["checkedCitationIds"]}, "返回引用不等于核对结果"
                    common.update(subanswers=g["subanswers"],split_decision=g["splitDecision"])
                    for m,fn,ci in (("G1","uncheckedAnswer","uncheckedCitationIds"),("G2","checkedAnswer","checkedCitationIds")):
                        outputs[m].append(dict(common,answer=g[fn],citation_chunk_ids=[str(x) for x in g[ci]]))
            except (OSError,RuntimeError,TimeoutError,ValueError,AssertionError,KeyError) as exc:
                for m,rows in outputs.items():
                    rows.append(dict(common,error=type(exc).__name__+":"+str(exc)))
            elapsed=round((monotonic()-started)*1000)
            for m,rows in outputs.items():
                rows[-1]["elapsed_ms"]=elapsed
                save(a.out/(m.lower()+".json"),rows)
            print(a.mode,i,case,elapsed,outputs[a.mode][-1].get("error","ok"),
                  [x.get("status") for x in outputs[a.mode][-1].get("subanswers",[])],flush=True)
if __name__=="__main__":
    main()
