#!/usr/bin/env python3
"""隔离云试点的问答、证据范围及引用回归；仅将脱敏摘要提交 Git。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import secrets

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "phase1"))
from verify_baseline import Client, EXPECTED_DOCS, hit, normalized, utf16_len
FIXTURE = json.loads((HERE.parent / "phase1/pilot_cases.json").read_text())
SPANS = json.loads((HERE / "evidence-spans.json").read_text())
CASE_IDS = ("Q01", "Q02", "Q03", "Q11", "Q12")


def evidence(pages):
    """使用唯一的前后锚点定位完整命题；拒绝歧义及异常距离。"""
    result = {}
    for fact, alternatives in SPANS.items():
        result[fact] = []
        for item in alternatives:
            page = (pages / f"{item['doc']}-{item['page']}.txt").read_bytes().decode("utf-8")
            positions = [i for i, c in enumerate(page) if normalized(c)]
            chars = "".join(page[i] for i in positions)
            begin, end = normalized(item["start"]), normalized(item["end"])
            starts = list(re.finditer(re.escape(begin), chars))
            if len(starts) != 1:
                raise ValueError(f"{fact}: 起点必须唯一，实际 {len(starts)} 处")
            i = starts[0].start()
            j = chars.find(end, starts[0].end())
            if j < 0 or j - i > 180:
                raise ValueError(f"{fact}: 找不到近距离终点")
            lo, hi = positions[i], positions[j + len(end) - 1] + 1
            result[fact].append({**item, "start_utf16": utf16_len(page[:lo]),
                "end_utf16": utf16_len(page[:hi]),
                "page_sha256": hashlib.sha256(page.encode()).hexdigest(), "text": page[lo:hi]})
    return result


def matched(chunks, fact, refs, ids):
    """同一事实可有多个独立出处；其余旧题按原摸底口径对照。"""
    if fact not in refs:
        return hit(chunks, fact, FIXTURE, ids)
    return any(str(x["documentId"]) == str(ids[alt["doc"]])
               and normalized(alt["text"]) in normalized(x["content"])
               for alt in refs[fact] for x in chunks)


def java_hash(value):
    """将题目与服务端试验日志配对；不把提问或正文写进阶段日志。"""
    u = value.encode("utf-16-be")
    h = 0
    for i in range(0, len(u), 2):
        h = (31 * h + int.from_bytes(u[i:i+2], "big")) & 0xffffffff
    return f"{h:x}"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api", default="http://127.0.0.1:8080")
    p.add_argument("--pages", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--evidence-only", action="store_true")
    p.add_argument("--search-only", action="store_true")
    a = p.parse_args()
    out = a.output.resolve()
    if out.is_relative_to(HERE.parents[1]):
        p.error("输出必须在仓库外，且不得已有。")
    out.mkdir(mode=0o700, parents=True)
    refs = evidence(a.pages)
    slim = {k: [{i: v for i, v in x.items() if i != "text"} for x in vals] for k, vals in refs.items()}
    dump = lambda k, v: (out / k).write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n")
    dump("verified-spans.json", slim)
    if a.evidence_only:
        return
    c = Client(a.api)
    creds = {"username": "kf-replay-" + secrets.token_hex(5), "password": secrets.token_urlsafe(18)}
    c.request("/api/auth/register", {**creds, "displayName": "RAG Replay"})
    c.token = c.request("/api/auth/login", creds)["token"]
    dump("browser-session.json", creds)
    docs = {row["id"]: HERE.parent / "pdf" / row["filename"]
            for row in json.loads((HERE.parent / "sources.json").read_text()) if row["id"] in EXPECTED_DOCS}
    runs = []
    for attempt in (1, 2):
        kb = c.request("/api/knowledge-bases", {"name": f"RAG replay {attempt} {creds['username']}",
                        "description": "public policy pilot"})["id"]
        ids, indices = {}, {}
        for doc, file in docs.items():
            did = c.upload(kb, file)["documentId"]
            ids[doc] = did
            c.until_indexed(did)
            indices[doc] = {str(x["id"]): x["chunkIndex"] for x in c.chunks(did)}
        run = {"attempt": attempt, "kb": kb, "documents": ids, "indices": indices, "queries": []}
        runs.append(run)
        for q in FIXTURE["questions"]:
            query, qid = q["q"], q["id"]
            h = c.request("/api/rag/search", {"knowledgeBaseId": kb, "query": query, "topK": 5})
            chunks = h.get("chunks") or []
            row = {"id": qid, "query_key": java_hash(query),
                   "expected": q["expected"], "hits": [f for f in q["expected"] if matched(chunks, "S1_FULL" if qid == "Q09" and f == "S1" else f, refs, ids)],
                   "legacy_hits": [f for f in q["expected"] if hit(chunks, f, FIXTURE, ids)],
                   "rank": [{"document": x["documentId"], "chunk": x["chunkId"], "position": x["chunkIndex"], "score": x["score"]} for x in chunks]}
            if not a.search_only and qid in CASE_IDS:
                ans = c.request("/api/rag/ask", {"knowledgeBaseId": kb, "question": query})
                # 自然语言是否正确仍须人工核对；这些词只用于辅助复查。
                row["answer"] = ans["answer"]
                row["citations"] = ans.get("citations") or []
                row["expected_terms_present"] = all(w in ans["answer"] for w in q["answer_terms"]) if q["answer_terms"] else None
            run["queries"].append(row)
            dump("replay-private.json", runs)
            print(attempt, qid, len(chunks), row["hits"], "legacy", row["legacy_hits"], flush=True)


if __name__ == "__main__":
    main()
