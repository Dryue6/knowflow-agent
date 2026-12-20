#!/usr/bin/env python3
"""仅离线诊断：用冻结原文和原项目构造器送同一模型，不计入产品得分。"""
import argparse
import json
from pathlib import Path
import subprocess
import urllib.request

from evaluate import ANNOTATION, build_refs
from run_mode import replay, save


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case",choices=("Q01","Q03","Q08","Q09"),required=True)
    p.add_argument("--pages",type=Path,required=True)
    p.add_argument("--java",default="java")
    p.add_argument("--classpath",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    _,spans=build_refs(a.pages)
    unique={}
    for f in ANNOTATION["pilot"][a.case]:
        ref=spans[f][0]
        unique[(ref["doc"],ref["page"],ref["start_utf16"],ref["end_utf16"])]=ref
    assert len({d for d,_,_,_ in unique})==1
    excerpts=[]
    for doc,page,lo,hi in sorted(unique):
        txt=(a.pages/f"{doc}-{page}.txt").read_bytes().decode()
        excerpts.append(txt.encode("utf-16-le")[2*lo:2*hi].decode("utf-16-le"))
    question=next(q["q"] for q in replay.FIXTURE["questions"] if q["id"]==a.case)
    names={"FR-FIN":"福瑞医疗财务管理制度","FR-SEC":"福瑞医疗重大信息内部保密制度"}
    prompt=subprocess.run([a.java,"-cp",a.classpath,"BuildGoldPrompt",question,names[doc]],
                           input="\n\n".join(excerpts),encoding="utf-8",capture_output=True,check=True).stdout
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    query=urllib.request.Request("http://127.0.0.1:18092/v1/chat/completions",
          data=json.dumps({"model":"qwen2.5:0.5b","temperature":0,"max_tokens":96,
                           "messages":[{"role":"user","content":prompt}]}).encode(),headers={"Content-Type":"application/json"})
    with client.open(query,timeout=155) as result:
        response=json.load(result)
    choice=response["choices"][0]
    save(a.out,{"case":a.case,"logical_evidence_ranges":list(unique.values()),
          "finish_reason":choice.get("finish_reason"),"usage":response.get("usage"),"answer":choice["message"]["content"]})
if __name__=="__main__":
    main()
