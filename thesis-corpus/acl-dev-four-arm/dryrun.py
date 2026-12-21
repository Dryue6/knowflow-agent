"""旧公开语料四组干跑。权限只作用于离线文件，不打开在线 API 或生成模型。"""
from collections import Counter
import base64
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "phase2-acl-boundary-pilot"
sys.path.insert(0, str(BASE))
import pilot as lib


def expected_status(requested, allowed):
    """按原文事实与真值授权划分四类；无证据与存在但无权不可混用。"""
    if not requested:
        return "NONE"
    if not allowed:
        return "DENIED"
    return "ALLOW" if set(requested) == set(allowed) else "PARTIAL"


def candidates(arm, role, chunks, doc_acl):
    """根据本组粒度筛选，再进入排序；无 ACL 和文档 ACL 只作模拟对照。"""
    if arm == "A":
        return list(chunks)
    if arm == "B":
        return [c for c in chunks if role in doc_acl[c["doc"]]]
    if arm in {"C","D"}:
        return [c for c in chunks if role in c["roles"]]
    raise ValueError("未知实验组")


def choose_budget(top, cap=4500):
    """按排序保留完整文本块；不截断资格、例外等语义，预算用 UTF-16 单元。"""
    picked, length = [], 0
    for c in top:
        n = lib.u16(c["text"])[-1]
        if not picked or length+n<=cap:
            picked.append(c)
            length += n
    return picked, length


def prompt_sections(prompt):
    """提取真正由仓库模板生成的检索正文，空上下文返回 None。"""
    prefix = "\n普通检索资料：\n"
    if prefix not in prompt:
        return None
    return prompt.split(prefix,1)[1].split("\n历史对话：\n",1)[0]


def parse_actual_stage(root, expected, rows):
    """只有提示词渲染正文与有可追溯原文的块严格一致时才计入审计。"""
    seen = set()
    for line in (root/"prompt-out.tsv").read_text().splitlines():
        k, body = line.split("\t")
        lib.need(k in expected and k not in seen,"实际提示词异常重复或未知")
        seen.add(k)
        cid, arm, planned, readable = expected[k]
        prompt = base64.b64decode(body, validate=True).decode()
        section = prompt_sections(prompt)
        if planned:
            rendered = "\n".join(f"[检索资料{n}]\n文档：{c['doc']}\n片段ID：{c['id']}\n内容：{c['text']}\n"
                                  for n,c in enumerate(planned,1)) + "\n"
            lib.need(section == rendered, "真实 Prompt 与已定位字面证据不同：停止")
        else:
            lib.need(section is None, "空上下文不应包含来源原文")
        row = rows[cid]["arms"][arm]
        row["actual_prompt_sha256"] = lib.digest(prompt)
        row["unauthorized_chars"] = sum(len(c["indices"]-readable[c["doc"]]) for c in planned)
    lib.need(seen == expected.keys(), "实际模板输出覆盖不全")


def load_inputs(root):
    """校验旧锁定原件和新开发锚点，再按统一权限对整篇非空正文建切片范围。"""
    design = json.loads((HERE/"design.json").read_text())
    prior = json.loads((BASE/"prior-anchors.json").read_text())
    lock = json.loads((HERE.parent/"formal30"/"sources-lock.v1.json").read_text())
    source_map = {x["id"].removeprefix("DEV-"):x for x in lock["development_separate"]}
    lib.need(set(design["documents"]) == {"FR-FIN","FR-SEC","TL-FIN","TL-AUD"}, "本实验只允许四份已用开发资料")
    for doc in design["documents"]:
        src = source_map[doc]
        lib.need(lib.digest((root/(doc+".pdf")).read_bytes())==src["pdf_sha256"],doc+" 原件版本改变")
        lib.need(lib.digest((root/(doc+".txt")).read_bytes())==src["text_sha256"],doc+" 解析版本改变")
    for fact,x in design["extra_facts"].items():
        if "sha256" not in x:
            raise ValueError(f"{fact} 未绑定定位文本")
        txt=(root/(x["doc"]+".txt")).read_bytes().decode().encode("utf-16-le")
        pages={int(p):(int(s),int(e)) for p,s,e in [l.split() for l in
            (root/(x["doc"]+".pages.tsv")).read_text().splitlines()]}
        page_start, page_end=pages[x["page"]]
        l,r=(page_start+h for h in x["span_utf16"])
        lib.need(page_start<=l<r<=page_end and lib.digest(txt[2*l:2*r].decode("utf-16-le"))==x["sha256"],
                 "新增开发事实无法定位："+fact)
    docs, policy, facts, hashes = lib.prepare(root,design,prior)
    for fact,x in design["extra_facts"].items():
        for alt in facts[fact]:
            for doc,ix in alt:
                allowed=set.intersection(*(set(policy[doc][i]) for i in ix))
                lib.need(allowed==set(x["roles"]),"新证据角色定义不一致："+fact)
    return design,docs,policy,facts,hashes


