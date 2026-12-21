"""只在环回转换 Ollama 与 llama.cpp 协议；不缓存、不伪造生成输出。"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.request import Request, build_opener, ProxyHandler

URL="http://127.0.0.1:18092/v1/chat/completions"
OPENER=build_opener(ProxyHandler({}))


class Adapter(BaseHTTPRequestHandler):
    """用同一个真实 CPU 模型给已有 Ollama 兜底流协议送回实际 token。"""
    def do_GET(self):
        """仅健康探针。"""
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        """非流请求转标准 OpenAI JSON；流请求每个实际 delta 即刻写出。"""
        if self.path!="/api/chat":
            return self.send_error(404)
        try:
            req=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            options=req.get("options",{})
            streaming=bool(req.get("stream"))
            up=dict(model="qwen2.5:0.5b",messages=req["messages"],
                    temperature=options.get("temperature",0),max_tokens=min(options.get("num_predict") or 96,96),
                    stream=streaming)
            with OPENER.open(Request(URL,data=json.dumps(up).encode(),headers={"Content-Type":"application/json"}),timeout=135) as rsp:
                self.send_response(200)
                self.send_header("Content-Type","application/x-ndjson" if streaming else "application/json")
                self.end_headers()
                if streaming:
                    for raw in rsp:
                        if not raw.startswith(b"data:"):continue
                        this=raw[5:].strip()
                        if this==b"[DONE]":
                            self.wfile.write(b'{"done":true}\n')
                            self.wfile.flush()
                            return
                        j=json.loads(this)
                        c=j.get("choices",[])
                        delta=c[0].get("delta",{}).get("content","") if c else ""
                        if delta:
                            self.wfile.write(json.dumps({"message":{"role":"assistant","content":delta},"done":False},
                                                       ensure_ascii=False).encode()+b"\n")
                            self.wfile.flush()
                else:
                    txt=json.load(rsp)["choices"][0]["message"]["content"]
                    self.wfile.write(json.dumps({"message":{"role":"assistant","content":txt},"done":True},ensure_ascii=False).encode())
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception as e:
            self.log_error("adapter error %s",type(e).__name__)


if __name__=="__main__":
    ThreadingHTTPServer(("127.0.0.1",18093),Adapter).serve_forever()
