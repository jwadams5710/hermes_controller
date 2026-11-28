"""Run one local inference server with conservative resource/deadline shutdown."""
import datetime as dt
import ctypes
import argparse
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--deadline-seconds',type=float)
parser.add_argument('--max-ai-bytes',type=int,default=18_000_000_000)
parser.add_argument('--parallel',type=int,choices=(1,2),default=1)
args=parser.parse_args()
DEADLINE = (dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=args.deadline_seconds)
            if args.deadline_seconds is not None else dt.datetime.fromisoformat("2026-11-04T07:00:00-08:00"))
env = os.environ.copy()
env.update(OLLAMA_HOST="127.0.0.1:11434", OLLAMA_MAX_LOADED_MODELS="1",
           OLLAMA_NUM_PARALLEL=str(args.parallel), OLLAMA_CONTEXT_LENGTH="65536",
           OLLAMA_KEEP_ALIVE="2m", OLLAMA_FLASH_ATTENTION="1",
           OLLAMA_KV_CACHE_TYPE="q8_0")
env['LLAMA_ARG_CACHE_RAM']='1024'
log = (ROOT / "ollama.log").open("a", buffering=1)
metrics_file = (ROOT / "memory.jsonl").open("a", buffering=1)
with socket.socket() as probe:
    if probe.connect_ex(('127.0.0.1',11434)) == 0:
        raise SystemExit('Refusing duplicate server: port 11434 already in use')
server = subprocess.Popen(["/usr/local/bin/ollama", "serve"], env=env,
                          stdout=log, stderr=log, start_new_session=True)
stopping = False
proc = ctypes.CDLL('/usr/lib/libproc.dylib')
def footprint(pid):
    buf = ctypes.create_string_buffer(512)
    if proc.proc_pid_rusage(pid, 2, ctypes.byref(buf)) != 0:
        return 0
    return int.from_bytes(buf.raw[72:80], 'little')

def ai_footprint():
    rows = subprocess.check_output(['/bin/ps','-axo','pid=,ppid='],text=True,timeout=3)
    parents={int(p):int(pp) for p,pp in (row.split() for row in rows.splitlines())}
    roots={server.pid}
    try:
        state=json.loads(Path('/Users/jamesadams/.hermes/gateway_state.json').read_text())
        if state.get('kind')=='hermes-gateway' and state.get('gateway_state')=='running':
            roots.add(state['pid'])
    except (OSError,ValueError,KeyError):
        pass
    owned=set(roots)
    while True:
        children={pid for pid,ppid in parents.items() if ppid in owned}
        if children <= owned: break
        owned |= children
    return sum(footprint(pid) for pid in owned)

def stop(reason):
    global stopping
    if stopping:
        return
    stopping = True
    try:
        (ROOT / "guard-stop.json").write_text(json.dumps({"time": dt.datetime.now(dt.timezone.utc).isoformat(), "reason": reason}))
    except OSError:
        pass
    try:
        # Stop server-owned turns, not merely the CLI client attached to them.
        subprocess.run(['/Users/jamesadams/.local/bin/hermes','gateway','stop','--yes'],capture_output=True,timeout=15)
    except (OSError,subprocess.TimeoutExpired):
        pass
    try:
        os.killpg(server.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    time.sleep(2)
    # A runner can survive its server leader: always reap the remaining owned group.
    try:
        os.killpg(server.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    if server.poll() is None:
        server.kill()
    server.wait(timeout=5)

signal.signal(signal.SIGTERM, lambda *_: stop("operator stop"))
signal.signal(signal.SIGINT, lambda *_: stop("operator stop"))
bad = 0
with metrics_file as metrics:
    try:
        (ROOT / "server.json").write_text(json.dumps({"pid": server.pid, "env": {k:v for k,v in env.items() if k.startswith("OLLAMA_") and "KEY" not in k}, "deadline": DEADLINE.isoformat()}))
        while not stopping and server.poll() is None:
            if dt.datetime.now(dt.timezone.utc) >= DEADLINE:
                stop("7 AM deadline")
                break
            vm = subprocess.check_output(["/usr/bin/vm_stat"], text=True, timeout=3)
            page = int(re.search(r"page size of (\d+)", vm).group(1))
            counts = {k: int(v) for k,v in re.findall(r"^([^:\n]+):\s+(\d+)", vm, re.M)}
            # Conservative reclaimable headroom; use pressure as a separate signal.
            available = page * sum(counts.get(k,0) for k in ("Pages free", "Pages inactive", "Pages speculative"))
            pressure = subprocess.check_output(["/usr/bin/memory_pressure", "-Q"], text=True, timeout=3)
            pct = int(re.search(r"free percentage:\s*(\d+)", pressure).group(1))
            models=[]
            try:
                with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=2) as r:
                    models=json.load(r).get("models",[])
            except (OSError, ValueError):
                pass
            allocation=sum(m.get("size",0) for m in models)
            physical=ai_footprint()
            row={"time":dt.datetime.now(dt.timezone.utc).isoformat(), "available_bytes":available,
                 "pressure_free_pct":pct,"model_allocated_bytes":allocation,
                 "ai_physical_footprint_bytes":physical,
                 "models":[m.get("name") for m in models]}
            metrics.write(json.dumps(row)+"\n")
            # Leave margin inside the 20 GB AI ceiling for Hermes/tools and OS variability.
            unhealthy=max(allocation,physical) > args.max_ai_bytes or available < 4_000_000_000 or pct < 20
            bad=bad+1 if unhealthy else 0
            if max(allocation,physical) > 20_000_000_000 or bad >= 2:
                stop("resource ceiling: " + json.dumps(row))
                break
            time.sleep(3)
    finally:
        stop("guard exit")
        log.close()
