# Local protocol adapter, not a model: inference is performed by the bound llama.cpp server.
import http.server,json,urllib.request
class H(http.server.BaseHTTPRequestHandler):
 def do_GET(self):
  self.send_response(200);self.end_headers()
 def do_POST(self):
  if self.path != '/api/chat':
   return self.send_error(404)
  try:
   x=json.loads(self.rfile.read(int(self.headers['content-length'])))
   o=x.get('options') or {}
   y=dict(model=x.get('model','qwen2.5:0.5b'),messages=x['messages'],temperature=o.get('temperature',0),max_tokens=min(256,o.get('num_predict') or 96),stream=False)
   url='http://127.0.0.1:18092/v1/chat/completions'
   with urllib.request.urlopen(urllib.request.Request(url,data=json.dumps(y).encode(),headers={'Content-Type':'application/json'}),timeout=125) as rsp:
    j=json.load(rsp)
   msg=j['choices'][0]['message']['content']
   b=json.dumps(dict(model=x.get('model'),message=dict(role='assistant',content=msg),done=True)).encode()
   self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
  except Exception as e:
   self.send_error(502,type(e).__name__)
http.server.ThreadingHTTPServer(('127.0.0.1',18093),H).serve_forever()
