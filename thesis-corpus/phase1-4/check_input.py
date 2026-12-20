#!/usr/bin/env python3
"""对固定整块候选做事实存在性对照；只输出原子事实 ID，不输出正文。"""
import argparse
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"phase1-3"))
from evaluate import ANNOTATION, build_refs, normalized


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",type=Path,required=True)
    p.add_argument("--pages",type=Path,required=True)
    p.add_argument("--run",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    refs,_=build_refs(a.pages)
    needed={**ANNOTATION["pilot"],"P01":["S1_LEAD"]}
    runs=json.loads((a.base/"replay-private.json").read_text())
    libraries={}
    for i in range(1,len(runs)+1):
        raw=json.loads((a.base/f"chunks-{i}-private.json").read_text())
        libraries[i]={str(c["id"]):(doc,normalized(c["content"])) for doc,ch in raw.items() for c in ch}
    available=json.loads(a.run.read_text())
    out=[]
    for row in available:
        if "error" in row:
            continue
        i,case=row["library"],row["case"]
        ids=row["trace"]["context"]["chunks"]
        by_cid=libraries[i]
        def fact_in(f, set_ids):
            return any(d==by_cid[cid][0] and text in by_cid[cid][1] for d,text in refs[f] for cid in set_ids)
        cited=set(row.get("citation_chunk_ids",[]))
        out.append({"library":i,"case":case,"expected":needed[case],
                    "in_whole_input":[f for f in needed[case] if fact_in(f,ids)],
                    "in_cited_parent":[f for f in needed[case] if fact_in(f,cited)]})
    a.out.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
if __name__=="__main__":
    main()
