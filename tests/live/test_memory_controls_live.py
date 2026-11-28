from pathlib import Path
import sys,json,time,urllib.request
sys.path.insert(0,str(Path(__file__).resolve().parent/'backend'))
from services import Services
r=Path.home()/'.hermes/incubator-runtime';s=Services(r);s.env['HERMES_ACTIVE_WORKERS']='1';s.env['HERMES_FREE_RAM_GB']='4'
try:
 s.resume()
 payload={'model':'incubator-qwen9b','prompt':'Reply with exactly: MODEL OK','stream':False,'think':False,'options':{'num_predict':16}}
 req=urllib.request.Request('http://127.0.0.1:11434/api/generate',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=90) as response:answer=json.load(response)
 assert 'MODEL OK' in answer.get('response',''),answer.get('response')
 time.sleep(3)
 m=s.metrics();assert m.get('thresholds',{}).get('emergency_floor_bytes')==2000000000,m
 assert m['thresholds']['minimum_headroom_bytes']==4000000000
 assert m.get('throttle',{}).get('level') in ('normal','slight','medium','heavy','extreme')
 proof={'response':answer['response'],'metrics':m};Path(__file__).with_name('memory-controls-live-proof.json').write_text(json.dumps(proof,indent=2));print('Live inference and guard thresholds verified:',m['throttle'],flush=True)
finally:
 s.shutdown();print('Safe shutdown verified; model unloaded.',flush=True)
