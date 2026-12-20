#!/usr/bin/env python3
"""汇总真实回放的脱敏证据和人工判定；不读或发布答复正文、引文正文与内部 ID。"""
import argparse
from collections import Counter
import json
from pathlib import Path


def read_rows(path):
    """接受回放 JSON 列表，或具有 rows 字段的对象。"""
    v = json.loads(path.read_text())
    rows = v if isinstance(v,list) else v["rows"]
    if not isinstance(rows,list):
        raise ValueError("期望行列表")
    return rows


def index_rows(rows, label):
    """键由库实验序号与题号构成；单个库可不传 library（默认 1）。"""
    index = {}
    for row in rows:
        key = (int(row.get("library",1)),row["case"])
        if key in index:
            raise ValueError(f"{label}: 重复实验键 {key}")
        index[key] = row
    return index


def identity(row):
    """原文指纹如果没有记录，不能仅凭同一候选断言用的原文一致。"""
    parts = row.get("trace",{})
    chunks = parts.get("direct",{}).get("chunks")
    if chunks is None:
        chunks = row.get("retrieved_direct")
    evidence = row.get("input_fingerprint")
    if evidence is None:
        evidence = parts.get("input",{}).get("fingerprint")
    return chunks,evidence


def exact(a,b):
    """没有输入的字段是没测，不是失败或成功。"""
    return (a == b) if a is not None and b is not None else None


def compact_browser(rows):
    """检查事件结尾及正文出现，但只让人工判分说明正文语义。"""
    clean=[]
    for r in rows:
        events=set(r.get("events",[]))
        clean.append({
            "case": r["case"],"http":r["status"],
            "completed": all(e in events for e in ("userMessageId","assistantMessageId","citations")) and "error" not in events,
            "citation_count":len(r.get("citation_chunk_ids",[])),
            "visible_citations":r.get("citations_visible"),
            "elapsed_ms":r.get("elapsed_ms"),
            "first_checked_frame_ms":r.get("first_verified_ms"),
        })
    return clean


def compact_semantics(row):
    """人工评分仅保留枚举值。带支持性结论，由独立评阅对原文验证。"""
    states = Counter()
    citations = Counter()
    negatives = Counter()
    for fact in row.get("facts",[]):
        states[fact["status"]]+=1
        citations[fact["citation_status"]]+=1
    for fact in row.get("no_evidence_parts",[]):
        negatives[fact["status"]]+=1
    return {
        "positive_fact_states":dict(states),
        "fact_citation_states":dict(citations),
        "negative_part_states":dict(negatives),
        "unsupported_additions":row.get("unsupported_additions"),
        "false_refusals":row.get("false_refusals"),
        "complete_supported_answer":row.get("complete_supported_answer"),
        "answer_unfinished":row.get("answer_unfinished"),
        "partial_attribution_checked":row.get("partial_attribution_checked"),
    }


def compact_run(row, manual):
    """缺失的计量字段保留 null，不推导假的服务指标。"""
    return {
        "case":row["case"],"library":int(row.get("library",1)),
        "technical_status": "error" if "error" in row else ("returned" if "answer" in row else "unverified"),
        "elapsed_ms":row.get("elapsed_ms"),
        "first_verified_ms":row.get("first_verified_ms"),
        "model_call_count":row.get("model_call_count"),
        "input_tokens":row.get("input_tokens"),
        "generated_tokens":row.get("generated_tokens"),
        "output_budget":row.get("output_budget"),
        "finish_reasons":row.get("finish_reasons"),
        "split_decision":row.get("split_decision"),
        "subanswer_validation":dict(Counter(x["status"] for x in row["subanswers"])) if "subanswers" in row else None,
        "citation_count":len(row.get("citation_chunk_ids",[])),
        "semantics":compact_semantics(manual) if manual is not None else None,
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for m in ("g0","g1","g2"):
        p.add_argument("--"+m,type=Path,required=True,help="同序号知识库的私有回放 JSON")
    p.add_argument("--review",type=Path,help="人工评阅列表：库号、题号和 mode；详见说明")
    p.add_argument("--browser",type=Path,help="真实浏览器回放记录（私有）")
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    modes={m.upper():index_rows(read_rows(getattr(a,m)),m) for m in ("g0","g1","g2")}
    scores={}
    if a.review:
        for v in read_rows(a.review):
            k=(v["mode"],int(v.get("library",1)),v["case"])
            if k in scores:
                raise ValueError(f"重复人工评分键 {k}")
            scores[k]=v
    keys=sorted(set().union(*(set(v) for v in modes.values())))
    comparison=[]
    for key in keys:
        g0,g1,g2=(modes[m].get(key) for m in ("G0","G1","G2"))
        row={"library":key[0],"case":key[1]}
        for v,y,suffix in [(g0,g1,"G0_G1"),(g1,g2,"G1_G2")]:
            aa=identity(v) if v else (None,None)
            bb=identity(y) if y else (None,None)
            row["direct_order_equal_"+suffix]=exact(aa[0],bb[0])
            row["input_equal_"+suffix]=exact(aa[1],bb[1])
        row["same_generation_G1_G2"]=exact(g1.get("generation_id") if g1 else None,g2.get("generation_id") if g2 else None)
        comparison.append(row)
    results={m:[compact_run(v,scores.get((m,*k))) for k,v in sorted(series.items())] for m,series in modes.items()}
    a.out.write_text(json.dumps({"comparison":comparison,"modes":results,
                                "browser":compact_browser(read_rows(a.browser)) if a.browser else []},
                                ensure_ascii=False,indent=2)+"\n")


if __name__=="__main__":
    main()
