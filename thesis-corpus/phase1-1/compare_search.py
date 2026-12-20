#!/usr/bin/env python3
"""用同一试点金标比较两轮检索。不包含完整回答、凭据、问句或临时数据库 ID。"""
import argparse
import json
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("before", type=Path)
p.add_argument("after", type=Path)
a = p.parse_args()


def load(folder):
    return json.loads((folder / "replay-private.json").read_text())


def summary(queries, field="hits"):
    pairs = [
        (len(q[field]), len(q["expected"]))
        for q in queries if q["expected"]
    ]
    return {
        "evaluable_questions": len(pairs),
        "complete": sum(hits == gold for hits, gold in pairs),
        "macro_recall_at_5": round(sum(hits/gold for hits, gold in pairs)/len(pairs), 4),
        "micro_recall_at_5": round(sum(hits for hits, _ in pairs)/sum(gold for _, gold in pairs), 4),
    }


before, after = load(a.before), load(a.after)
if len(before) != 2 or len(after) != 2:
    raise SystemExit("必须有两套知识库")
results = []
for x, y in zip(before, after):
    if x["kb"] != y["kb"] or x["documents"] != y["documents"] or x["indices"] != y["indices"]:
        raise SystemExit("不能把不同索引作为同库配对")
    if len(x["queries"]) != 12 or len(y["queries"]) != 12:
        raise SystemExit("必须各完成原 12 题")
    detail = []
    for left, right in zip(x["queries"], y["queries"]):
        if (left["id"], left["expected"]) != (right["id"], right["expected"]):
            raise SystemExit("题号或金标不一致")
        detail.append({"case": left["id"], "expected": left["expected"],
                       "baseline": left["hits"], "candidate": right["hits"]})
    results.append({"library": x["attempt"], "baseline": summary(x["queries"]), "candidate": summary(y["queries"]),
                    "baseline_legacy": summary(x["queries"], "legacy_hits"),
                    "candidate_legacy": summary(y["queries"], "legacy_hits"), "questions": detail})
print(json.dumps({"scope": "development pilot only; identical indexes within each pair",
                  "pairs": results}, ensure_ascii=False, indent=2))
