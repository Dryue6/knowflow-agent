"""从固定 llama.cpp 版本的运行日志提取脱敏推理计时；不读取提示词或答案。"""
import json
from pathlib import Path
import re
from statistics import median
import sys

TIMING=re.compile(r"^prompt eval time[ \t]*=[ \t]*([\d.]+) ms[ \t]*/[ \t]*(\d+) tokens.+?\n[ \t]*eval time[ \t]*=[ \t]*([\d.]+) ms[ \t]*/[ \t]*(\d+) tokens",re.M)


def spec(rows):
    """本机阶段时间和 token 数的最小值、中位数、最大值。"""
    def summary(v):
        return {"low":min(v),"p50":round(median(v),2),"high":max(v)}
    return {"calls":len(rows),"prompt_ms":summary([float(x[0]) for x in rows]),
            "prompt_tokens":summary([int(x[1]) for x in rows]),
            "decode_ms":summary([float(x[2]) for x in rows]),
            "output_tokens":summary([int(x[3]) for x in rows])} if rows else {"calls":0}


def summarize(raw,browser):
    """仅在实测每档成功数与引擎完成计数严格相等时按档汇总，不强绑单次调用。"""
    entries=TIMING.findall(raw)
    log_posts=raw.count("done request: POST /v1/chat/completions")
    r={"source":"llama.cpp completed inference timing, separate from browser elapsed",
       "successful_local_model_http_calls":len(re.findall(r"done request: POST /v1/chat/completions[^\n]* 200\b",raw)),
       "total_logged_local_model_requests":log_posts,"combined":spec(entries)}
    waves=browser.get("results",[])
    clean=all(m["ok"]==m["n"] for m in waves) and sum(m["ok"] for m in waves)==len(entries)==log_posts
    if clean:
        i=0
        r["by_concurrency"]={}
        for m in waves:
            j=i+m["ok"]
            r["by_concurrency"][str(m["concurrency"])]=spec(entries[i:j])
            i=j
    return r


if __name__=="__main__":
    raw=Path(sys.argv[1]).read_text()
    browser=json.loads(Path(sys.argv[2]).read_text())
    Path(sys.argv[3]).write_text(json.dumps(summarize(raw,browser),ensure_ascii=False,indent=2)+"\n")
