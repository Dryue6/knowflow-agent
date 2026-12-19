#!/usr/bin/env python3
"""Loopback-only phase-1 smoke test; write private per-query observations as JSON."""
import argparse
import hashlib
import json
import re
import secrets
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_DOCS = ("FR-FIN", "FR-SEC", "LZ-CTRL")
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def normalized(s):
    return re.sub(r"[\W_]", "", s, flags=re.UNICODE)


def utf16_len(s):
    return len(s.encode("utf-16-le")) // 2


def extract_page(path, page):
    return subprocess.check_output(["pdftotext", "-f", str(page), "-l", str(page),
                                    str(path), "-"], text=True)


def check_gold(fixtures, paths, page_dir=None):
    results = {}
    for key, gold in fixtures["gold"].items():
        if page_dir:
            page_file = page_dir / (gold["doc"] + "-" + str(gold["page"]) + ".txt")
            s = page_file.read_bytes().decode("utf-8")
            parser = "repository-pdfbox"
        else:
            s = extract_page(paths[gold["doc"]], gold["page"])
            parser = "pdftotext-page-cross-check"
        retained = [(i, c) for i, c in enumerate(s) if normalized(c)]
        letters = "".join(c for _, c in retained)
        # Find a minimal ordered span, allowing unrelated occurrences earlier on the page.
        matched = []
        for m in re.finditer(re.escape(normalized(gold["anchors"][0])), letters):
            spans = [(m.start(), m.end())]
            for raw in gold["anchors"][1:]:
                anchor = normalized(raw)
                start = letters.find(anchor, spans[-1][1])
                if start < 0:
                    break
                spans.append((start, start + len(anchor)))
            if len(spans) == len(gold["anchors"]):
                matched.append((spans[-1][1] - spans[0][0], spans[0][0], spans[-1][1]))
        if not matched:
            raise AssertionError(f"cannot locate {key} in {gold['doc']} p{gold['page']}")
        _, i, j = min(matched)
        lo, hi = retained[i][0], retained[j-1][0] + 1
        results[key] = {"document": gold["doc"], "page": gold["page"], "section": gold["section"],
                        "utf16_start": utf16_len(s[:lo]), "utf16_end": utf16_len(s[:hi]),
                        "page_text_sha256": hashlib.sha256(s.encode()).hexdigest(), "parser": parser}
    return results


class Client:
    def __init__(self, url):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"} or parsed.username or parsed.password:
            raise ValueError("use an isolated loopback API")
        self.url = url.rstrip("/")
        self.token = None

    def request(self, path, data=None, accept="application/json", content_type="application/json", timeout=235):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode()
        headers = {"Accept": accept, "Content-Type": content_type}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        try:
            with NO_PROXY.open(urllib.request.Request(self.url+path, data=data, headers=headers), timeout=timeout) as r:
                if accept == "text/event-stream":
                    return r.read().decode("utf-8")
                result = json.load(r)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{path}: HTTP {e.code}, {e.read(450).decode(errors='replace')}") from e
        if result["code"] != "0":
            raise RuntimeError(f"{path}: {result['code']} {result['message']}")
        return result["data"]

    def upload(self, kb, pdf):
        boundary = secrets.token_hex(12)
        data = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{pdf.name}"\r\nContent-Type: application/pdf\r\n\r\n'.encode()
        data += pdf.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        return self.request(f"/api/knowledge-bases/{kb}/documents/upload", data, content_type="multipart/form-data; boundary="+boundary)

    def until_indexed(self, did):
        until = time.monotonic()+420
        while time.monotonic() < until:
            d = self.request(f"/api/documents/{did}")
            if d["status"] == "INDEXED":
                assert d["chunkCount"] > 0, d
                return d
            if d["status"] == "FAILED":
                raise RuntimeError(d.get("errorMessage") or "index failed")
            time.sleep(2)
        raise TimeoutError(f"index not ready: {did}")

    def chunks(self, did):
        rows = []
        for p in range(1,100):
            result = self.request(f"/api/documents/{did}/chunks?page={p}&size=20")
            rows.extend(result["records"])
            if len(rows) >= result["total"]:
                return rows
        raise RuntimeError("chunk list exceeded safety bound")


def hit(chunks, gid, fixture, ids):
    gold = fixture["gold"][gid]
    return any(str(c["documentId"]) == str(ids[gold["doc"]])
               and all(normalized(a) in normalized(c["content"]) for a in gold["anchors"]) for c in chunks)


