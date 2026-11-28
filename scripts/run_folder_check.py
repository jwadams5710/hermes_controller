from pathlib import Path
import json,subprocess,time,uuid,sys
base=Path(__file__).resolve().parent;root=base/'folder-integration';root.mkdir(exist_ok=True)
plans=root/'plans';folder=plans/'fixture';(folder/'attachments').mkdir(parents=True,exist_ok=True)
token='BLUE WREN HANDOFF'
(folder/'instructions.md').write_text('This is a local infrastructure test. Do not use tools or research. Preserve the attachment token. Return a short report with the token.')
(folder/'attachments/input.txt').write_text(token)
(folder/'plan.json').write_text(json.dumps({'version':1,'id':'folder-check','title':'Folder infrastructure check','mode':'research','stages':[{'id':'read','title':'Read attachment','instructions':'Return the exact token in the supplied attachment in your report.','web':False},{'id':'handoff','title':'Verify handoff','instructions':'Read the previous verified report. Repeat its token and say checkpoint handoff verified.','web':False}]}))
config={'runtime':str(Path.home()/'.hermes/incubator-runtime'),'workspace':str(root/'workspace'),'plans':str(plans)};(root/'config.json').write_text(json.dumps(config));home=root/'control'
sys.path.insert(0,str(base/'backend'))
from services import Services
with (root/'supervisor.log').open('w') as log:
 p=subprocess.Popen(['/opt/homebrew/bin/python3',str(base/'backend/supervisor.py'),'--config',str(root/'config.json'),'--home',str(home)],stdout=log,stderr=log)
 try:
  for _ in range(100):
   if (home/'state.json').exists():break
   time.sleep(.1)
  state=json.loads((home/'state.json').read_text());assert any(x['id']=='folder-check' for x in state['plans'])
  i=uuid.uuid4().hex;(home/'commands'/f'{i}.json').write_text(json.dumps({'id':i,'action':'start','plan':'folder-check'}))
  for _ in range(600):
   time.sleep(.5);state=json.loads((home/'state.json').read_text())
   if state['status'] in ('Plan complete','Needs attention','Recovery needed'):break
  assert state['status']=='Plan complete',state['detail']
  flow=json.loads((home/'workflow-folder-check.json').read_text());assert len(flow['jobs'])==2
  assert all(token in j['result']['report'] for j in flow['jobs'])
  (root/'proof.json').write_text(json.dumps({'native_hermes_folder_workflow':True,'token':token,'workflow':flow},indent=2))
  print('PASS: folder discovered, two real native stages completed, attachment token and prior report passed through.',flush=True)
  i=uuid.uuid4().hex;(home/'commands'/f'{i}.json').write_text(json.dumps({'id':i,'action':'shutdown'}))
  for _ in range(150):
   time.sleep(.2);state=json.loads((home/'state.json').read_text())
   if state['status']=='Safe to close':break
  assert state['status']=='Safe to close',state['detail'];print('PASS: model unloaded; Safe to close.',flush=True)
 finally:
  if p.poll() is None:p.terminate();p.wait(timeout=6)
  s=Services(config['runtime'])
  if s.alive():s.shutdown()
