#!/usr/bin/env python3
"""用真实 Prompt 构造器和同一环回模型运行金标单片对照；它不是上线逻辑或正式对照组。"""
import argparse
import json
from pathlib import Path
import subprocess
import urllib.request

from replay import FIXTURE, evidence

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--pages", required=True, type=Path)
p.add_argument("--java", default="java")
p.add_argument("--classpath", required=True)
a = p.parse_args()
refs = evidence(a.pages)
qs = {row["id"]: row for row in FIXTURE["questions"]}
client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for qid, fact, title in [
    ("Q01", "F1", "福瑞医疗财务管理制度"),
    ("Q03", "S1", "福瑞医疗重大信息内部保密制度"),
]:
    row = qs[qid]
    for item in refs[fact]:
        prompt = subprocess.run([a.java, "-cp", a.classpath, "BuildGoldPrompt", row["q"], title],
                                input=item["text"], encoding="utf-8", capture_output=True, check=True).stdout
        req = urllib.request.Request("http://127.0.0.1:18092/v1/chat/completions",
                                      data=json.dumps({"model": "qwen2.5:0.5b", "temperature": 0,
                                     "messages": [{"role": "user", "content": prompt}]}).encode(),
                                     headers={"Content-Type": "application/json"})
        with client.open(req, timeout=155) as response:
            result = json.load(response)
        answer = result["choices"][0]["message"]["content"]
        print(json.dumps({"qid": qid, "doc": item["doc"], "page": item["page"], "answer": answer,
                          "finish": result["choices"][0].get("finish_reason"), "usage": result.get("usage")},
                         ensure_ascii=False), flush=True)
