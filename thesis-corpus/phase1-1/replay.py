#!/usr/bin/env python3
"""隔离云试点的问答、证据范围及引用回归；仅将脱敏摘要提交 Git。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import secrets
import shutil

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



def run_search(c, run, refs):
    """同一知识库、同一标注和检索预算下重跑12题，不复用已存排名。"""
    ids, rows = run["documents"], []
    for q in FIXTURE["questions"]:
        query, qid = q["q"], q["id"]
        h = c.request("/api/rag/search", {"knowledgeBaseId": run["kb"], "query": query, "topK": 5})
        chunks = h.get("chunks") or []
        row = {"id": qid, "query_key": java_hash(query), "expected": q["expected"],
               "hits": [f for f in q["expected"] if matched(chunks, "S1_FULL" if qid == "Q09" and f == "S1" else f, refs, ids)],
               "legacy_hits": [f for f in q["expected"] if hit(chunks, f, FIXTURE, ids)],
               "rank": [{"document": x["documentId"], "chunk": x["chunkId"], "position": x["chunkIndex"], "score": x["score"]} for x in chunks]}
        rows.append(row)
        print(run["attempt"], qid, len(chunks), row["hits"], "legacy", row["legacy_hits"], flush=True)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api", default="http://127.0.0.1:8080")
    p.add_argument("--pages", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--evidence-only", action="store_true")
    p.add_argument("--search-only", action="store_true")
    p.add_argument("--resume-answers", action="store_true", help="复用本次隔离运行已创建的知识库和检索结果")
    p.add_argument("--paired-with", type=Path, help="同一隔离环境复用两库和索引，在新目录重测，避免重建影响对照")
    p.add_argument("--first-existing", nargs=2, metavar=("OUTPUT", "KB_ID"),
                   help="原运行检索前中断时，在同一环境核对首库源图后复用，再新建第二个库")

    p.add_argument("--only-cases", nargs="+", choices=CASE_IDS, default=CASE_IDS)
    p.add_argument("--only-runs", nargs="+", type=int, choices=(1, 2), default=(1, 2))

    a = p.parse_args()
    out = a.output.resolve()
    if out.is_relative_to(HERE.parents[1]):
        p.error("输出必须在仓库外，且不得已有。")
    if sum(bool(x) for x in (a.resume_answers, a.paired_with, a.first_existing)) > 1:
        p.error("三种复用模式只能选其一")
    if not a.resume_answers:
        out.mkdir(mode=0o700, parents=True)
    refs = evidence(a.pages)
    slim = {k: [{i: v for i, v in x.items() if i != "text"} for x in vals] for k, vals in refs.items()}
    dump = lambda k, v: (out / k).write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n")
    if not a.resume_answers:
        dump("verified-spans.json", slim)
    if a.evidence_only:
        return
    c = Client(a.api)
    if a.resume_answers or a.paired_with:
        before = out if a.resume_answers else a.paired_with.resolve()
        creds = json.loads((before / "browser-session.json").read_text())
        c.token = c.request("/api/auth/login", creds)["token"]
        runs = json.loads((before / "replay-private.json").read_text())
        if a.paired_with:
            dump("browser-session.json", creds)
            for rec in runs:
                name = f"chunks-{rec['attempt']}-private.json"
                shutil.copyfile(before / name, out / name)
                rec["queries"] = run_search(c, rec, refs)
                dump("replay-private.json", runs)
    else:
        if a.first_existing:
            incomplete, old_kb = Path(a.first_existing[0]), int(a.first_existing[1])
            creds = json.loads((incomplete / "browser-session.json").read_text())
        else:
            creds = {"username": "kf-replay-" + secrets.token_hex(5), "password": secrets.token_urlsafe(18)}
            c.request("/api/auth/register", {**creds, "displayName": "RAG Replay"})
        c.token = c.request("/api/auth/login", creds)["token"]
        dump("browser-session.json", creds)
        docs = {row["id"]: HERE.parent / "pdf" / row["filename"]
                for row in json.loads((HERE.parent / "sources.json").read_text()) if row["id"] in EXPECTED_DOCS}
        runs = []
        for attempt in (1, 2):
            reuse = bool(a.first_existing) and attempt == 1
            if reuse:
                kb = old_kb
                prior = json.loads((incomplete / "chunks-1-private.json").read_text())
                if set(prior) != set(docs):
                    raise ValueError("先前首库文档集合不完整")
            else:
                kb = c.request("/api/knowledge-bases", {"name": f"RAG replay {attempt} {creds['username']}",
                                "description": "public policy pilot"})["id"]
                prior = {}
            ids, indices, by_doc = {}, {}, {}
            for doc, file in docs.items():
                did = prior[doc][0]["documentId"] if reuse else c.upload(kb, file)["documentId"]
                ids[doc] = did
                meta = c.until_indexed(did)
                if str(meta["knowledgeBaseId"]) != str(kb):
                    raise ValueError("文档所属知识库不一致")
                by_doc[doc] = c.chunks(did)
                indices[doc] = {str(x["id"]): x["chunkIndex"] for x in by_doc[doc]}
                if reuse and [(x["id"], x["content"], x["vectorId"]) for x in prior[doc]] != [
                        (x["id"], x["content"], x["vectorId"]) for x in by_doc[doc]]:
                    raise ValueError("中断后首库切块或索引改变")
            dump(f"chunks-{attempt}-private.json", by_doc)
            gold_chunks = {}
            for fact in set(FIXTURE["gold"]) | set(refs):
                doc = refs[fact][0]["doc"] if fact in refs else FIXTURE["gold"][fact]["doc"]
                gold_chunks[fact] = [str(chunk["id"]) for chunk in by_doc[doc]
                                     if matched([chunk], fact, refs, ids)]
            run = {"attempt": attempt, "kb": kb, "documents": ids, "indices": indices,
                   "gold_chunks": gold_chunks, "queries": []}
            runs.append(run)
            dump("replay-private.json", runs)
            run["queries"] = run_search(c, run, refs)
            dump("replay-private.json", runs)
    # 先固定两库检索结果。单次模型错误应单列，不让剩余问答和引用未测。
    if not a.search_only:
        questions = {q["id"]: q for q in FIXTURE["questions"]}
        for run in runs:
            if run["attempt"] not in a.only_runs:
                continue
            for row in run["queries"]:
                qid = row["id"]
                if qid not in a.only_cases:
                    continue
                q = questions[qid]
                # 重录单题前清空旧结论，避免本次超时后仍把上轮答案当作通过。
                for field in ("answer", "answer_error", "citations", "expected_terms_present"):
                    row.pop(field, None)
                try:
                    ans = c.request("/api/rag/ask", {"knowledgeBaseId": run["kb"], "question": q["q"]})
                    # 关键词只用作辅助复查，自然语言正确性仍由人工核对。
                    row["answer"] = ans["answer"]
                    row["citations"] = ans.get("citations") or []
                    row["expected_terms_present"] = all(w in ans["answer"] for w in q["answer_terms"]) if q["answer_terms"] else None
                    print(run["attempt"], qid, "ask", row["expected_terms_present"], len(row["citations"]), flush=True)
                except (RuntimeError, TimeoutError, OSError) as exc:
                    row["answer_error"] = str(exc)
                    print(run["attempt"], qid, "ask error", type(exc).__name__, flush=True)
                dump("replay-private.json", runs)



if __name__ == "__main__":
    main()
