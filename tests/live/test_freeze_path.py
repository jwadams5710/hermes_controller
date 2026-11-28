from pathlib import Path
import sys,json,time,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parent/'backend'))
from services import Services,birth
from settings import DEFAULTS
r=Path.home()/'.hermes/incubator-runtime'
with tempfile.TemporaryDirectory(prefix='hermes-freeze-test-') as d:
 h=Path(d);prefs=h/'settings.json';prefs.write_text(json.dumps({**DEFAULTS,'free_ram_gb':2}))
 s=Services(r);s.env.update(HERMES_CONTROL_HOME=str(h),HERMES_FREE_RAM_GB='2',HERMES_ACTIVE_WORKERS='1')
 try:
  s.start();record=json.loads((r/'server.json').read_text());start=time.time()
  # Raising only an isolated reserve exercises recovery without allocating memory.
  prefs.write_text(json.dumps({**DEFAULTS,'free_ram_gb':16}));seen=False
  for _ in range(90):
   time.sleep(.5);m=s.metrics()
   if m.get('throttle',{}).get('level')=='frozen':seen=True
   if not s.alive():break
  assert seen,'Reserve did not trigger a freeze; no real memory pressure was introduced'
  alert=json.loads((r/'memory-freeze.json').read_text());assert alert['reason'].startswith('memory frozen:')
  proof={'freeze_seen':seen,'alert':alert,'elapsed_seconds':time.time()-start,'guard_alive':s.alive()}
  assert not s.alive(),'Guard did not stop after evaluation'
  Path(__file__).with_name('freeze-path-proof.json').write_text(json.dumps(proof,indent=2));print('Real guard freeze, alert event and evaluation shutdown passed.',flush=True)
 finally:s.shutdown();print('Services stopped; no model inference was run.',flush=True)