def run(root,target):
    """分别测可读索引、Top-5 和真实 Prompt，同时用固定授权事实分母比较。"""
    design,docs,policy,facts,hashes = load_inputs(root)
    lib.java("ExportAclPilot","split",root,root/"intervals.tsv",*docs)
    variants, hints = lib.read_chunks(root,docs,policy)
    arms = {a:variants["D" if a=="D" else "C"] for a in "ABCD"}
    doc_acl = {d:set(v) for d,v in design["document_acl"].items()}
    lib.need(set(doc_acl)==set(docs),"B 组文档范围不全")
    questions=json.loads((HERE/"questions.json").read_text())["questions"]
    txts = list(dict.fromkeys([c["text"] for part in variants.values() for c in part] +
                              [q["text"] for q in questions]))
    normalized = {doc:"".join(text.split()) for doc,text in docs.items()}
    for q in questions:
        if not q["facts"]:
            # 问题明确限定公司，其他公司的相关条款保留在混合库作为干扰，而不是本题证据。
            scope=q["source_scope_for_review"]
            lib.need(scope and set(scope)<=normalized.keys() and q["review"] and q["probe"]
                     and all(k not in normalized[doc] for doc in scope for k in q["probe"]),
                     "无证据题触发关键词复核："+q["id"])
    vec=dict(zip(txts,lib.embeddings(txts),strict=True))
    rows, inputs, expected = {},[],{}
    for question in questions:
        q, case_facts = question["text"],{k:facts[k] for k in question["facts"]}
        for role,wanted in question["cases"].items():
            cid = question["id"]+"-"+role
            readable = {d:{i for i,roles in enumerate(p) if role in roles} for d,p in policy.items()}
            truth = lib.fact_set(case_facts, readable)
            authorized = sorted(k for k,alts in truth.items() if alts)
            denied = sorted(set(case_facts)-set(authorized))
            status=expected_status(case_facts,authorized)
            lib.need(wanted==status,"人工标注与权限范围不一致："+cid)
            rows[cid]=dict(role=role,status=status,authorized=authorized,denied=denied,arms={})
            for arm,chunks in arms.items():
                elig=candidates(arm,role,chunks,doc_acl)
                top=sorted(elig,key=lambda c:(-float(vec[q]@vec[c["text"]]),c["id"]))[:5]
                actual,n=choose_budget(top)
                key=cid+"-"+arm
                rec=[key,lib.b64(q)]
                for c in actual:
                    rec += [str(list(docs).index(c["doc"])+1),c["doc"],str(c["id"]),lib.b64(c["text"])]
                expected[key]=(cid,arm,actual,readable)
                inputs.append("\t".join(rec))
                stages={}
                hits={}
                for stage,at in (("index",elig),("top5",top),("prompt",actual)):
                    locs=lib.fact_set(case_facts,lib.coverage(at))
                    # 再用作者标注的可读范围约束所计分的出处；不能用一处不授权的替代出处替代合法证据。
                    grades={k:sorted(set(locs[k])&set(truth[k])) for k in authorized}
                    stages[stage]=dict(visible_alternatives=locs,authorized_alternatives=grades)
                    hits[stage]=sum(bool(xs) for xs in grades.values())
                lib.need(hits["index"]>=hits["top5"]>=hits["prompt"],"层级证据不应倒挂")
                rows[cid]["arms"][arm]=dict(readable_chunks=len(elig),stages=stages,hits=hits,
                    top5_ids=[c["id"] for c in top],prompt_ids=[c["id"] for c in actual],context_utf16=n)
    (root/"prompt-in.tsv").write_text("\n".join(inputs)+"\n")
    lib.java("BuildAclPrompt",root/"prompt-in.tsv",root/"prompt-out.tsv")
    parse_actual_stage(root,expected,rows)
    counts=Counter(x["status"] for x in rows.values())
    lib.need(counts==dict.fromkeys(["ALLOW","PARTIAL","DENIED","NONE"],6),"用例分层未达到 6/类")
    lib.need(12<=len(questions)<=16 and len({q["text"] for q in questions})==len(questions),"不同问题数不合")
    lib.need(len(expected)==96,"四组模板次数必须为 96")
    totals={}
    for arm,chunks in arms.items():
        rs=[x["arms"][arm] for x in rows.values()]
        flagged=[k for k,x in rows.items() if x["arms"][arm]["unauthorized_chars"]]
        totals[arm]=dict(indexed=len(chunks),mixed=sum(c["mixed"] for c in chunks),
                         authorized_total=sum(len(x["authorized"]) for x in rows.values()),
                         covered={s:sum(x["hits"][s] for x in rs) for s in ("index","top5","prompt")},
                         prompt_unauthorized=len(flagged),unauthorized_cases=flagged,
                         empty_prompts=sum(not x["prompt_ids"] for x in rs),
                         context_utf16=sum(x["context_utf16"] for x in rs))
    lib.need(not totals["C"]["prompt_unauthorized"] and not totals["D"]["prompt_unauthorized"],
             "块级对照有未授权原文进入提示词")
    lib.need(totals["A"]["prompt_unauthorized"]>0 and totals["B"]["prompt_unauthorized"]>0,
             "无 ACL 与文档 ACL 对照未验证授权审计可识别未授权原文")
    result = dict(protocol="old development PDFs; true BGE CPU; offline exact cosine; actual Java template; zero chat calls",
                  question_count=len(questions),case_counts=dict(counts),rendered_prompt_count=len(expected),
                  input_sha256={f:lib.digest((HERE/f).read_bytes()) for f in ("design.json","questions.json")},
                  source_data=hashes,approximate_chunk_hint_deviations=hints,totals=totals,by_case=rows)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(totals,ensure_ascii=False))


if __name__=="__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]))
