#!/usr/bin/env python3
"""通过 PDFBox 页内锚点和实际 Prompt 原文范围验证证据；不输出模型原文或真实 ID。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from run_mode import HERE, RANGES, replay, save
from verify_baseline import normalized, utf16_len

ANNOTATION=json.loads((HERE/"annotation.json").read_text())


def build_refs(pages):
    """从冻结锚点重定位原文，包括终点，保存页序和 UTF-16 半开范围。"""
    refs={}
    public={}
    for key,fact in ANNOTATION["facts"].items():
        refs[key]=[]
        public[key]=[]
        for src in fact["refs"]:
            page=(pages/f"{src['doc']}-{src['page']}.txt").read_bytes().decode()
            retained=[(i,normalized(c)) for i,c in enumerate(page) if normalized(c)]
            compact="".join(x[1] for x in retained)
            start,end=map(normalized,(src["start"],src["end"]))
            matches=list(re.finditer(re.escape(start),compact))
            if len(matches)!=1:
                raise ValueError(f"{key}: ambiguous start at {src['doc']} p{src['page']}: {len(matches)}")
            i=matches[0].start()
            j=compact.find(end,i+len(start))
            if j<0 or j-i>1200:
                raise ValueError(f"{key}: end not found in expected range")
            lo,hi=retained[i][0],retained[j+len(end)-1][0]+1
            refs[key].append((src["doc"],normalized(page[lo:hi])))
            public[key].append({"doc":src["doc"],"page":src["page"],"section":src["section"],
                "start_utf16":utf16_len(page[:lo]),"end_utf16":utf16_len(page[:hi]),
                "page_sha256":sha256(page.encode()).hexdigest()})
    return refs,public


def lossless_merge(ranges,raw):
    """仅拼接无正文缺口的同块范围，避免两个不相邻半句凑成假金标。"""
    merged=[]
    text=raw.encode("utf-16-le")
    for lo,hi in sorted(ranges):
        assert 0<=lo<hi<=len(text)//2
        if merged and (lo<=merged[-1][1] or text[2*merged[-1][1]:2*lo].decode("utf-16-le").isspace()):
            merged[-1]=(merged[-1][0],max(merged[-1][1],hi))
        else:
            merged.append((lo,hi))
    return [text[2*l:2*h].decode("utf-16-le") for l,h in merged]


def measure(row, sources, key, refs):
    """以来源文档和连续原文匹配事实；入模、引用和回答正确性单独报告。"""
    trace=row["trace"]
    final=trace.get("context",{}).get("chunks",[])
    chosen=trace.get("sentence_evidence",{})
    ranges=RANGES.search(chosen.get("detail",""))
    grouped={}
    if ranges and ranges[1]:
        for e in ranges[1].split(", "):
            cid,lo,hi=e.split(":")
            grouped.setdefault(cid,[]).append((int(lo),int(hi)))
    else:
        for cid in final:
            grouped[cid]=[(0,utf16_len(sources[cid][2]))]
    texts=[(cid,sources[cid][0],t) for cid,rng in grouped.items()
           for t in lossless_merge(rng,sources[cid][2])]
    cited=set(row.get("citation_chunk_ids",[]))
    def fact_in(f, cid_filter):
        return any((cid_filter is None or cid in cid_filter) and doc==expected_doc and text in normalized(value)
                   for expected_doc,text in refs[f] for cid,doc,value in texts)
    metadata={}
    for name,value in re.findall(r"(mode|targets|covered|fallback)=([a-z0-9_]+)",chosen.get("detail","")):
        metadata[name]=int(value) if value.isdigit() else value
    detail={"case":row["case"],"expected":key,"context_facts":[f for f in key if fact_in(f,None)],
            "cited_context_facts":[f for f in key if fact_in(f,cited)],
            "answer_status":"error" if "error" in row else "returned",
            "citation_count":len(cited),"source_chars":sum(len(t) for _,_,t in texts),
            "elapsed_ms":row["elapsed_ms"],"has_context_trace":"context" in trace,**metadata}
    return detail


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",type=Path,required=True)
    p.add_argument("--pages",type=Path,required=True)
    p.add_argument("--gold-only",action="store_true")
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--run-dir",type=Path)
    p.add_argument("--library",type=int,default=1)
    p.add_argument("--holdout",action="store_true",help="用已冻结额外题的事实标注")
    a=p.parse_args()
    refs,public=build_refs(a.pages)
    if a.gold_only:
        save(a.out,public)
        return
    raw=json.loads((a.base/f"chunks-{a.library}-private.json").read_text())
    sources={str(c["id"]):(d,c["chunkIndex"],c["content"]) for d,cs in raw.items() for c in cs}
    inputs={p.stem.split("-")[-1]:json.loads(p.read_text()) for p in sorted(a.run_dir.glob("api-*.json"))}
    gold=({q["id"]:q["required"] for q in ANNOTATION["holdout"]} if a.holdout else ANNOTATION["pilot"])
    totals={}
    anchor=inputs.get("A",[])
    for mode,rows in inputs.items():
        cases=[]
        for row in rows:
            key=gold[row["case"]]
            case=measure(row,sources,key,refs)
            one=next((x for x in anchor if x["case"]==row["case"]),None)
            case["direct_unchanged_vs_A"]= (one["trace"].get("direct")==row["trace"].get("direct")
                   if one and "direct" in one["trace"] and "direct" in row["trace"] else None)
            cases.append(case)
        totals[mode]={"all_expected_facts":sum(len(c["expected"]) for c in cases),
                      "all_context_facts":sum(len(c["context_facts"]) for c in cases),"cases":cases}
    save(a.out,{"gold_spans":public,"modes":totals})
if __name__=="__main__":
    main()
