#!/usr/bin/env python3
"""Measure the pinned UI against one already running, loopback-only backend."""
import argparse
import asyncio
from pathlib import Path
import json
import re
from statistics import median
from time import monotonic
from urllib.parse import urlparse

from playwright.async_api import async_playwright

MEASURE = r"""(() => {
 const original = window.fetch.bind(window);
 const result = (window.aclBrowserPerf = {});
 function rendered() {
   if (!result.start || result.dom_ms !== undefined) return;
   const nodes=[...document.querySelectorAll(".marble-bg .markdown-body")];
   const el=nodes[nodes.length-1], s=el?.innerText?.trim();
   if (s && s !== "正在生成回答..." && el.getClientRects().length)
     result.dom_ms=performance.now()-result.start;
 }
 new MutationObserver(rendered).observe(document, {childList:true,characterData:true,subtree:true});
 window.fetch = async (...args) => {
   const url=String(args[0]?.url??args[0]);
   if (!/\/messages\/stream(?:\?|$)/.test(url)) return original(...args);
   result.start=performance.now();
   result.events={};
   const res=await original(...args);
   result.http=res.status;
   result.headers_ms=performance.now()-result.start;
   result.sse=(res.headers.get("content-type")??"").includes("text/event-stream");
   const reader=res.clone().body?.getReader();
   const decoder=new TextDecoder();
   function onFrame(frame) {
     const event=frame.split(/\r?\n/).find(l=>l.startsWith("event:"))?.slice(6).trim()??"message";
     const raw=frame.split(/\r?\n/).filter(l=>l.startsWith("data:")).map(l=>l.slice(5).replace(/^ /,"")).join("\n");
     if (!raw && !frame.includes("event:")) return;
     result.events[event]=(result.events[event]??0)+1;
     if (event==="message" && result.first_text_ms===undefined) {
       let payload=raw;
       try { const d=JSON.parse(raw); if(typeof d==="string") payload=d; } catch (_) {}
       if(payload.trim()) result.first_text_ms=performance.now()-result.start;
     }
     if(event==="end") result.end_event_ms=performance.now()-result.start;
   }
   if (reader) (async () => {
     let buf="";
     for (;;) {
       const {value,done}=await reader.read();
       buf+=decoder.decode(value,{stream:!done});
       const parts=buf.split(/\r?\n\r?\n/);
       buf=parts.pop()??"";
       parts.forEach(onFrame);
       if(done){if(buf.trim()) onFrame(buf);break;}
     }
     result.eof_ms=performance.now()-result.start;
   })().catch(e=>{result.stream_error=e.name;});
   return res;
 };
})();"""

def assert_loopback(url):
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.username:
        raise ValueError("Only isolated 127.0.0.1 frontend is accepted")

