"""仅对本机隔离 KnowFlowAgent 发普通请求；不留回答、凭据或库／会话 ID。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import secrets
import socket
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"phase1"))
from verify_baseline import Client

SUITE = {"C01":"single","C02":"single","M01":"multi","M03":"multi","N01":"no_source","N02":"no_source"}
EXPECTED = ("FR-FIN","FR-SEC","TL-FIN","TL-AUD")


class NoRedirect(HTTPRedirectHandler):
    """拒绝跨地址重定向，防止压测请求到达隔离环境之外。"""
    def redirect_request(self, request, file, code, message, headers, redirect):
        return None


def require_loopback(url):
    """只允许裸 HTTP 环回地址且不带路径、凭据或查询。"""
    p=urlsplit(url)
    if p.scheme!="http" or p.hostname!="127.0.0.1" or p.username or p.password or p.path not in ("","/") or p.query or p.fragment:
        raise ValueError("必须是本机隔离 HTTP 环回实例")
    return url.rstrip("/")


def open_request(api,path,data,token,deadline,stream=False):
    """每次独立 HTTP 连接，关闭环境代理；token 仅用于当前临时账户。"""
    client=build_opener(ProxyHandler({}), NoRedirect())
    req=Request(api+path,data=json.dumps(data,ensure_ascii=False).encode(),headers={
        "Content-Type":"application/json","Accept":"text/event-stream" if stream else "application/json",
        "Authorization":"Bearer "+token})
    return client.open(req,timeout=deadline)


def unwrap(resp):
    """HTTP 200 不是业务成功；必须读取返回码。"""
    body=json.load(resp)
    if str(body.get("code"))!="0":
        code=str(body.get("code","invalid"))
        raise ValueError("business_"+(code if code.isdigit() else "invalid"))
    return body["data"]


def visible(data):
    """排除空白、消息身份和 JSON 壳；仅计普通答案文字事件。"""
    if not data.strip():
        return False
    try:
        obj=json.loads(data)
    except json.JSONDecodeError:
        return bool(data.strip())
    if isinstance(obj,str):
        return bool(obj.strip())
    if isinstance(obj,(int,float)):
        return True
    return isinstance(obj,dict) and any(isinstance(obj.get(k),str) and obj[k].strip() for k in ("delta","content","text"))


def iter_events(resp):
    """依 SSE 帧边界读流，处理多行 data；附带客户端观察时间。"""
    event, data=None,[]
    while True:
        b=resp.readline()
        if not b:
            break
        line=b.decode("utf-8","strict").rstrip("\r\n")
        if not line:
            if event is not None or data: yield event or "message","\n".join(data),time.monotonic()
            event,data=None,[]
        elif line.startswith("event:"):
            event=line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
    if event is not None or data: yield event or "message","\n".join(data),time.monotonic()


def record(api, token, kb, mode, q, seq, deadline):
    """单次测量从发出目标调用计时，创建会话另计；不把答案内容写入报告。"""
    out={"seq":seq,"query_id":q["id"],"category":SUITE[q["id"]],"status":"error"}
    start=time.monotonic()
    first=None
    try:
        if mode=="search":
            with open_request(api,"/api/rag/search",{"knowledgeBaseId":kb,"query":q["text"],"topK":5},token,deadline) as r:
                out["http"]=r.status
                payload=unwrap(r)
                out["hits"]=len(payload.get("chunks",[]))
                out["status"]="ok"
        else:
            with open_request(api,"/api/chat/sessions",{"knowledgeBaseId":kb,"title":"研发压测试次"},token,deadline) as r:
                sess=unwrap(r)["id"]
            out["session_create_ms"]=round((time.monotonic()-start)*1000,2)
            start=time.monotonic()
            with open_request(api,f"/api/chat/sessions/{sess}/messages/stream",{"content":q["text"]},token,deadline,stream=True) as r:
                out["http"]=r.status
                out["response_headers_ms"]=round((time.monotonic()-start)*1000,2)
                if "text/event-stream" not in r.headers.get("Content-Type",""):
                    raise ValueError("non_stream")
                got=set()
                fragments=0
                for event,data,now in iter_events(r):
                    got.add(event)
                    if now-start>deadline:
                        raise TimeoutError("deadline")
                    if event=="message" and visible(data):
                        if first is None: first=now
                        fragments+=1
                out["message_events"]=fragments
                out["terminal_markers"]=sorted(got & {"assistantMessageId","citations","end","error"})
                if "error" in got or first is None or not {"assistantMessageId","citations"}<=got:
                    raise ValueError("stream_incomplete")
                out["status"]="ok"
    except HTTPError as e:
        out.update(error="http",http=e.code)
    except (TimeoutError,socket.timeout):
        out["error"]="timeout"
    except URLError as e:
        out["error"]="timeout" if isinstance(e.reason,TimeoutError) else "transport"
    except ValueError as e:
        label=str(e)
        out["error"]=label if label in {"stream_incomplete","non_stream"} or label.startswith("business_") else "response_invalid"
    except Exception as e:
        out["error"]=type(e).__name__
    out["elapsed_ms"]=round((time.monotonic()-start)*1000,2)
    if first is not None:
        out["first_text_ms"]=round((first-start)*1000,2)
    return out


def stats(numbers,allow_p95):
    """报告成功请求的中位数，样本少于 40 时不列 P95。"""
    xs=sorted(numbers)
    if not xs:return None
    mid=len(xs)//2
    return dict(p50=xs[mid] if len(xs)%2 else round((xs[mid-1]+xs[mid])/2,2),
                p95=xs[math.ceil(.95*len(xs))-1] if allow_p95 and len(xs)>=40 else None,
                low=xs[0],high=xs[-1],n=len(xs))


def one_stage(api,t,kb,mode,qs,concurrency,planned,deadline):
    """逐批升压，至少一批异常率明显偏高后停止同档和后续更高并发。"""
    time0=time.monotonic()
    out=[]
    block=min(60, max(6,2*concurrency))
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        for j in range(0,planned,block):
            ii=range(j,min(j+block,planned))
            group=list(ex.map(lambda i: record(api,t,kb,mode,qs[i%len(qs)],i+1,deadline),ii))
            out.extend(group)
            if sum(r["status"]!="ok" for r in group)/len(group)>.10:
                break
    seconds=time.monotonic()-time0
    ok=[x for x in out if x["status"]=="ok"]
    errors=Counter(x.get("error","unknown") for x in out if x["status"]!="ok")
    return dict(concurrency=concurrency,planned=planned,sent=len(out),success=len(ok),errors=dict(errors),
                pass_gate=len(out)==planned and not errors, elapsed_wall_s=round(seconds,3),
                ok_per_s=round(len(ok)/max(seconds,.001),3),duration_ms=stats([x["elapsed_ms"] for x in ok],mode=="search"),
                first_text_ms=stats([x["first_text_ms"] for x in ok if "first_text_ms" in x],False),
                cases=out)


def seed(api,pdf_dir):
    """用真实网关导入四份旧 PDF，先按预先发布的哈希确认，等待本轮新索引。"""
    lock=json.loads((HERE.parent/"formal30"/"sources-lock.v1.json").read_text())
    hashes={r["id"].removeprefix("DEV-"):r["pdf_sha256"] for r in lock["development_separate"]}
    c=Client(api)
    creds={"username":"kfbench-"+secrets.token_hex(5),"password":secrets.token_urlsafe(18)}
    c.request("/api/auth/register",{**creds,"displayName":"Cloud baseline"})
    c.token=c.request("/api/auth/login",creds)["token"]
    kb=c.request("/api/knowledge-bases",{"name":"旧制度性能基线","description":"仅四份已用于开发的公开PDF"})["id"]
    counts={}
    for doc in EXPECTED:
        path=pdf_dir/(doc+".pdf")
        assert hashlib.sha256(path.read_bytes()).hexdigest()==hashes[doc],doc+" 原件版本不对"
        did=c.upload(kb,path)["documentId"]
        indexed=c.until_indexed(did)
        assert str(indexed["knowledgeBaseId"])==str(kb)
        counts[doc]=indexed["chunkCount"]
        print("indexed",doc,counts[doc],flush=True)
    return c.token,kb,counts,creds


def main():
    """输出逐个请求的脱敏观测；启动失败与没测从状态字段明确区分。"""
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api",default="http://127.0.0.1:8080")
    p.add_argument("--pdf",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--private-browser",type=Path)
    p.add_argument("--search-only",action="store_true")
    a=p.parse_args()
    api=require_loopback(a.api)
    fixture={x["id"]:x for x in json.loads((HERE.parent/"acl-dev-four-arm"/"questions.json").read_text())["questions"]}
    qs=[fixture[k] for k in SUITE]
    token,kb,counts,creds=seed(api,a.pdf)
    if a.private_browser:
        a.private_browser.write_text(json.dumps({"credentials":creds,"kb":kb}))
        a.private_browser.chmod(0o600)
    data={"corpus_counts":counts,"queries":list(SUITE),"transport":"loopback gateway API",
          "search":[],"sse":[],"cold_note":"首条业务调用；模型/JVM和索引此前已装载，不是冷启动"}
    save=lambda: a.out.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    for mode,levels,n,limit in (("search",[1,5,10],60,45),("sse",[1,3],12,135)):
        data[mode+"_first_call"]=record(api,token,kb,mode,qs[0],0,limit) if mode=="search" or not a.search_only else None
        save()
        if mode=="sse" and a.search_only:
            continue
        for c in levels:
            r=one_stage(api,token,kb,mode,qs,c,n,limit)
            data[mode].append(r)
            save()
            print(mode,{k:v for k,v in r.items() if k!="cases"},flush=True)
            if not r["pass_gate"]:
                break


if __name__=="__main__":
    main()
