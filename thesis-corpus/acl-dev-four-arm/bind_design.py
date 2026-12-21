"""把少量人工选定的旧制度条款绑定到解析原文；不是从模型输出反推金标。"""
import json
from pathlib import Path
import sys

from dryrun import lib, BASE

PUBLIC=["STAFF","FINANCE","COMPLIANCE"]
FIN=["FINANCE","COMPLIANCE"]
AUD=["COMPLIANCE"]


def bind(root,target):
    """在确切 PDF 页内锁定起止线索，记录 UTF-16 坐标与可重新校验的指纹。"""
    design=json.loads((BASE/"design.json").read_text())
    design.pop("cases")
    design["status"]="旧开发样本、非真实公司阅读权限；四组已预声明"
    design["documents"]["TL-FIN"]={
        "default":FIN,
        "ranges":[{"from":[11,"第四十一条"],"until":[11,"第四十五条"],"roles":PUBLIC}],
    }
    design["documents"]["TL-AUD"]={"default":AUD,"ranges":[]}
    design["document_acl"]={"FR-FIN":PUBLIC,"FR-SEC":PUBLIC,"TL-FIN":PUBLIC,"TL-AUD":AUD}
    definitions={
      "F3_LOST": ("FR-FIN",13,"原始票据丢失","不予报销。",PUBLIC),
      "F4_STAPLE": ("FR-FIN",12,"报销单的粘贴应使用胶水","回形针。",PUBLIC),
      "TL-TRAVEL-DEADLINE": ("TL-FIN",11,"出差归来应按规定填写","到财务部办理报销手续。",PUBLIC),
      "TL-OFFICE-DOCS": ("TL-FIN",11,"办公用品的报销","采购清单等。",PUBLIC),
      "TL-TRAIN-DOCS": ("TL-FIN",11,"会务费、培训费的报销","签到册等。",PUBLIC),
      "TL-COST-REFUSE": ("TL-FIN",10,"核算人员在复核支付相关价款时","有权拒绝支付。",FIN),
      "TL-INVOICE-SEPARATION": ("TL-FIN",13,"发票保管和开具","人员不得为同一人。",FIN),
      "TL-AUD-KEEP": ("TL-AUD",6,"内部审计报告、工作底稿","年。",AUD),
      "TL-AUD-APPEAL": ("TL-AUD",6,"被审计单位对处理决定如有异议","提出书面申诉，",AUD),
      "TL-AUD-LEAD": ("TL-AUD",2,"审计监察中心设专职负责人","董事会任免。",AUD),
    }
    facts={}
    for label,(doc,p,head,tail,roles) in definitions.items():
        docbytes=(root/(doc+".txt")).read_bytes().decode().encode("utf-16-le")
        pages={int(x):(int(y),int(z)) for x,y,z in [s.split() for s in (root/(doc+".pages.tsv")).read_text().splitlines()]}
        a,b=pages[p]
        raw=docbytes[2*a:2*b].decode("utf-16-le")
        assembled,positions=lib.canonical(raw)
        needle,_=lib.canonical(head)
        end,_=lib.canonical(tail)
        lib.need(assembled.count(needle)==1,f"{label} 起句在指定页内不唯一")
        start=assembled.index(needle)
        after=assembled.find(end,start+len(needle))
        lib.need(after>=0 and after-start<180,"锚点跨页或末尾不合理："+label)
        s,t=positions[start],positions[after+len(end)-1]+1
        frag=raw[s:t]
        facts[label]=dict(doc=doc,page=p,span_utf16=[lib.u16(raw)[s],lib.u16(raw)[t]],
                          sha256=lib.digest(frag),roles=roles)
    design["extra_facts"]=facts
    target.write_text(json.dumps(design,ensure_ascii=False,indent=2)+"\n")


if __name__=="__main__":
    bind(Path(sys.argv[1]),Path(sys.argv[2]))
