from pathlib import Path
import datetime as dt,json,time,uuid
r=Path.home()/'.hermes/control-center';out=Path(__file__).resolve().parent/'final-live-proof.json'
def read():return json.loads((r/'state.json').read_text())
def command(action,**kw):
 i=uuid.uuid4().hex;(r/'commands'/f'{i}.json').write_text(json.dumps({'id':i,'action':action,**kw}));return i
state=read();assert not state['active'];prefs={**state['settings'],'max_active_workers':1};i=command('settings',settings=prefs)
for _ in range(100):
 time.sleep(.1);state=read()
 if state.get('settings_request_id')==i:break
assert state['settings']['max_active_workers']==1 and not state.get('settings_error')
start=dt.datetime.now().astimezone().isoformat();flow=json.loads((r/'workflow-incubator.json').read_text());before={j['id'] for j in flow['jobs'] if j['status']=='completed'}
command('continue',plan='incubator');paused=False;deadline=time.monotonic()+900;minimum=10**30;peak=0
try:
 while time.monotonic()<deadline:
  time.sleep(1);state=read()
  memory=Path.home()/'.hermes/incubator-runtime/memory.jsonl'
  if memory.exists():
   try:
    with memory.open('rb') as f:
     f.seek(max(0,memory.stat().st_size-4096));m=json.loads(f.read().decode().splitlines()[-1])
    peak=max(peak,m['ai_physical_footprint_bytes']);minimum=min(minimum,m['available_bytes'])
   except (OSError,ValueError,KeyError):pass
  if state['status']=='Running' and any('Tool returned: web_extract ok' in line['message'] and line['time']>=start for w in state['workers'] for line in w['logs']) and not paused:
   command('pause');paused=True;print('Source extraction confirmed; requesting checkpoint pause after the active stage.',flush=True)
  if state['status'] in ('Paused','Plan complete','Needs attention','Recovery needed','Safe to close'):
   break
 flow=json.loads((r/'workflow-incubator.json').read_text());completed=[j for j in flow['jobs'] if j['status']=='completed' and j['id'] not in before]
 proof={'start':start,'end':dt.datetime.now().astimezone().isoformat(),'status':state['status'],'newly_completed':[{'id':j['id'],'stage':j['stage'],'result':j.get('result')} for j in completed],'peak_ai_bytes':peak,'min_available_bytes':minimum,'detail':state['detail'],'project':flow['project']}
 out.write_text(json.dumps(proof,indent=2));print(json.dumps({k:v for k,v in proof.items() if k not in ('newly_completed',)}),flush=True);print('New completed stages:',[j['id'] for j in completed],flush=True)
finally:
 command('shutdown')
 for _ in range(200):
  time.sleep(.2);state=read()
  if state['status']=='Safe to close':break
 print('Final state:',state['status'],flush=True)
 assert state['status']=='Safe to close',state['detail']
