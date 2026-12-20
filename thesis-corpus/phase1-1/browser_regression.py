#!/usr/bin/env python3
"""通过固定版本前端运行同一混合知识库的新 SSE 会话，分别保留正反例结果。"""
import argparse
import json
import re
from pathlib import Path
from playwright.sync_api import sync_playwright
from replay import FIXTURE
from verify_baseline import sse_events

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("out", type=Path)
p.add_argument("--browser", default="/usr/bin/chromium")
a = p.parse_args()
creds = json.loads((a.out / "browser-session.json").read_text())
run = json.loads((a.out / "replay-private.json").read_text())[0]
kb = run["kb"]
qs = {q["id"]: q for q in FIXTURE["questions"]}
runs = []
with sync_playwright() as engine:
    browser = engine.chromium.launch(executable_path=a.browser, args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--disable-crash-reporter", "--no-zygote"])
    for qid in ("Q03", "Q11"):
        q = qs[qid]
        page = browser.new_page(viewport={"width": 1360, "height": 850})
        page.goto("http://127.0.0.1:3000/login", timeout=30000)
        page.get_by_placeholder("用户名").fill(creds["username"])
        page.get_by_placeholder("密码").fill(creds["password"])
        page.get_by_role("button", name="登录", exact=True).click()
        page.wait_for_url("**/kb", timeout=45000)
        page.goto("http://127.0.0.1:3000/chat", timeout=45000)
        page.locator("select").first.select_option(str(kb), timeout=45000)
        with page.expect_response(lambda x: x.url.endswith("/api/chat/sessions") and x.request.method == "POST"):
            page.get_by_title("新建会话").click()
        page.get_by_placeholder("请输入问题或指令").fill(q["q"])
        with page.expect_response(lambda x: "/messages/stream" in x.url, timeout=60000) as promise:
            page.get_by_title("发送", exact=True).click()
        response = promise.value
        # CDP 对未声明 charset 的流式响应可能重编码，文本正确性以页面实际渲染为准。
        payload = response.body().decode("utf-8", errors="replace")
        events = sse_events(payload)
        citation_ids = []
        for frame in re.split(r"\r?\n\r?\n", payload):
            if not re.search(r"(?m)^event:\s*citations\s*$", frame):
                continue
            data = "\n".join(line[5:].strip() for line in frame.splitlines() if line.startswith("data:"))
            values = json.loads(data)
            if isinstance(values, str):
                values = json.loads(values)
            citation_ids.extend(str(x["chunkId"]) for x in values)

        body = page.locator(".marble-bg .markdown-body").last
        body.wait_for(timeout=18000)
        answer = body.inner_text().strip()
        count = page.get_by_text(re.compile(r"已引用 \d+ 条文档片段")).count()
        runs.append({"case": qid, "status": response.status, "events": events,
                     "assistant_text": answer, "citations_visible": bool(count),
                     "citation_chunk_ids": citation_ids})
        (a.out / "browser-private.json").write_text(json.dumps(runs, ensure_ascii=False, indent=2) + "\n")
        print(qid, response.status, events, "visible citations", bool(count), flush=True)
        page.close()
    browser.close()
assert all(item["status"] == 200 and item["assistant_text"] and "assistantMessageId" in item["events"]
           and "error" not in item["events"] for item in runs), "SSE transport did not complete"
assert runs[0]["citations_visible"] and "董事会秘书" in runs[0]["assistant_text"], "Q03 positive smoke did not pass"
assert set(runs[0]["citation_chunk_ids"]) & set(run["gold_chunks"]["S1"]), "Q03 citation did not reach gold evidence"
assert not runs[1]["citations_visible"] and not runs[1]["citation_chunk_ids"], "Q11 showed citations despite no evidence"
