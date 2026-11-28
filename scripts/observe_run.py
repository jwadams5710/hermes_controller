"""Read-only, bounded evidence collector; never starts work or changes services."""
import argparse,ctypes,datetime,json,os,time
from pathlib import Path
from backend.process_metrics import descendants
p=argparse.ArgumentParser();p.add_argument('--ui-pid',type=int,required=True);p.add_argument('--hours',type=float,default=8);args=p.parse_args()
root=Path.home()/'.hermes';control=root/'control-center';runtime=root/'incubator-runtime';out=Path(__file__).resolve().parent/'soak-observer.jsonl'
lib=ctypes.CDLL('/usr/lib/libproc.dylib')
def sample(pid):
 b=ctypes.create_string_buffer(512)
 if lib.proc_pid_rusage(pid,2,ctypes.byref(b))!=0:return None
 return int.from_bytes(b.raw[80:88],'little'),int.from_bytes(b.raw[72:80],'little')
def read(path):
 try:return json.loads(path.read_text())
 except (OSError,ValueError):return {}
def last_metrics():
 try:
  path=runtime/'memory.jsonl'
  with path.open('rb') as f:
   f.seek(max(0,path.stat().st_size-8192));return json.loads(f.read().decode().splitlines()[-1])
 except (OSError,ValueError,IndexError):return {}
ui=sample(args.ui_pid);deadline=time.monotonic()+args.hours*3600
with out.open('a',buffering=1) as log:
 while time.monotonic()<deadline:
  state=read(control/'state.json');server=read(runtime/'server.json');roots={os.getpid()}
  for record,pidkey,birthkey in ((state,'backend_pid','backend_birth'),(server,'guard_pid','guard_birth'),(server,'pid','server_birth'),(server,'gateway_pid','gateway_birth')):
   pid=record.get(pidkey);expected=record.get(birthkey);current=sample(pid) if isinstance(pid,int) else None
   if current and expected==current[0]:roots.add(pid)
  if ui and sample(args.ui_pid) and sample(args.ui_pid)[0]==ui[0]:roots.add(args.ui_pid)
  measures={pid:s for pid in descendants(roots) if (s:=sample(pid))}
  record={'time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'status':state.get('status'),'active':state.get('active'),'project':state.get('project'),'workers':[{'slot':w['slot'],'stage':w['stage'],'activity':w['activity'],'last_log':w['logs'][-1]['message'] if w['logs'] else ''} for w in state.get('workers',[])],'total_measured_ai_footprint_bytes':sum(v[1] for v in measures.values()),'processes':{str(k):{'birth':v[0],'footprint':v[1]} for k,v in measures.items()},'guard_metrics':last_metrics()}
  log.write(json.dumps(record)+'\n');time.sleep(15)
