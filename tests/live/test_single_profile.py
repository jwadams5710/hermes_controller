from pathlib import Path
import json,time,uuid,datetime as dt,urllib.request
r=Path.home()/'.hermes';c=r/'control-center';rt=r/'incubator-runtime'
def state():return json.loads((c/'state.json').read_text())
def command(action,**kw):
 i=uuid.uuid4().hex;(c/'commands'/f'{i}.json').write_text(json.dumps({'id':i,'action':action,**kw}));return i
# Wait for the dual test's verified safe shutdown before switching worker mode.
deadline=time.monotonic()+1200
while time.monotonic()<deadline:
 s=state()
 if s['status']=='Safe to close' and s['safe_to_close'] and not s['active']:break
 time.sleep(1)
else:raise RuntimeError('Dual run did not reach safe shutdown; single test not started')
i=command('settings',settings={**s['settings'],'max_active_workers':1})
for _ in range(100):
 time.sleep(.1);s=state()
 if s.get('settings_request_id')==i:break
assert not s.get('settings_error') and s['settings']['max_active_workers']==1
# Use a genuine next workflow stage; record native delegation and then pause new work.
start=dt.datetime.now().astimezone();before=json.loads((c/'workflow-incubator.json').read_text());done={j['id'] for j in before['jobs'] if j['status']=='completed'}
command('continue',plan='incubator');paused=False;active=False;deadline=time.monotonic()+1200
try:
 while time.monotonic()<deadline:
  time.sleep(1);s=state()
  if s['status']=='Running' and any(w.get('activity','').startswith(('Working','Using','Native worker requested')) for w in s['workers']):
   active=True
   if not paused:command('pause');paused=True;print('Single native agent active; pausing further assignments.',flush=True)
  if s['status'] in ('Paused','Needs attention','Recovery needed','Safe to close'):break
 end=dt.datetime.now().astimezone();flow=json.loads((c/'workflow-incubator.json').read_text());samples=[]
 for line in (rt/'memory.jsonl').read_text().splitlines():
  try:
   x=json.loads(line)
   if start<=dt.datetime.fromisoformat(x['time'])<=end:samples.append(x)
  except (ValueError,KeyError):pass
 proof={'start':start.isoformat(),'end':end.isoformat(),'native_agent_active':active,'status':s['status'],'detail':s['detail'],'new_completed':[j['id'] for j in flow['jobs'] if j['status']=='completed' and j['id'] not in done],'profile':json.loads((rt/'server.json').read_text()).get('runtime_profile'),'peak_ai_bytes':max((x['ai_physical_footprint_bytes'] for x in samples),default=0),'min_headroom_bytes':min((x['available_bytes'] for x in samples),default=0)}
 Path(__file__).with_name('single-profile-proof.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof),flush=True)
finally:
 command('shutdown')
 for _ in range(300):
  time.sleep(.2);s=state()
  if s['status']=='Safe to close':break
 assert s['status']=='Safe to close',s['detail']
 command('settings',settings={**s['settings'],'max_active_workers':2})
 print('Safely stopped; preferred two-agent setting restored.',flush=True)
