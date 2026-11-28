"""Supported installed controls and read-only process identity checks."""
import ctypes
import errno
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request
from process_metrics import descendants

LIB=ctypes.CDLL('/usr/lib/libproc.dylib')
def birth(pid):
    if not isinstance(pid,int) or pid<=0:return None
    buf=ctypes.create_string_buffer(512)
    if LIB.proc_pid_rusage(pid,2,ctypes.byref(buf))!=0:return None
    return int.from_bytes(buf.raw[80:88],'little')

def read_json(path, default=None):
    try:return json.loads(Path(path).read_text())
    except (OSError,ValueError):return default

class Services:
    def __init__(self, runtime):
        self.home=Path.home()/'.hermes';self.runtime=Path(runtime)
        self.hermes=str(Path.home()/'.local/bin/hermes')
        self.env=os.environ.copy();self.env['PATH']='/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin'
        self.env['PYTHONDONTWRITEBYTECODE']='1'
        self.rpc_python=None

    def run(self,args,timeout=35):
        result=subprocess.run(args,capture_output=True,text=True,timeout=timeout,env=self.env)
        if result.returncode:raise RuntimeError((result.stderr or result.stdout)[-1000:].strip() or 'Control command failed')
        return result.stdout

    def alive(self):
        data=read_json(self.runtime/'server.json',{})
        return bool(data.get('guard_birth') and birth(data.get('guard_pid'))==data['guard_birth'])

    def rpc(self, action):
        if self.rpc_python is None:
            roots=sorted((self.home/'installs').glob('*/environments/*/venv/bin/python'),key=lambda p:p.stat().st_mtime,reverse=True)
            for python in roots:
                check=subprocess.run([str(python),'-c','import websockets'],capture_output=True,timeout=5,env=self.env)
                if check.returncode==0:self.rpc_python=str(python);break
            if not self.rpc_python:raise RuntimeError('Hermes RPC Python environment not found')
        for attempt in range(8):
            result=subprocess.run([self.rpc_python,str(Path(__file__).with_name('hermes_rpc.py')),action],capture_output=True,text=True,timeout=25,env=self.env)
            try:data=json.loads(result.stdout)
            except ValueError:raise RuntimeError('Hermes activity bridge returned no valid status')
            if data.get('ok'):return data
            if data.get('gateway_state')=='starting' and attempt<7:
                time.sleep(.4);continue
            raise RuntimeError(data.get('message',data.get('reason',data.get('error','Hermes RPC unavailable'))))

    def start(self):
        if not (self.runtime/'control.py').is_file():raise RuntimeError('The guarded Hermes runtime is not installed')
        if not self.alive():
            # Official stop refuses live work. Never interrupt another chat just to acquire idle services.
            state=read_json(self.home/'gateway_state.json',{})
            if state.get('gateway_state')=='running' and birth(state.get('pid')) is not None:
                self.run([self.hermes,'gateway','stop'],timeout=25)
            self.run([sys.executable,str(self.runtime/'control.py'),'start','--no-open'],timeout=35)
        state=read_json(self.runtime/'server.json',{})
        expected=int(self.env.get('HERMES_ACTIVE_WORKERS','1'))
        if state.get('runtime_profile',{}).get('workers')!=expected:raise RuntimeError('Safe Shutdown then Continue is required to apply the selected worker memory profile')
        if not self.alive() or not state.get('ready') or birth(state.get('gateway_pid'))!=state.get('gateway_birth'):
            raise RuntimeError('Guarded services did not confirm readiness; close other Hermes windows and retry')

    def pause(self):
        self.run([self.hermes,'pause','--reason','Paused from Hermes Control'],timeout=20)
        if self.alive():self.rpc('pause-delegation')

    def resume(self):
        self.start()
        # Restore spawn gate before admitting new turns.
        self.rpc('resume-delegation')
        self.run([self.hermes,'resume'],timeout=20)

    def active(self):
        return self.rpc('status')

    def shutdown(self):
        self.run([self.hermes,'pause','--reason','Safe shutdown from Hermes Control'],timeout=20)
        old=read_json(self.runtime/'server.json',{})
        owned={pid:birth(pid) for pid in descendants({old['guard_pid']})} if self.alive() else {}
        # This explicit action cancels real gateway-owned turns, including detached children.
        self.run([self.hermes,'gateway','stop','--yes'],timeout=30)
        self.run([sys.executable,str(self.runtime/'control.py'),'stop'],timeout=35)
        for pid_key,birth_key in (('guard_pid','guard_birth'),('pid','server_birth'),('gateway_pid','gateway_birth')):
            expected=old.get(birth_key)
            if expected and birth(old.get(pid_key))==expected:raise RuntimeError('A managed service is still shutting down')
        if any(expected and birth(pid)==expected for pid,expected in owned.items()):raise RuntimeError('A model runner is still shutting down')
        try:
            with urllib.request.urlopen('http://127.0.0.1:11434/api/ps',timeout=2) as response:
                if json.load(response).get('models'):raise RuntimeError('A model is still loaded; safe shutdown is not confirmed')
        except urllib.error.URLError as error:
            if not isinstance(error.reason,ConnectionRefusedError) and getattr(error.reason,'errno',None)!=errno.ECONNREFUSED:raise RuntimeError('Model status is unavailable; safe shutdown cannot be confirmed')

    def metrics(self):
        if not self.alive():return {}
        try:
            p=self.runtime/'memory.jsonl'
            with p.open('rb') as f:
                f.seek(max(0,p.stat().st_size-16384));lines=f.read().decode(errors='replace').splitlines()
            if not lines:return {}
            data=json.loads(lines[-1])
            import datetime as dt
            if dt.datetime.now(dt.timezone.utc).timestamp()-dt.datetime.fromisoformat(data['time']).timestamp()>15:return {}
            return data
        except (OSError,ValueError):return {}
