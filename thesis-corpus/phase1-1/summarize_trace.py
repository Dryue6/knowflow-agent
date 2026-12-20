#!/usr/bin/env python3
"""将环回验证轨迹转为可入报告的文档/块序号、各阶段金标题命中和引用计数。"""
import argparse
import json
from pathlib import Path
import re

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("run", type=Path)
p.add_argument("log", type=Path)
p.add_argument("--cases", nargs="*", default=["Q01", "Q02", "Q03", "Q11", "Q12"])
a = p.parse_args()
logs = a.log.read_text(errors="replace")
rx = re.compile(r"RAG_EVIDENCE kb=(\d+) q=([\da-f]+) path=(\w+) stage=(\w+) detail=(.*?) items=\[([^\]\n]*)\]")
out = []
for run in json.loads((a.run / "replay-private.json").read_text()):
    docids = {str(v): k for k, v in run["documents"].items()}
    queries = {r["query_key"]: r for r in run["queries"] if r["id"] in a.cases}
    observations = {r["id"]: {"path": {}, "top5": r["hits"], "legacy_top5": r["legacy_hits"],
                             "citation_count": len(r["citations"]) if "citations" in r else None}
                    for r in queries.values()}
    for kb, key, path, stage, detail, items in rx.findall(logs):
        if kb != str(run["kb"]) or key not in queries:
            continue
        row = queries[key]
        pairs = [x.split(":") for x in items.split(", ") if x]
        refs = [("S1_FULL" if row["id"] == "Q09" and fact == "S1" else fact) for fact in row["expected"]]
        exact = [[i + 1 for i, x in enumerate(pairs)
                  if x[2] in run["gold_chunks"].get(fact, [])] for fact in refs]
        branches = observations[row["id"]]["path"].setdefault(path, {})
        branches[stage] = {"count": len(pairs), "facts": dict(zip(refs, exact)),
                            "top": [f"{docids.get(x[0], '?')}:{x[1]}:{float(x[3]):.3f}" for x in pairs[:8]]}
        if detail:
            branches[stage]["detail"] = detail
    out.append({"attempt": run["attempt"], "cases": observations,
                "gold_chunks": {fact: [f"{doc}:{pos}" for doc, indexed in run["indices"].items()
                                      for chunk, pos in indexed.items() if chunk in ids]
                                for fact, ids in run["gold_chunks"].items()}})
print(json.dumps(out, ensure_ascii=False, indent=2))
