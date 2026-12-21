"""公开原件初筛。默认不发布 PDF、解析全文或条款正文；哈希与坐标可复验。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import unicodedata
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
DEVELOPMENT = HERE.parent / "sources.json"
KEYWORDS = {
    "travel": "报销 差旅 出差 交通费 伙食 备用金 借款 票据 补助 出差申请 发票",
    "procurement": "采购 供方 供应商 招标 比价 验收 请购 询价 合同 采购付款",
    "audit": "审计 审计报告 审计档案 审计证据 审计人员 整改 查阅 内审 审计计划 立卷 回避",
    "disclosure": "披露 报送 保密 报告 审核 审批 知情人 缓披露 豁免 登记 对外",
    "funds": "资金 担保 预算 对账 付款 现金 账户 支付 审批 审核 反担保 盘点",
    "records": "印章 用印 档案 借阅 归档 销毁 登记 台账 保管 审批",
}
CLAUSE = re.compile(r"(?m)^\s{0,8}第[ \u3000]*[〇零一二三四五六七八九十百千0-9\s]{1,12}[ \u3000]*条[ \u3000]*")
CJK = re.compile(r"[\u3400-\u9fff]")
PRIMARY = {"static.cninfo.com.cn", "disc.static.szse.cn", "static.sse.com.cn",
           "www.crrcgc.cc", "www.cnbm.com.cn", "www.cninfo.com.cn"}


def digest(x):
    """对源文件、解析版本对应文字与锚点分别保留 SHA-256。"""
    return hashlib.sha256(x if isinstance(x, bytes) else x.encode()).hexdigest()


def width(s):
    """以 Java String 的 UTF-16 单元回填 PDFBox 全文定位。"""
    return len(s.encode("utf-16-le")) // 2


def plain(s):
    """去除版式空白与标点供重复检测，保留原文锚点计算的原始字符串。"""
    return "".join(ch for ch in unicodedata.normalize("NFKC", s) if ch.isalnum())


def grams(s, n=5):
    """使用字元片段集合做政策模板预警，不替代人工语义复核。"""
    return {s[i:i+n] for i in range(len(s) - n + 1)}


def jaccard(a, b):
    """两个政策片段集合的相似程度；线上排名未使用此分数。"""
    both = len(a & b)
    return both / (len(a) + len(b) - both) if both else 0.0


def config():
    """构造公开来源清单；历史开发原件仅作解析及近重复的对照。"""
    out = []
    for row in csv.DictReader((HERE/"inventory.tsv").open(), delimiter="|"):
        if not re.fullmatch(r"P[0-9]{2,4}",row["id"]) or any(x["id"]==row["id"] for x in out):
            raise ValueError("候选 ID 不合法或重复")
        u = row.pop("locator")
        u = u if u.startswith("https://") else f"https://static.cninfo.com.cn/finalpage/{u}.PDF"
        out.append(dict(url=u, primary=urlsplit(u).hostname in PRIMARY, **row))
    for row in json.loads(DEVELOPMENT.read_text()):
        out.append(dict(id="DEV-"+row["id"], url=row["url"], company=row["company"],
                        title=row["title"], source_date=row["disclosed_on"], primary=True,
                        theme="development", page_hint="0", screening_focus=row["use"]))
    return out


def acquire(work, row):
    """只拉取登记的公开原件，可复用已下载原件；失败仍写入审核台账。"""
    target = work / (row["id"] + ".pdf")
    marker = target.with_suffix(".url")
    if not target.exists() or not marker.exists() or marker.read_text() != row["url"]:
        proc = subprocess.run(["curl","-fLsS","--retry","1","--max-time","36","--max-filesize",
                               "25000000",row["url"],"-o",str(target.with_suffix(".part"))],
                              capture_output=True)
        if proc.returncode:
            return row["id"], "download_failed", None
        target.with_suffix(".part").replace(target)
        marker.write_text(row["url"])
    raw = target.read_bytes()
    if not raw.startswith(b"%PDF-"):
        return row["id"], "non_pdf", None
    return row["id"], "ok", [str(target), digest(raw), len(raw)]


def topics(text, typ):
    """按主题关键词标记便于人工看的候选条款，不产生正式题或金标。"""
    return sum(k in text for k in KEYWORDS.get(typ, "").split())


def load_review():
    """复核表给出两个以上不同自然条款和结论；未查阅文件不自动入围。"""
    p = HERE/"reviews.tsv"
    return {r["id"]:r for r in csv.DictReader(p.open(), delimiter="|")} if p.exists() else {}


def main():
    """批量校验源、全文坐标、相似度与人工确认过的条款，再出状态清单。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    rows = config()
    with ThreadPoolExecutor(max_workers=8) as pool:
        fetched = {key: (status, val) for key, status, val in pool.map(lambda r: acquire(work, r), rows)}
    parse_dir = work/"parsed"
    parse_dir.mkdir(exist_ok=True)
    table = work/"parse-input.tsv"
    # 命中缓存需要原件版本与整个解析环境一致；默认重新解析。
    parser_stamp = digest((HERE/"ParseCorpusBatch.java").read_bytes() +
                          (HERE.parent/"phase2-acl-boundary-pilot/ExportAclPilot.java").read_bytes() +
                          Path("document-service/src/main/java/com/example/knowledgeagent/document/parser/impl/PdfDocumentParser.java").read_bytes() +
                          b"PDFBox 3.0.3 / OCR off")
    to_parse = {}
    for i,(s,v) in fetched.items():
        if s != "ok": continue
        meta = parse_dir/(i+".input-sha")
        sig = v[1]+"/"+parser_stamp
        if args.cached and (parse_dir/(i+".txt")).exists() and (parse_dir/(i+".pages.tsv")).exists() and meta.exists() and meta.read_text()==sig:
            continue
        for suffix in [".txt",".pages.tsv",".input-sha"]:
            (parse_dir/(i+suffix)).unlink(missing_ok=True)
        to_parse[i] = (v[0],sig)
    table.write_text("".join(f"{i}\t{value[0]}\n" for i,value in to_parse.items()))
    if table.stat().st_size:
        subprocess.run([os.environ.get("JAVA","java"),"-cp",os.environ["PARSER_CP"],"ParseCorpusBatch",
                        str(parse_dir),str(table)],check=True)
        for line in (parse_dir/"parse-status.tsv").read_text().splitlines():
            i,status = line.split("\t",1)
            if status=="OK":
                (parse_dir/(i+".input-sha")).write_text(to_parse[i][1])
            else:
                for suffix in [".txt",".pages.tsv"]:
                    (parse_dir/(i+suffix)).unlink(missing_ok=True)
    body, articles, screens, found = {}, {}, {}, {}
    review = load_review()
    for row in rows:
        i = row["id"]
        s, v = fetched[i]
        record = dict(row, download_status=s)
        if s == "ok":
            record.update(pdf_sha256=v[1], bytes=v[2])
        raw_path = parse_dir/(i+".txt")
        absent = not raw_path.exists() or not (parse_dir/(i+".pages.tsv")).exists()
        if s != "ok" or absent:
            record["status"] = s if s != "ok" else "parse_failed"
            screens[i] = record
            continue
        raw = raw_path.read_bytes().decode()
        assert "\r" not in raw and "\u0000" not in raw, i
        raw16 = raw.encode("utf-16-le")
        pages = []
        for page, left, right in [map(int,r.split("\t")) for r in (parse_dir/(i+".pages.tsv")).read_text().splitlines()]:
            p = raw16[2*left:2*right].decode("utf-16-le")
            pages.append((page,left,right,p))
        if not pages or any(not 0 <= x <= y <= len(raw16)//2 for p,x,y,t in pages):
            raise ValueError("无效页坐标")
        if any(width(t)!=r-l for pg,l,r,t in pages):
            raise ValueError("页坐标与解析器不匹配")
        names = plain("".join(t for pg,l,r,t in pages[:3]))
        count = len(CJK.findall(raw))
        record.update(page_count=len(pages), chinese_chars=count, text_sha256=digest(raw),
                      empty_or_sparse_pages=[p for p,l,r,t in pages if len(CJK.findall(t))<15],
                      visible_company_in_first_three_pages=plain(row["company"]) in names)
        body[i] = grams(plain(raw))
        spans = []
        starts = list(CLAUSE.finditer(raw))
        for ordinal, m in enumerate(starts, 1):
            end = starts[ordinal].start() if ordinal < len(starts) else len(raw)
            v = raw[m.start():end].strip()
            if len(plain(v)) < 28 or len(plain(v)) > 3800: continue
            start = m.start() + len(raw[m.start():end]) - len(raw[m.start():end].lstrip())
            l, r = width(raw[:start]), width(raw[:start+len(v)])
            page = [p for p,f,t,_ in pages if f <= l < t]
            tail = [p for p,f,t,_ in pages if f <= r-1 < t]
            if not page or not tail: continue
            spans.append(dict(number=ordinal, title=plain(m.group(0)), start=l, end=r, text=v,
                              page=page[0],through_page=tail[0], hash=digest(v), score=topics(v,row["theme"])))
        articles[i] = spans
        found[i] = [(x["number"],x["title"],x["page"],x["score"],re.sub(r"\s+"," ",x["text"])[:180])
                    for x in spans]
        record["recognized_articles"] = len(spans)
        record["status"] = "development_only" if i.startswith("DEV-") else (
                           "no_readable_text" if count<500 else (
                           "reserve_source_mirror" if not row["primary"] else "parsed_needs_content_review"))
        screens[i] = record

    pairs = []
    ids = sorted(body)
    for k,i in enumerate(ids):
        for j in ids[k+1:]:
            a,b = screens[i],screens[j]
            if a["pdf_sha256"] == b["pdf_sha256"]:
                pairs.append([i,j,1.0,"pdf_exact"])
                continue
            s = jaccard(body[i], body[j])
            if s >= .40:
                pairs.append([i,j,round(s,3),"document_5gram"])
    chosen = {}
    for i,r in review.items():
        a = screens[i]
        a["review_note"] = r["review_note"]
        if r["decision"] != "admit":
            if a["status"] in {"parsed_needs_content_review","reserve_source_mirror"}:
                a["status"] = r["decision"]
            continue
        if a["status"] != "parsed_needs_content_review":
            raise ValueError(f"{i}: 先通过来源与解析门槛")
        if not a["visible_company_in_first_three_pages"] and "封面已复核" not in r["review_note"]:
            raise ValueError(f"{i}: 公司别名须经明示核对")
        ordinals = set(map(int,r["clause_ordinals"].split(",")))
        items = [x for x in articles[i] if x["number"] in ordinals]
        if len(ordinals)<2 or len(items)!=len(ordinals) or any(x["score"]<1 for x in items):
            raise ValueError(f"{i}: 缺少两个独立且同主题的可定位条款")
        a["status"] = "source_accepted"
        a["evidence_locators"] = [{k:v for k,v in x.items() if k not in {"text","score"}}
                                  for x in items]
        chosen[i] = items
    clause_pairs = []
    # 入选条款与旧开发条款及彼此做比对；同文档内部重复金标应在正式标注阶段复核。
    test_ids = sorted(set(chosen) | {i for i in articles if i.startswith("DEV-")})
    sets = {i:[(x,grams(plain(x["text"]))) for x in (chosen[i] if i in chosen else articles[i])]
            for i in test_ids}
    for n,i in enumerate(test_ids):
        for j in test_ids[n+1:]:
            if i.startswith("DEV-") and j.startswith("DEV-"): continue
            for x,a in sets[i]:
                for y,b in sets[j]:
                    if len(a)<50 or len(b)<50 or min(len(a),len(b))*1.5<max(len(a),len(b)): continue
                    s = jaccard(a,b)
                    if s>=.58: clause_pairs.append([i,x["number"],j,y["number"],round(s,3)])
    (work/"outline-private.json").write_text(json.dumps(found,ensure_ascii=False))
    result = dict(parser="KnowFlowAgent PdfDocumentParser, PDFBox 3.0.3, OCR off",
                  results=list(screens.values()), document_similarity_alerts=pairs,
                  reviewed_to_development_or_peer_clause_alerts=clause_pairs,
                  counts=dict(Counter(row["status"] for row in screens.values())))
    (work/"acceptance.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(result["counts"],ensure_ascii=False))
    print("document alerts:", pairs, "; clause alerts:", clause_pairs)


if __name__=="__main__":
    main()
