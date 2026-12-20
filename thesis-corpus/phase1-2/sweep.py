#!/usr/bin/env python3
"""固定知识库和 Top-5 的向量门槛对照；原始日志与问答不会写入报告。"""
import argparse
import json
from pathlib import Path
import re
import sys
from time import monotonic
import urllib.request

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "phase1-1"))
import replay
from verify_baseline import check_gold, normalized
PROTOCOL = json.loads((HERE / "protocol.json").read_text())


def trace_lines(log, offset):
    """仅解析本次串行请求新增日志，不混用其他题的向量变体。"""
    with log.open("rb") as file:
        file.seek(offset)
        lines = file.read().decode("utf-8", errors="replace").splitlines()
    result = {}
    for line in lines:
        stage = re.search(r"RAG_EVIDENCE .* path=SEARCH stage=(\w+) detail=(.*?) items=\[(.*)]", line)
        if stage:
            refs = [x.split(":") for x in stage[3].split(", ") if x]
            result[stage[1]] = (stage[2], [(r[2], float(r[3])) for r in refs])
    variants = [m[1] for x in lines if (m := re.search(r"当前查询变体\[\d+]:\s*(.*)$",x))]
    return result, variants


def exact(db, kb, variants, gold):
    """用实际 BGE 变体、同表向量走全表精确排名，并比对正常 SQL 查询计划。"""
    import psycopg
    raw = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    rows, plan = [], []
    base = """SELECT chunk_id, 1-(embedding OPERATOR(public.<=>) %s::public.vector) AS score
             FROM document.document_vector WHERE knowledge_base_id=%s
             ORDER BY embedding OPERATOR(public.<=>) %s::public.vector"""
    with psycopg.connect(db) as conn, conn.cursor() as cur:
        for i, text in enumerate(variants, 1):
            req = urllib.request.Request("http://127.0.0.1:18091/v1/embeddings",
                     data=json.dumps({"input": text}).encode(), headers={"Content-Type":"application/json"})
            with raw.open(req, timeout=45) as response:
                e = json.load(response)["data"][0]["embedding"]
            if len(e) != 512:
                raise RuntimeError("不是已验证的 512 维真实 BGE 向量")
            vec = "[" + ",".join(map(str, e + [0.0] * 512)) + "]"
            if i == 1:
                cur.execute("EXPLAIN (FORMAT JSON) " + base + " LIMIT 30", (vec, kb, vec))
                def scan(node):
                    plan.append(node["Node Type"] + (":" + node["Index Name"] if "Index Name" in node else ""))
                    for child in node.get("Plans", []):
                        scan(child)
                scan(cur.fetchone()[0][0]["Plan"])
            cur.execute("SET LOCAL enable_indexscan=off")
            cur.execute("SET LOCAL enable_bitmapscan=off")
            cur.execute(base + ", chunk_id", (vec, kb, vec))
            rs = cur.fetchall()
            rows.append({"variant":i,"indexed_chunks":len(rs),"gold":[{"rank": j,"cosine":round(s,5)}
                           for j,(cid,s) in enumerate(rs,1) if str(cid) in gold]})
    return {"ordinary_sql_plan":plan,"exact_ranks":rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--pages", required=True, type=Path)
    p.add_argument("--log", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--db", help="隔离试点 PostgreSQL DSN；只读诊断", required=True)
    a = p.parse_args()
    replay.SPANS.update(PROTOCOL["purchase_evidence"])
    refs = replay.evidence(a.pages)
    client = replay.Client("http://127.0.0.1:8080")
    creds = json.loads((a.base / "browser-session.json").read_text())
    client.token = client.request("/api/auth/login", creds)["token"]
    original = json.loads((a.base / "replay-private.json").read_text())
    output = {"purchase_gold": {key: [{k:v for k,v in rr.items() if k not in {"text", "start", "end"}}
                 for rr in refs[key]] for key in PROTOCOL["purchase_evidence"]}, "libraries": []}
    for run in original:
        kb, ids = run["kb"], run["documents"]
        old = json.loads((a.base / f"chunks-{run['attempt']}-private.json").read_text())
        gold = {fact: {str(c["id"]) for doc in old.values() for c in doc
                       if replay.matched([c], fact, refs, ids)} for fact in PROTOCOL["purchase_evidence"]}
        assert all(gold.values()), "PDFBox 原文完整命题没有在切片内找到，应单列切块问题"
        results = []
        for threshold in PROTOCOL["thresholds"]:
            cases = []
            for q in replay.FIXTURE["questions"]:
                offset = a.log.stat().st_size
                start = monotonic()
                chunks = client.request("/api/rag/search", {"knowledgeBaseId": kb,"query":q["q"],
                                        "topK":5,"minScore":threshold})["chunks"]
                elapsed = monotonic()-start
                stage, variants = trace_lines(a.log, offset)
                want = q["expected"]
                hits = [gid for gid in want if replay.matched(chunks, "S1_FULL" if q["id"]=="Q09" and gid=="S1" else gid, refs, ids)]
                row = {"case":q["id"],"facts":want,"hits":hits,"result_count":len(chunks),
                       "search_ms":round(elapsed*1000),"candidate_counts":{k:len(s[1]) for k,s in stage.items()},
                       "vector_status":stage.get("vector", ("MISSING", []))[0]}
                if threshold == 0.8 and q["id"] in ("Q04","Q07","Q10"):
                    expected = gold[want[0]]
                    assert variants, "向量未调用或变体日志缺失，不能声称已经执行精确向量诊断"
                    row["exact"] = exact(a.db,kb,variants,expected)
                if "keyword" not in stage or "vector" not in stage:
                    raise RuntimeError("缺少检索阶段轨迹，无法判断运行档是否生效")
                if f"vectorMin={threshold}" not in stage["keyword"][0]:
                    raise RuntimeError("请求的向量档位与实际运行档位不一致")
                cases.append(row)
                print(run["attempt"],threshold,q["id"],hits,row["vector_status"],flush=True)
            scored = [r for r in cases if r["facts"]]
            results.append({"threshold":threshold,"n":len(scored),
                            "complete":sum(r["facts"]==r["hits"] for r in scored),
                            "macro":sum(len(r["hits"])/len(r["facts"]) for r in scored)/len(scored),
                            "micro":sum(len(r["hits"]) for r in scored)/sum(len(r["facts"]) for r in scored),
                            "cases":cases})
        output["libraries"].append({"library":run["attempt"],"profiles":results})
        a.out.write_text(json.dumps(output, indent=2, ensure_ascii=False)+"\n")
if __name__ == "__main__":
    main()