async def shot(context, cfg, kb, question, url, timeout, trial):
    page = await context.new_page()
    started = monotonic()
    try:
        await page.add_init_script(MEASURE)
        await page.route("https://**/*",lambda route: route.abort())
        await page.goto(url+"/login",wait_until="domcontentloaded",timeout=30_000)
        await page.get_by_placeholder("用户名").fill(cfg["username"])
        await page.get_by_placeholder("密码").fill(cfg["password"])
        async with page.expect_response(lambda x:x.url.endswith("/api/auth/login")
                                                     and x.request.method=="POST") as login:
            await page.get_by_role("button",name="登录",exact=True).click()
        auth=await login.value
        if auth.status!=200 or (await auth.json()).get("code")!="0":
            return dict(status="login_rejected",trial=trial,case=question["id"],http=auth.status)
        await page.wait_for_url("**/kb",timeout=25_000,wait_until="domcontentloaded")
        await page.goto(url+"/chat",wait_until="domcontentloaded",timeout=30_000)
        await page.locator("select").first.select_option(str(kb),timeout=25_000)
        async with page.expect_response(lambda x:x.url.endswith("/api/chat/sessions")
                                                     and x.request.method=="POST") as created:
            await page.get_by_title("新建会话").click()
        session=await created.value
        if session.status!=200 or (await session.json()).get("code")!="0":
            return dict(status="session_rejected",trial=trial,case=question["id"],http=session.status)
        await page.get_by_placeholder("请输入问题或指令").fill(question["text"])
        started=monotonic()
        await page.get_by_title("发送",exact=True).click()
        await page.wait_for_function("window.aclBrowserPerf?.eof_ms !== undefined || window.aclBrowserPerf?.stream_error !== undefined",
                                     timeout=timeout*1000)
        result=await page.evaluate("window.aclBrowserPerf")
        if result.get("first_text_ms") is not None:
            try:
                await page.wait_for_function("window.aclBrowserPerf?.dom_ms !== undefined",timeout=5000)
            except Exception:
                pass
        result=await page.evaluate("window.aclBrowserPerf")
        response_ok=result.get("http")==200 and result.get("sse") and not result.get("stream_error")
        es=result.get("events",{})
        success=bool(response_ok and es.get("assistantMessageId") and es.get("citations") and not es.get("error") and result.get("first_text_ms") is not None
                     and result.get("dom_ms") is not None)
        return dict(status="ok" if success else "stream_failed", trial=trial,case=question["id"],
                    http=result.get("http"),sse=result.get("sse"),events=es,
                    **{k:round(result[k],2) for k in ("headers_ms","first_text_ms","dom_ms","end_event_ms","eof_ms")
                       if isinstance(result.get(k),(int,float))})
    except Exception as ex:
        try:
            partial=await page.evaluate("window.aclBrowserPerf??{}")
            partial={k:partial.get(k) for k in ("http","sse","events","headers_ms","first_text_ms","dom_ms","end_event_ms")}
        except Exception:
            partial={}
        return dict(status="timeout" if type(ex).__name__=="TimeoutError" else "error",
                    trial=trial,case=question["id"],error_kind=type(ex).__name__,
                    elapsed_since_phase_start_ms=round((monotonic()-started)*1000),partial=partial)
    finally:
        await page.close()

async def main(args):
    assert_loopback(args.url)
    config=json.loads(args.context.read_text())
    credentials=config.get("credentials",config)
    kb=config["kb"]
    if isinstance(kb,list): kb=kb[0]
    qdoc=json.loads(args.questions.read_text())
    qs=[q for q in qdoc["questions"] if q["id"] in set(args.cases.split(","))]
    if len(qs)!=len(set(args.cases.split(","))): raise ValueError("Unrecognized question id")
    out={"frontend_url":"loopback","questions":[q["id"] for q in qs],"results":[]}
    async with async_playwright() as p:
        opts=["--disable-dev-shm-usage","--disable-gpu","--disable-crash-reporter","--no-zygote","--single-process"]
        b=await p.chromium.launch(executable_path=args.chrome,args=opts)
        context=await b.new_context(viewport={"width":1280,"height":840})
        try:
            for conc in (int(x) for x in args.concurrency.split(",")):
                sem=asyncio.Semaphore(conc)
                async def run(i):
                    async with sem: return await shot(context,credentials,kb,qs[i%len(qs)],args.url,args.timeout,i+1)
                begin=monotonic()
                rows=await asyncio.gather(*(run(i) for i in range(args.n)))
                successful=[x for x in rows if x["status"]=="ok"]
                stats={k:round(median(x[k] for x in successful if k in x),2)
                       for k in ("headers_ms","first_text_ms","dom_ms","end_event_ms","eof_ms")
                       if any(k in x for x in successful)}
                summary=dict(concurrency=conc,n=len(rows),ok=len(successful),wall_seconds=round(monotonic()-begin,3),
                             medians_ms=stats,rows=rows)
                out["results"].append(summary)
                args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
                print(json.dumps({k:v for k,v in summary.items() if k!="rows"},ensure_ascii=False),flush=True)
                if len(successful)!=len(rows): break
        finally:
            await b.close()

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--context",type=Path,required=True)
    p.add_argument("--questions",type=Path,required=True)
    p.add_argument("--chrome",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--url",default="http://127.0.0.1:3000")
    p.add_argument("--cases",default="M01,M02,N01")
    p.add_argument("--timeout",type=int,default=220)
    p.add_argument("--n",type=int,default=12)
    p.add_argument("--concurrency",default="1,3")
    asyncio.run(main(p.parse_args()))
