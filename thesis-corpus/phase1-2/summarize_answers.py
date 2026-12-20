#!/usr/bin/env python3
"""输出可公开的逐题证据与引用统计；不公开答案、正文、高亮、内部 ID 或原始错误。"""
import argparse
import json
from pathlib import Path
import re


def read(file):
    return json.loads(file.read_text()) if file.is_file() else []


def answer_metrics(rows):
    """按条件保存完整案例，并区分断言错误与模型/传输错误。"""
    table={}
    for row in rows:
        case=row["case"]
        evidence_ts=row["trace"].get("sentence_evidence", ("", []))[0]
        table[case]={
            "status":"request_error" if "error" in row else "response",
            "retrieval_trace_present":"direct" in row["trace"],
            "retrieved_direct":len(row["trace"].get("direct", ("", []))[1]),
            "final_context_chunks":len(row["trace"].get("context", ("", []))[1]),
            "question_gold_facts_in_context":row["input_evidence"],
            "source_chars_excluding_markup":row["source_chars"],
            "segment_picker_ran":"sentence_evidence" in row["trace"],
            "segment_picker_used_ranges":bool(re.search(r"utf16ChunkRanges=\[[^]]+\]",evidence_ts)),
            "elapsed_ms":row["elapsed_ms"],
            "citations":len(row.get("citation_chunk_ids",[]))}
    return table


def browser_metrics(rows):
    """SSE 正常结束只算链路通过；正文支持性需要独立人工判定。"""
    return {r["case"]:{"http":r["status"],"finished":"assistantMessageId" in r["events"] and "error" not in r["events"],
                       "citations_visible":r["citations_visible"],"citations":len(r["citation_chunk_ids"]),
                       "actual_answer_nonempty":bool(r.get("assistant_text","").strip())} for r in rows}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--whole",type=Path,required=True)
    p.add_argument("--sentences",type=Path,required=True)
    p.add_argument("--lower-negative",type=Path,required=True)
    p.add_argument("--whole-browser",type=Path,required=True)
    p.add_argument("--sentences-browser",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    w,s=read(a.whole),read(a.sentences)
    def direct(rows,case):
        return next((r["trace"].get("direct") for r in rows if r["case"]==case), None)
    same={}
    for case in {r["case"] for r in w}&{r["case"] for r in s}:
        before,after=direct(w,case),direct(s,case)
        same[case]=(before==after) if before is not None and after is not None else None
    result={"whole_chunk_api":answer_metrics(w),
            "selected_sentence_api":answer_metrics(s),
            "direct_candidate_list_equal":dict(sorted(same.items())),
            "lower_threshold_negative_api":answer_metrics(read(a.lower_negative)),
            "whole_chunk_sse":browser_metrics(read(a.whole_browser)),
            "selected_sentence_sse":browser_metrics(read(a.sentences_browser))}
    a.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
if __name__=="__main__":
    main()
