from pathlib import Path
import json,time,uuid,datetime as dt
r=Path.home()/'.hermes';c=r/'control-center';rt=r/'incubator-runtime';out=Path(__file__).resolve().parent/'dual-profile-proof.json'
def state():return json.loads((c/'state.json').read_text())
def command(action,**kw):
 i=uuid.uuid4().hex;(c/'commands'/f'{i}.json').write_text(json.dumps({'id':i,'action':action,**kw}));return i
s=state();assert not s['active'] and s['safe_to_close'];settings={**s['settings'],'max_active_workers':2};i=command('settings',settings=settings)
for _ in range(100):
 time.sleep(.1);s=state()
 if s.get('settings_request_id')==i:break
assert not s.get('settings_error') and s['settings']['max_active_workers']==2
before=json.loads((c/'workflow-incubator.json').read_text());done={j['id'] for j in before['jobs'] if j['status']=='completed'};start=dt.datetime.now().astimezone();command('continue',plan='incubator');paused=False;overlap=False;deadline=time.monotonic()+900
try:
 while time.monotonic()<deadline:
  time.sleep(1);s=state()
  if s['status']=='Running' and all(w.get('job_id') and w.get('activity','').startswith(('Working','Using','Native worker requested')) for w in s['workers']):
   overlap=True
   if not paused:command('pause');paused=True;print('Both agent contexts active; pausing new assignments after this batch.',flush=True)
  if s['status'] in ('Paused','Needs attention','Recovery needed','Safe to close'):break
 flow=json.loads((c/'workflow-incubator.json').read_text());new=[j for j in flow['jobs'] if j['status']=='completed' and j['id'] not in done]
 end=dt.datetime.now().astimezone();samples=[]
 for line in (rt/'memory.jsonl').read_text().splitlines():
  try:
   x=json.loads(line)
   if start<=dt.datetime.fromisoformat(x['time'])<=end:samples.append(x)
  except (ValueError,KeyError):pass
 proof={'start':start.isoformat(),'end':end.isoformat(),'overlap_confirmed':overlap,'status':s['status'],'detail':s['detail'],'new_completed':[j['id'] for j in new],'jobs':[{'id':j['id'],'status':j['status'],'last_error':j.get('last_error')} for j in flow['jobs']],'profile':json.loads((rt/'server.json').read_text()).get('runtime_profile'),'peak_ai_bytes':max((x['ai_physical_footprint_bytes'] for x in samples),default=0),'min_headroom_bytes':min((x['available_bytes'] for x in samples),default=0)}
 out.write_text(json.dumps(proof,indent=2));print(json.dumps(proof),flush=True)
finally:
 command('shutdown')
 for _ in range(250):
  time.sleep(.2);s=state()
  if s['status']=='Safe to close':break
 assert s['status']=='Safe to close',s['detail'];print('Safely stopped.',flush=True)