def sse_events(payload):
    parsed = []
    for fragment in re.split(r"\r?\n\r?\n",payload.strip()):
        event = next((l[6:].strip() for l in fragment.splitlines() if l.startswith("event:")), None)
        if event:
            parsed.append(event)
    return parsed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api", default="http://127.0.0.1:8080")
    p.add_argument("--output", type=Path, required=True, help="private location outside repository")
    p.add_argument("--page-text-dir", type=Path, help="private exact parser page exports; otherwise cross-check via pdftotext")
    p.add_argument("--evidence-only", action="store_true")
    p.add_argument("--ask", nargs="*", help="limit generation to selected question IDs; retrieval still runs on all questions")
    p.add_argument("--browser-session", action="store_true", help="save isolated test-account login for local UI smoke")
    a = p.parse_args()
    if ROOT.parent in a.output.resolve().parents or a.output.exists():
        raise SystemExit("Use a fresh output directory outside the repository.")
    a.output.mkdir(mode=0o700, parents=True)
    fixtures = json.loads((ROOT/"phase1/pilot_cases.json").read_text(encoding="utf-8"))
    allowed = {q["id"] for q in fixtures["questions"]}
    if a.ask is not None and (set(a.ask) - allowed):
        p.error("unknown question ID in --ask")
    entries = {r["id"]: r for r in json.loads((ROOT/"sources.json").read_text(encoding="utf-8"))}
    paths = {k: ROOT/"pdf"/entries[k]["filename"] for k in EXPECTED_DOCS}
    dump = lambda name,obj: (a.output/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    fact_report = check_gold(fixtures, paths, a.page_text_dir)
    dump("evidence.json",{"evidence":fact_report,"original_sha256":{k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in paths.items()}})
    if a.evidence_only:
        return
    c = Client(a.api)
    user = "phase1-" + secrets.token_hex(5)
    pw = secrets.token_urlsafe(18)
    c.request("/api/auth/register",{"username":user,"password":pw,"displayName":"Phase1 Pilot"})
    c.token = c.request("/api/auth/login",{"username":user,"password":pw})["token"]
    if a.browser_session:
        (a.output/"browser-session.json").write_text(json.dumps({"username":user,"password":pw}),encoding="utf-8")
    state = []
    for attempt in (1,2):
        kb = c.request("/api/knowledge-bases",{"name":f"Phase1 baseline {attempt} {user}","description":"public pilot"})["id"]
        ids, counts, coverage = {},{},{}
        for k,path in paths.items():
            did = c.upload(kb,path)["documentId"]
            ids[k]=did
            counts[k]=c.until_indexed(did)["chunkCount"]
            rows = c.chunks(did)
            assert len(rows) == counts[k] and all(r.get("vectorId") for r in rows), k
            coverage[k]=[g for g,x in fixtures["gold"].items() if x["doc"]==k and hit(rows,g,fixtures,ids)]
        rec = {"run":attempt,"kb":kb,"ids":ids,"chunk_counts":counts,"indexed_evidence":coverage,"queries":[]}
        state.append(rec); dump("observations.json",state)
        for q in fixtures["questions"]:
            start=time.monotonic()
            chunks=c.request("/api/rag/search",{"knowledgeBaseId":kb,"query":q["q"],"topK":5})["chunks"] or []
            elapsed=round((time.monotonic()-start)*1000)
            matched=[g for g in q["expected"] if hit(chunks,g,fixtures,ids)]
            row={"id":q["id"],"candidate_count":len(chunks),"top5_ms":elapsed,"hits":matched,
                 "candidate_ids":[{"document":x["documentId"],"chunk":x["chunkId"],"score":x["score"]} for x in chunks]}
            if attempt==1 and (a.ask is None or q["id"] in a.ask):
                try:
                    answer=c.request("/api/rag/ask",{"knowledgeBaseId":kb,"question":q["q"]})
                    row["answer"]=answer["answer"]; row["citations"]=answer.get("citations")
                    row["expected_terms_found"]=[t for t in q["answer_terms"] if t in row["answer"]]
                except (RuntimeError,TimeoutError,OSError) as ex:
                    row["answer_error"]=str(ex)
            print(attempt,q["id"],len(chunks),matched,flush=True)
            rec["queries"].append(row); dump("observations.json",state)
        if attempt==1:
            did=ids["FR-FIN"]; before=c.chunks(did)
            c.request(f"/api/documents/{did}/reindex",{})
            c.until_indexed(did); after=c.chunks(did)
            akey=lambda rows: [(x["chunkIndex"],hashlib.sha256(x["content"].encode()).hexdigest()) for x in rows]
            rec["reindex_same_order_content"]=akey(before)==akey(after) and len({x["vectorId"] for x in after})==len(after)
            sid=c.request("/api/chat/sessions",{"knowledgeBaseId":kb,"title":"Phase1 SSE"})["id"]
            try:
                raw=c.request(f"/api/chat/sessions/{sid}/messages/stream",{"content":fixtures["questions"][0]["q"]},accept="text/event-stream")
                rec["sse_events"]=sse_events(raw)
                (a.output/"sse.txt").write_text(raw,encoding="utf-8")
            except (RuntimeError,TimeoutError,OSError) as ex:
                rec["sse_error"]=str(ex)
            dump("observations.json",state)


if __name__ == "__main__":
    main()
