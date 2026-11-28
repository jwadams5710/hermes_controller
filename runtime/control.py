"""Small local start/stop entry point for the guarded Hermes/Ollama pair."""
import argparse
import ctypes
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import urllib.request

ROOT=Path(__file__).resolve().parent
proc=ctypes.CDLL('/usr/lib/libproc.dylib')
def birth(pid):
    buf=ctypes.create_string_buffer(512)
    if proc.proc_pid_rusage(pid,2,ctypes.byref(buf))!=0:return None
    return int.from_bytes(buf.raw[80:88],'little')

parser=argparse.ArgumentParser()
parser.add_argument('action',choices=['start','stop','status'])
parser.add_argument('--until')
parser.add_argument('--no-open',action='store_true')
args=parser.parse_args()
control_lock=(ROOT/'control.lock').open('a')
fcntl.flock(control_lock,fcntl.LOCK_EX)
try: state=json.loads((ROOT/'server.json').read_text())
except (OSError,ValueError):state={}
pid=state.get('guard_pid')
live=bool(pid and state.get('guard_birth') is not None and birth(pid)==state['guard_birth'])
if args.action=='start' and live and args.until:
    requested=dt.datetime.fromisoformat(args.until)
    recorded=dt.datetime.fromisoformat(state['deadline']) if state.get('deadline') else None
    if requested!=recorded:
        raise SystemExit('The running guard has a different deadline. Stop it, then start with the requested deadline; nothing was changed.')
if args.action=='stop':
    if live:
        os.kill(pid,signal.SIGTERM)
        for _ in range(250):
            if birth(pid)!=state['guard_birth']:break
            time.sleep(.1)
        else:raise SystemExit('Stop requested but cleanup has not finished. Check guard-stop.json and service.log.')
        print('Local AI services stopped. Models and project records are preserved.')
    else:
        print('No live guarded service recorded.')
elif args.action=='status':
    print('Guard running.' if live else 'Guard stopped.')
    if live:
        try:
            with urllib.request.urlopen('http://127.0.0.1:11434/api/ps',timeout=2) as r:print(r.read().decode())
        except OSError:print('Inference service is not responding.')
elif args.action=='start':
    if not live:
        cmd=[sys.executable,str(ROOT/'runtime_guard.py'),'--manage-gateway','--parallel','1']
        if args.until:cmd+=['--until',args.until]
        with (ROOT/'service.log').open('a') as log:
            child=subprocess.Popen(cmd,stdout=log,stderr=log,start_new_session=True)
        for _ in range(150):
            if child.poll() is not None:raise SystemExit('Startup stopped. Read service.log; another model server may already own port 11434.')
            try:
                state=json.loads((ROOT/'server.json').read_text())
                gp=state.get('gateway_pid')
                if state.get('guard_pid')==child.pid and state.get('ready') is True and gp and birth(gp)==state.get('gateway_birth'):
                    with urllib.request.urlopen('http://127.0.0.1:11434/api/version',timeout=1):break
            except (OSError,ValueError):pass
            time.sleep(.1)
        else:raise SystemExit('Service startup not confirmed; read service.log.')
    gp=state.get('gateway_pid')
    if not state.get('ready') or not gp or birth(gp)!=state.get('gateway_birth'):
        raise SystemExit('Recorded service is not ready. Stop it, then start again; see service.log.')
    print('Guarded local model service and Hermes gateway are ready. Up to two delegated workers share incubator-qwen9b.')
    if not args.no_open:
        app=Path('/Users/jamesadams/.hermes/hermes-agent/apps/desktop/release/mac-arm64/Hermes.app')
        subprocess.run(['/usr/bin/open',str(app)],check=True)
