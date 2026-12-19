"""Local OpenAI-compatible embeddings adapter for the quantized BGE model."""
import http.server,json,os
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
from pathlib import Path

folder=Path(os.environ["PHASE1_BGE_PATH"])
tok=Tokenizer.from_file(str(folder/"tokenizer.json"))
sopts=ort.SessionOptions()
sopts.intra_op_num_threads=4
sopts.inter_op_num_threads=1
session=ort.InferenceSession(str(folder/"model_quantized.onnx"),sopts,providers=["CPUExecutionProvider"])
input_names={x.name for x in session.get_inputs()}
cls=tok.token_to_id("[CLS]"); sep=tok.token_to_id("[SEP]"); pad=tok.token_to_id("[PAD]")
def normalize(x): return x/(np.linalg.norm(x,axis=-1,keepdims=True).clip(1e-12))
def infer(texts):
 all_ids=[]; owners=[]
 for i,e in enumerate(tok.encode_batch(texts,add_special_tokens=False)):
  for start in range(0,max(1,len(e.ids)),510):
   all_ids.append([cls]+e.ids[start:start+510]+[sep]); owners.append(i)
 rows=[]
 for start in range(0,len(all_ids),8):
  ids=all_ids[start:start+8]; n=max(map(len,ids))
  values={"input_ids":np.array([x+[pad]*(n-len(x)) for x in ids],dtype=np.int64),
          "attention_mask":np.array([[1]*len(x)+[0]*(n-len(x)) for x in ids],dtype=np.int64),
          "token_type_ids":np.zeros((len(ids),n),dtype=np.int64)}
  outputs=session.run(None,{k:v for k,v in values.items() if k in input_names})
  vector=outputs[0]
  rows.extend(normalize(vector[:,0,:] if vector.ndim==3 else vector))
 results=[]
 for i in range(len(texts)):
  results.append(normalize(np.asarray([r for j,r in zip(owners,rows) if j==i]).mean(axis=0)).tolist())
 return results
class H(http.server.BaseHTTPRequestHandler):
 def respond(self,b):
  b=json.dumps(b,separators=(',',':')).encode(); self.send_response(200)
  self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b)))
  self.end_headers(); self.wfile.write(b)
 def do_GET(self): self.respond({"status":"ok"})
 def do_POST(self):
  if self.path!='/v1/embeddings': return self.send_error(404)
  try:
   d=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
   texts=d["input"]
   if isinstance(texts,str):texts=[texts]
   assert 1<=len(texts)<=30 and all(isinstance(t,str) and len(t)<=7000 for t in texts)
   vals=infer(texts)
   self.respond(dict(object="list",data=[dict(object="embedding",index=i,embedding=e) for i,e in enumerate(vals)],
                     model="bge-small-zh-v1.5"))
  except Exception as e:
   self.send_error(500,type(e).__name__)
http.server.ThreadingHTTPServer(("127.0.0.1",18091),H).serve_forever()
