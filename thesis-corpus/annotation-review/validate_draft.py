"""核对私有试标包的文件、位置与预期状态。语义判定、人工复核不由脚本替代。"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROLES={"STAFF","FINANCE","COMPLIANCE","GUEST"}
EXPECTED={"ALLOW":5,"PARTIAL":5,"DENIED":4,"NONE":4}


def need(check, reason):
    """任何超出约定的范围或缺失状态都显式失败。"""
    if not check:
        raise ValueError(reason)


def digest(data):
    """比较已锁定原件、解析全文和证据片段的指纹。"""
    return hashlib.sha256(data).hexdigest()


def span_bytes(raw, lo, hi):
    """使用 UTF-16 半开区间，严格拒绝非法编码位置。"""
    need(isinstance(lo,int) and isinstance(hi,int) and 0<=lo<hi<=len(raw)//2,"无效 UTF-16 区间")
    seg=raw[2*lo:2*hi]
    seg.decode("utf-16-le")
    return seg


def classify(all_facts, allowed):
    """无原文与有原文无权限不合并，部分可答按每个子事实判断。"""
    if not all_facts:
        return "NONE"
    if not allowed:
        return "DENIED"
    return "ALLOW" if set(all_facts)==set(allowed) else "PARTIAL"


def verify_source(directory,key,registered,segments):
    """校验同版本 PDFBox 全文，且政策区间覆盖全文、不重叠、不跨半个字符。"""
    pdf=(directory/(key+".pdf")).read_bytes()
    text=(directory/(key+".txt")).read_bytes()
    need(digest(pdf)==registered["pdf_sha256"] and digest(text)==registered["text_sha256"],key+" 源版本不一致")
    raw=text.decode().encode("utf-16-le")
    pages={}
    upto=0
    for line in (directory/(key+".pages.tsv")).read_text().splitlines():
        page,lo,hi=map(int,line.split())
        need(page==len(pages)+1 and upto<=lo<=hi<=len(raw)//2,key+" 页范围异常")
        upto=hi
        pages[page]=(lo,hi)
    need(len(pages)==registered["page_count"] and upto==len(raw)//2,key+" 页数或末偏移改变")
    last=0
    for seg in segments:
        lo,hi=seg["u16"]
        need(lo==last and set(seg["roles"])<=ROLES and len(seg["roles"])==len(set(seg["roles"])),key+" 政策范围缺失或重叠")
        span_bytes(raw,lo,hi)
        last=hi
    need(last==len(raw)//2,key+" 政策未覆盖全文")
    return raw,pages,segments


def readers_for_span(seglist, lo, hi):
    """证据只在覆盖它的全部范围均允许时可读，不用权限并集。"""
    hits=[set(s["roles"]) for s in seglist if s["u16"][0]<hi and lo<s["u16"][1]]
    need(bool(hits),"证据落在没有政策的范围")
    return set.intersection(*hits)


def verify_packet(packet,parsed_dir,lock):
    """验真 6 份文档、12 道题和 18 个角色实例；输出仅含总量，不泄露金标。"""
    ref={r["id"]:r for r in lock["sources"]}
    docs=packet["documents"]
    need(len(docs)==6 and set(docs)<=ref.keys() and len({ref[k]["theme"] for k in docs})==6,"文档需覆盖六类正式来源")
    src={k:verify_source(parsed_dir,k,ref[k],v) for k,v in docs.items()}
    lines=packet["questions"]
    need(len(lines)==12 and len({x["id"] for x in lines})==12,"原始题数不对")
    need(len({r["text"] for r in lines})==12,"存在重复问法")
    status=Counter()
    locators=0
    authorizable_documents=set()
    comparisons=0
    for q in lines:
        scope=set(q["scope"])
        need(scope and scope<=src.keys(),q["id"]+" 原件范围无效")
        all_facts=set(q["facts"])
        allowed_by_fact={}
        if not all_facts:
            # 探针只作为人工全文核对辅助；同义同事实是否存在仍需人的判断。
            need(q["absence_reason"] and q["checked_probes"],q["id"]+" 缺少无出处说明")
            for k in scope:
                body="".join(src[k][0].decode("utf-16-le").split())
                need(all(p not in body for p in q["checked_probes"]),q["id"]+" 有探针被检到，须复核")
        for f,alts in q["facts"].items():
            need(bool(alts),q["id"]+" 缺少充分出处")
            merged=set()
            for necessary in alts:
                need(bool(necessary),"充分出处没有证据")
                right=set(ROLES)
                for a in necessary:
                    doc=a["doc"]
                    need(doc in scope,"出处越出问题范围")
                    raw,pages,segments=src[doc]
                    lo,hi=a["u16"]
                    pl,ph=pages[a["pages"][0]][0],pages[a["pages"][-1]][1]
                    need(pl<=lo<hi<=ph,"跨度不在声明页")
                    fact=span_bytes(raw,lo,hi).decode("utf-16-le").encode()
                    need(digest(fact)==a["span_sha256"],"证据指纹不匹配")
                    right &= readers_for_span(segments,lo,hi)
                    locators += 1
                merged |= right
            allowed_by_fact[f]=merged
        expected=q["roles"]
        need(bool(expected) and set(expected)<=ROLES,q["id"]+" 角色不合法")
        comparisons+=len(expected)==2
        for role,grade in expected.items():
            allow={f for f,r in allowed_by_fact.items() if role in r}
            need(grade==classify(all_facts,allow),q["id"]+" 的预期状态与权限冲突")
            if allow:
                authorizable_documents |= scope
            status[grade]+=1
    need(status==EXPECTED and comparisons==6 and authorizable_documents==set(docs),"未覆盖计划的数量或文档")
    return {"documents":len(docs),"questions":len(lines),"cases":sum(status.values()),"pairs":comparisons,
            "states":dict(sorted(status.items())),"locator_checks":locators,
            "stage":"机械核验通过，语义和权限模拟仍待真人复核；没有执行问答或正式实验"}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet",type=Path,help="私有标注包，不应提交")
    parser.add_argument("parsed",type=Path,help="隔离目录中的 PDF 与项目解析结果")
    cfg=parser.parse_args()
    data=json.loads(cfg.packet.read_text())
    lock=json.loads((HERE.parent/"formal30"/"sources-lock.v1.json").read_text())
    print(json.dumps(verify_packet(data,cfg.parsed,lock),ensure_ascii=False,indent=2))
