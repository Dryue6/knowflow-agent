#!/usr/bin/env python3
"""用固定的真实前端为每题新建独立浏览器和会话；仅在隔离环境保留原始私有结果。"""
import argparse
import json
from pathlib import Path
import re
from time import monotonic

from playwright.sync_api import sync_playwright
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"phase1-2"))
from sweep import replay
from verify_baseline import sse_events


def run(browser, creds, kb, q):
    """从登录、选择知识库和新建会话开始，核对实际渲染和真实 SSE 响应。"""
    page=browser.new_page(viewport={"width":1360,"height":850})
    # 可选字体等公网资产不影响功能验证；不屏蔽真实的环回网关请求。
    page.route("https://**/*", lambda route: route.abort())
    page.goto("http://127.0.0.1:3000/login",wait_until="domcontentloaded",timeout=25000)
    page.get_by_placeholder("用户名").fill(creds["username"])
    page.get_by_placeholder("密码").fill(creds["password"])
    with page.expect_response(lambda r:r.url.endswith("/api/auth/login") and r.request.method=="POST") as auth:
        page.get_by_role("button",name="登录",exact=True).click()
    assert auth.value.status==200 and auth.value.json().get("code")=="0", "真实前端代理登录失败"
    page.wait_for_url("**/kb",timeout=30000,wait_until="domcontentloaded")
    page.goto("http://127.0.0.1:3000/chat",wait_until="domcontentloaded",timeout=25000)
    page.locator("select").first.select_option(str(kb),timeout=25000)
    with page.expect_response(lambda r:r.url.endswith("/api/chat/sessions") and r.request.method=="POST") as create:
        page.get_by_title("新建会话").click()
    assert create.value.status==200 and create.value.json().get("code")=="0", "新会话创建失败"
    page.get_by_placeholder("请输入问题或指令").fill(q["q"])
    start=monotonic()
    with page.expect_response(lambda r:"/messages/stream" in r.url,timeout=90000) as sent:
        page.get_by_title("发送",exact=True).click()
    stream=sent.value
    raw=stream.body().decode("utf-8",errors="replace")
    citation_ids=[]
    for frame in re.split(r"\r?\n\r?\n",raw):
        if re.search(r"(?m)^event:\s*citations\s*$",frame):
            data=json.loads("\n".join(line[5:].strip() for line in frame.splitlines() if line.startswith("data:")))
            citation_ids.extend(str(x["chunkId"]) for x in (json.loads(data) if isinstance(data,str) else data))
    content=page.locator(".marble-bg .markdown-body").last
    content.wait_for(timeout=15000)
    return {"case":q["id"],"status":stream.status,"events":sse_events(raw),
            "assistant_text":content.inner_text().strip(),"elapsed_ms":round((monotonic()-start)*1000),
            "citations_visible":bool(page.get_by_text(re.compile(r"已引用 \d+ 条文档片段")).count()),
            "citation_chunk_ids":citation_ids}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--browser",required=True,help="固定 Chrome 或同版本官方 Headless Shell")
    p.add_argument("--single-process",action="store_true",help="仅用于不支持 Unix 套接字的隔离 Headless Shell")
    p.add_argument("--cases",nargs="+",default=("Q09","Q11"))
    a=p.parse_args()
    creds=json.loads((a.base/"browser-session.json").read_text())
    kb=json.loads((a.base/"replay-private.json").read_text())[0]["kb"]
    opts=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu","--disable-crash-reporter","--no-zygote"]
    if a.single_process:
        opts.append("--single-process")
    result=[]
    with sync_playwright() as engine:
        for q in (x for x in replay.FIXTURE["questions"] if x["id"] in a.cases):
            browser=engine.chromium.launch(executable_path=a.browser,args=opts)
            try:
                obs=run(browser,creds,kb,q)
                result.append(obs)
                print(q["id"],obs["status"],obs["events"],obs["citations_visible"],flush=True)
            finally:
                a.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
                browser.close()
if __name__=="__main__":
    main()
