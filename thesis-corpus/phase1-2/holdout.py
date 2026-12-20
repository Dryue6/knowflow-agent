#!/usr/bin/env python3
"""以冻结的企业制度复核阈值选择；新建独立库，不读论文正式测试集。"""
import argparse
import json
from pathlib import Path
from time import monotonic
import sys
import secrets

from sweep import HERE, PROTOCOL, replay, normalized
sys.path.insert(0, str(HERE.parent / "phase1"))
from verify_baseline import check_gold


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--pages", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    cases = PROTOCOL["holdout"]
    paths = {f["id"]: HERE.parent / "pdf" / f["filename"] for f in json.loads((HERE.parent / "sources.json").read_text())}
    # 入库前固定页内范围和本文版本，避免从检索结果倒推金标。
    marks = check_gold({"gold": {q["id"]:q for q in cases}}, paths, a.pages)
    spans = {}
    for q in cases:
        ref = marks[q["id"]]
        text = (a.pages / f"{q['doc']}-{q['page']}.txt").read_bytes().decode()
        spans[q["id"]] = normalized(text.encode("utf-16-le")[2*ref["utf16_start"]:2*ref["utf16_end"]].decode("utf-16-le"))
    c = replay.Client("http://127.0.0.1:8080")
    c.token = c.request("/api/auth/login", json.loads((a.base / "browser-session.json").read_text()))["token"]
    kb = c.request("/api/knowledge-bases",{"name":"Unseen policy " + secrets.token_hex(4),
                                           "description":"separate public engineering holdout"})["id"]
    ids = {d:c.upload(kb, paths[d])["documentId"] for d in sorted({q["doc"] for q in cases})}
    chunks = {d:c.chunks(ids[d]) if c.until_indexed(ids[d])["chunkCount"] else []
              for d in ids}
    for q in cases:
        if not any(spans[q["id"]] in normalized(row["content"]) for row in chunks[q["doc"]]):
            raise ValueError(f"{q['id']}: 冻结原文未完整落入切片，不可静默更换题目")
    result = {"scope":"independent small engineering holdout, not formal test set","count":len(cases),
              "chunks":{d:len(rows) for d,rows in chunks.items()},"gold":marks,"profiles":[]}
    for threshold in PROTOCOL["thresholds"]:
        observations = []
        for q in cases:
            start = monotonic()
            chunks = c.request("/api/rag/search",{"knowledgeBaseId":kb,"query":q["q"],"topK":5,
                                                   "minScore":threshold})["chunks"]
            hit = [i for i,cand in enumerate(chunks,1)
                   if str(cand["documentId"])==str(ids[q["doc"]]) and spans[q["id"]] in normalized(cand["content"])]
            observations.append({"case":q["id"],"gold_positions":hit,"search_ms":int((monotonic()-start)*1000)})
            print(threshold,q["id"],hit,flush=True)
        result["profiles"].append({"threshold":threshold,"hits":sum(bool(x["gold_positions"]) for x in observations),
                                   "cases": observations})
    a.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
if __name__ == "__main__":
    main()
