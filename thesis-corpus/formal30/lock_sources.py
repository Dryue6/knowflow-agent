"""用机器校验已经人工挑选的公开来源；不生成测试题、权限标签或线上配置。"""
from collections import Counter
import json
from pathlib import Path
import sys

from screen import config, digest


def validate(root):
    """在正式来源锁定前，核对计数下限、公司隔离、页码和 70 个锚点的原文往返。"""
    result = json.loads((root/"acceptance.json").read_text())
    registry = {x["id"]:x for x in config()}
    assert len(registry)==len(result["results"]), "清单和验收结果不一致"
    chosen = [r for r in result["results"] if r["status"]=="source_accepted"]
    chosen_ids = {x["id"] for x in chosen}
    development = [r for r in result["results"] if r["status"]=="development_only"]
    assert len(development)==8 and len(chosen_ids)==len(chosen)>=30
    assert all(x["primary"] for x in chosen)
    companies = Counter(x["company"] for x in chosen)
    assert len(companies)>=15 and all(v<=2 for v in companies.values())
    assert not companies.keys() & {r["company"] for r in development}
    themes = Counter(x["theme"] for x in chosen)
    assert len(themes)==6 and all(v>=5 for v in themes.values())
    assert len({r["pdf_sha256"] for r in result["results"] if r["id"] in chosen_ids or r in development})==len(chosen)+len(development)
    assert not [p for p in result["document_similarity_alerts"]
                if p[0] in chosen_ids and (p[1] in chosen_ids or p[1].startswith("DEV-"))
                or p[1] in chosen_ids and p[0].startswith("DEV-")], "入选文件存在待解决的近重复"
    assert not result["reviewed_to_development_or_peer_clause_alerts"], "入选条款存在待解决的近重复"
    for x in chosen:
        i=x["id"]
        checked = registry[i]
        assert all(x[k]==checked[k] for k in ("url","source_date","title","company","theme"))
        assert x["empty_or_sparse_pages"]==[] and x["visible_company_in_first_three_pages"]
        art = x["evidence_locators"]
        assert len(art)>=2 and len({a["start"] for a in art})==len(art)
        orig=(root/(i+".pdf")).read_bytes()
        raw=(root/"parsed"/(i+".txt")).read_bytes()
        assert digest(orig)==x["pdf_sha256"] and digest(raw)==x["text_sha256"]
        full=raw.decode().encode("utf-16-le")
        pg=[list(map(int,t.split("\t"))) for t in (root/"parsed"/(i+".pages.tsv")).read_text().splitlines()]
        for a in art:
            l,r=a["start"],a["end"]
            assert 0<=l<r<=len(full)//2 and 1<=a["page"]<=a["through_page"]<=x["page_count"]
            assert pg[a["page"]-1][1]<=l<pg[a["page"]-1][2]
            assert pg[a["through_page"]-1][1]<r<=pg[a["through_page"]-1][2]
            assert digest(full[2*l:2*r].decode("utf-16-le"))==a["hash"]
    return {
        "status":"v1 source lock, no test cases or simulated ACL labels yet",
        "lock_date":"2026-12-21",
        "pdf_count":len(chosen), "company_count":len(companies),
        "themes":dict(sorted(themes.items())), "page_count":sum(r["page_count"] for r in chosen),
        "development_separate":[{k:r[k] for k in ("id","company","url","pdf_sha256","text_sha256")} for r in development],
        "sources":[{k:r[k] for k in ("id","company","title","theme","source_date","url","pdf_sha256","text_sha256",
                                    "page_count","evidence_locators","review_note")} for r in chosen]
    }


if __name__=="__main__":
    data=validate(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    print(data["pdf_count"],data["company_count"],data["page_count"],data["themes"])
