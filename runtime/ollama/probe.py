"""Small native Ollama probes; saves real responses and timing."""
import json
from pathlib import Path
import sys
import time
import urllib.request
import os

mode=sys.argv[1]
body={"model":os.environ.get("PROBE_MODEL","qwen3.5:9b"), "stream":False, "think":False,
      "options":{"num_ctx":65536,"num_predict":256,"temperature":0},
      "keep_alive":"5m"}
if mode=="answer":
    body["messages"]=[{"role":"user","content":"Reply with exactly: MODEL OK"}]
elif mode=="tool":
    body["messages"]=[{"role":"user","content":"Use the multiply tool to multiply 17 by 19. Do not compute it yourself."}]
    body["tools"]=[{"type":"function","function":{"name":"multiply","description":"Multiply two integers","parameters":{"type":"object","properties":{"a":{"type":"integer"},"b":{"type":"integer"}},"required":["a","b"]}}}]
else:
    raise SystemExit("unknown probe")
start=time.monotonic()
req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
try:
    with urllib.request.urlopen(req,timeout=180) as r: result=json.load(r)
except Exception as e:
    result={"error":str(e)}
result["wall_seconds"]=round(time.monotonic()-start,3)
Path(__file__).with_name(f"probe-{mode}.json").write_text(json.dumps(result,indent=2))
print(json.dumps(result))
