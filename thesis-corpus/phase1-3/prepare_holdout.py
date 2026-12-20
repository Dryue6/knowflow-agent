#!/usr/bin/env python3
"""为冻结的新中文题独立入库并核对金标范围；不在看过结果后换题。"""
import argparse
import json
from pathlib import Path
import secrets
import shutil

from evaluate import ANNOTATION, build_refs, normalized
from run_mode import HERE, replay, save


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot",type=Path,required=True)
    p.add_argument("--pages",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(mode=0o700,parents=True,exist_ok=False)
    refs,_=build_refs(a.pages)
    c=replay.Client("http://127.0.0.1:8080")
    creds=json.loads((a.pilot/"browser-session.json").read_text())
    c.token=c.request("/api/auth/login",creds)["token"]
    kb=c.request("/api/knowledge-bases",{"name":"Phase13 unseen rules "+secrets.token_hex(4),
                                       "description":"public engineering holdout only"})["id"]
    names={r["id"]:r["filename"] for r in json.loads((HERE.parent/"sources.json").read_text())}
    use=tuple(ANNOTATION["metadata"]["sources"])
    docs={alias:c.upload(kb, HERE.parent/"pdf"/names[alias])["documentId"] for alias in use}
    indexed={d:c.until_indexed(ident) for d,ident in docs.items()}
    chunks={alias:c.chunks(ident) for alias,ident in docs.items()}
    shutil.copy2(a.pilot/"browser-session.json",a.out/"browser-session.json")
    save(a.out/"replay-private.json",[{"kb":kb,"attempt":1,"documents":docs}])
    save(a.out/"chunks-1-private.json",chunks)
    cases=[]
    for q in ANNOTATION["holdout"]:
        present=[]
        for fact in q["required"]:
            if any(text in normalized(r["content"]) for doc,text in refs[fact] for r in chunks.get(doc,[])):
                present.append(fact)
        cases.append({"case":q["id"],"required":q["required"],"indexed_gold":present})
    save(a.out/"index-gold.json",{"files":{a:m["chunkCount"] for a,m in indexed.items()},"cases":cases})
    save(a.out/"questions.json",[{"id":q["id"],"q":q["question"]} for q in ANNOTATION["holdout"]])
if __name__=="__main__":
    main()
