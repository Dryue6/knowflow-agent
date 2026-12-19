import os
import json
import re
import sys
import importlib.util
from pathlib import Path
from playwright.sync_api import sync_playwright

out=Path(sys.argv[1])
browser_secret=out/"browser-session.json"
script=Path(__file__).resolve().with_name("verify_baseline.py")
spec=importlib.util.spec_from_file_location("pilot",script)
pilot=importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)
if browser_secret.is_file():
    creds=json.loads(browser_secret.read_text(encoding="utf-8"))
else:
    import secrets
    creds={"username":"browser-"+secrets.token_hex(5),"password":secrets.token_urlsafe(18)}
    pilot.Client("http://127.0.0.1:8080").request("/api/auth/register",{**creds,"displayName":"Browser Pilot"})
run=json.loads((out/"observations.json").read_text(encoding="utf-8"))[0]
fixture=json.loads(Path(__file__).resolve().with_name("pilot_cases.json").read_text(encoding="utf-8"))
candidates={q["id"]:q for q in fixture["questions"]}
chosen=next((candidates[r["id"]] for r in run["queries"] if r["id"] in {"Q01","Q02","Q03"}
  and r.get("expected_terms_found")==candidates[r["id"]]["answer_terms"] and r.get("citations") and r.get("hits")), None)
kb=run["kb"]
if (out/"supplemental.json").is_file():
    supplement=json.loads((out/"supplemental.json").read_text(encoding="utf-8"))
    assert supplement["expected_evidence_hit"] and supplement["all_terms_in_answer"]
    kb=supplement["knowledge_base"]
    chosen=dict(candidates["Q03"],q="福瑞医疗《重大信息内部保密制度》第三条：重大信息的保密工作负责人是谁？")
elif chosen is None:
    # Preserve the weak mixed-corpus result. Isolate a real source as a separate diagnostic.
    script=Path(__file__).resolve().with_name("verify_baseline.py")
    spec=importlib.util.spec_from_file_location("pilot",script)
    pilot=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pilot)
    c=pilot.Client("http://127.0.0.1:8080")
    c.token=c.request("/api/auth/login",creds)["token"]
    kb=c.request("/api/knowledge-bases",{"name":"Phase1 supplemental FR-SEC "+creds["username"],"description":"one-source grounded smoke; separate from primary runs"})["id"]
    path=next((script.parents[1]/"pdf").glob("FR-SEC*.pdf"))
    did=c.upload(kb,path)["documentId"]
    detail=c.until_indexed(did)
    chosen=candidates["Q03"]
    query="福瑞医疗《重大信息内部保密制度》第三条：重大信息的保密工作负责人是谁？"
    chosen=dict(chosen,q=query)
    hits=c.request("/api/rag/search",{"knowledgeBaseId":kb,"query":query,"topK":5})["chunks"]
    expected_hit=pilot.hit(hits,"S1",fixture,{"FR-SEC":did})
    answer=c.request("/api/rag/ask",{"knowledgeBaseId":kb,"question":query})
    supplemental={"knowledge_base":kb,"document":did,"chunk_count":detail["chunkCount"],
                 "expected_evidence_hit":expected_hit,"answer":answer,"all_terms_in_answer":all(t in answer["answer"] for t in chosen["answer_terms"])}
    (out/"supplemental.json").write_text(json.dumps(supplemental,ensure_ascii=False,indent=2),encoding="utf-8")
if os.environ.get("PHASE1_UI_CONTROL")=="board":
    chosen=dict(id="UI-BOARD",q="根据福瑞医疗《重大信息内部保密制度》第二条，公司重大信息的管理机构是什么？", answer_terms=["董事会","管理机构"])
q=chosen["q"]
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get("PHASE1_BROWSER_EXECUTABLE"),args=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu","--disable-crash-reporter","--no-zygote"])
    page=browser.new_page(viewport={"width":1390,"height":980})
    page.goto("http://127.0.0.1:3000/login",timeout=30000)
    page.get_by_placeholder("用户名").fill(creds["username"])
    page.get_by_placeholder("密码").fill(creds["password"])
    page.get_by_role("button",name="登录",exact=True).click()
    page.wait_for_url("**/kb",timeout=45000)
    page.goto("http://127.0.0.1:3000/chat",timeout=45000)
    page.locator("select").first.select_option(str(kb),timeout=45000)
    with page.expect_response(lambda x: x.url.endswith("/api/chat/sessions") and x.request.method=="POST",timeout=30000):
        page.get_by_title("新建会话").click()
    page.get_by_placeholder("请输入问题或指令").fill(q)
    with page.expect_response(lambda x: "/messages/stream" in x.url,timeout=60000) as promise:
        page.get_by_title("发送",exact=True).click()
    response=promise.value
    payload=response.body().decode("utf-8")
    events=re.findall(r"(?m)^event:\s*(\w+)",payload)
    frames=re.split(r"\r?\n\r?\n",payload.strip())
    output=""
    for frame in frames:
        if re.search(r"(?m)^event:\s*message\s*$",frame):
            for line in frame.splitlines():
                if line.startswith("data:"):
                    token=line[5:].removeprefix(" ")
                    try:
                        value=json.loads(token)
                        token=value if isinstance(value,str) else token
                    except json.JSONDecodeError:
                        pass
                    output+=token
    (out/"frontend-sse.txt").write_text(payload,encoding="utf-8")
    assert response.ok and "message" in events and "error" not in events and "assistantMessageId" in events, events
    assert "citations" in events, events
    page.get_by_text(re.compile(r"已引用 .+ 条文档片段")).last.wait_for(timeout=18000)
    visible=page.locator("body").inner_text()
    assistant_text=page.locator(".marble-bg .markdown-body").last.inner_text().strip()
    assert assistant_text, "assistant text was not rendered"
    (out/"frontend-visible.txt").write_text(visible,encoding="utf-8")
    (out/"frontend-assistant.txt").write_text(assistant_text,encoding="utf-8")
    page.screenshot(path=str(out/"frontend.png"),full_page=True)
    (out/"frontend.json").write_text(json.dumps({"status":response.status,"events":events,
      "question":chosen["id"],"knowledge_base":kb,
      "assistant_nonempty":bool(output.strip()),"citations_rendered":True,
      "expected_terms_in_stream":all(t in output for t in chosen["answer_terms"]),
      "expected_terms_visible":all(t in assistant_text for t in chosen["answer_terms"])},ensure_ascii=False,indent=2),encoding="utf-8")
    browser.close()
