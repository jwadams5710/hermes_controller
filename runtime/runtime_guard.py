"""Run one local inference server with conservative resource/deadline shutdown."""
import datetime as dt
import ctypes
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import time
import urllib.request
from process_metrics import descendants,MonitorHealth
from resource_roots import registered_roots
from memory_diagnostics import MemoryDiagnostics
from memory_policy import MemoryPolicy,ProcessThrottle,FLOOR
from settings import validate as validate_settings
from runtime_profiles import available_bytes,select_profile,apply_model_parameters

ROOT = Path(__file__).resolve().parent
CONTROL_HOME = Path(os.environ.get("HERMES_CONTROL_HOME", str(Path.home()/".hermes/control-center")))
parser=argparse.ArgumentParser()
parser.add_argument('--deadline-seconds',type=float)
parser.add_argument('--max-ai-bytes',type=int,default=18_000_000_000)
parser.add_argument('--parallel',type=int,choices=(1,2),default=1)
parser.add_argument('--until',help='Optional ISO-8601 deadline including timezone')
parser.add_argument('--manage-gateway',action='store_true')
args=parser.parse_args()
DEADLINE = (dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=args.deadline_seconds)
            if args.deadline_seconds is not None else dt.datetime.fromisoformat(args.until) if args.until else None)
if DEADLINE is not None and DEADLINE.tzinfo is None:
    raise SystemExit('Deadline must include a timezone')
if DEADLINE is not None and DEADLINE <= dt.datetime.now(dt.timezone.utc):
    raise SystemExit('Deadline has already passed; no services started')
lifetime_lock=(ROOT/'runtime.lock').open('a')
try:
    fcntl.flock(lifetime_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit('Guard already running; no duplicate services started')
env = os.environ.copy()
env.update(OLLAMA_HOST="127.0.0.1:11434", OLLAMA_MAX_LOADED_MODELS="1",
           OLLAMA_NUM_PARALLEL=str(args.parallel), OLLAMA_CONTEXT_LENGTH="65536",
           OLLAMA_KEEP_ALIVE="2m", OLLAMA_FLASH_ATTENTION="1",
           OLLAMA_KV_CACHE_TYPE="q8_0")
reserve=int(os.environ.get('HERMES_FREE_RAM_GB','4'))*1_000_000_000
try:reserve=validate_settings(json.loads((CONTROL_HOME/'settings.json').read_text()))['free_ram_gb']*1_000_000_000
except (OSError,ValueError,KeyError):pass
profile=select_profile(int(os.environ.get('HERMES_ACTIVE_WORKERS','1')),available_bytes(subprocess.check_output(['/usr/bin/vm_stat'],text=True,timeout=3)),minimum_headroom=reserve)
env['LLAMA_ARG_CACHE_RAM']=str(profile['prompt_cache_mb'])
env['OLLAMA_MODELS']=str(ROOT/'model-store')
# Blobs are shared read-only in purpose with the original store; never garbage-collect them.
env['OLLAMA_NOPRUNE']='1'
log = (ROOT / "ollama.log").open("a", buffering=1)
metrics_file = (ROOT / "memory.jsonl").open("a", buffering=1)
with socket.socket() as probe:
    if probe.connect_ex(('127.0.0.1',11434)) == 0:
        raise SystemExit('Refusing duplicate server: port 11434 already in use')
server = subprocess.Popen(["/usr/local/bin/ollama", "serve"], env=env,
                          stdout=log, stderr=log, start_new_session=True)
try:
    os.setpriority(os.PRIO_PROCESS,server.pid,profile['cpu_nice'])
    profile['applied_cpu_nice']=os.getpriority(os.PRIO_PROCESS,server.pid)
except OSError:
    profile['applied_cpu_nice']=None
gateway = None
stopping = False
proc = ctypes.CDLL('/usr/lib/libproc.dylib')
def footprint(pid):
    buf = ctypes.create_string_buffer(512)
    if proc.proc_pid_rusage(pid, 2, ctypes.byref(buf)) != 0:
        return 0
    return int.from_bytes(buf.raw[72:80], 'little')

def birth(pid):
    buf = ctypes.create_string_buffer(512)
    if proc.proc_pid_rusage(pid, 2, ctypes.byref(buf)) != 0:
        return None
    return int.from_bytes(buf.raw[80:88], 'little')

known = {server.pid: birth(server.pid)}
diagnostics = MemoryDiagnostics(ROOT/"memory-diagnostics.jsonl")

def ai_footprint():
    measured,stoppable=registered_roots(CONTROL_HOME,birth)
    managed={server.pid}
    if gateway is not None:
        managed.add(gateway.pid)
    # The guard itself and all registered components count toward the budget.
    # Cancellation ownership is narrower: preserve controller + emergency UI.
    accounting=descendants(managed|measured|{os.getpid()})
    protected=(measured-stoppable)|{os.getpid()}
    owned=descendants(managed|stoppable)-protected
    for pid in protected:
        known.pop(pid,None)
    for pid in owned:
        started=birth(pid)
        if started is not None:
            known[pid]=started
    return sum(footprint(pid) for pid in accounting)

throttle=ProcessThrottle(birth)
policy=MemoryPolicy()

def stop(reason):
    global stopping
    if stopping:
        return
    stopping = True
    throttle.resume()
    # Refresh the directly spawned trees before cancellation can reparent descendants.
    try: ai_footprint()
    except (OSError,subprocess.SubprocessError): pass
    try:
        (ROOT / "guard-stop.json").write_text(json.dumps({"time": dt.datetime.now(dt.timezone.utc).isoformat(), "reason": reason}))
    except OSError:
        pass
    try:
        # Cancel gateway-owned turns only when this guard positively owns that gateway.
        state=json.loads(Path('/Users/jamesadams/.hermes/gateway_state.json').read_text())
        if gateway is not None and gateway.poll() is None and known.get(gateway.pid) is not None and state.get('pid')==gateway.pid and birth(gateway.pid)==known.get(gateway.pid):
            subprocess.run(['/Users/jamesadams/.local/bin/hermes','gateway','stop','--yes'],capture_output=True,timeout=15)
    except (OSError,ValueError,subprocess.TimeoutExpired):
        pass
    # Signal only observed owned process identities, never a reused PID or a broad name match.
    for pid,started in list(known.items()):
        if started is not None and birth(pid)==started:
            try: os.kill(pid, signal.SIGTERM)
            except ProcessLookupError: pass
    time.sleep(2)
    # A runner can survive its leader; reap observed descendants independently.
    for pid,started in list(known.items()):
        if started is not None and birth(pid)==started:
            try: os.kill(pid, signal.SIGKILL)
            except ProcessLookupError: pass
    if server.poll() is None:
        server.kill()
    try:
        server.wait(timeout=5)
    finally:
        if reason.startswith('resource ceiling:'):
            try: diagnostics.dump(reason)
            except Exception: pass # Diagnostic failures must never suppress a stop.

signal.signal(signal.SIGTERM, lambda *_: stop("operator stop"))
signal.signal(signal.SIGINT, lambda *_: stop("operator stop"))
bad = 0
probe_health=MonitorHealth()
with metrics_file as metrics:
    try:
        record={"pid":server.pid,"server_birth":birth(server.pid),"guard_pid":os.getpid(),"guard_birth":birth(os.getpid()),"ready":False,"env":{k:v for k,v in env.items() if (k.startswith("OLLAMA_") or k=='LLAMA_ARG_CACHE_RAM') and "KEY" not in k},"deadline":DEADLINE.isoformat() if DEADLINE else None,"runtime_profile":profile}
        def save_record():
            temp=ROOT/'server.json.tmp'
            temp.write_text(json.dumps(record))
            temp.replace(ROOT/'server.json')
        save_record()
        if args.manage_gateway:
            for _ in range(50):
                try:
                    with urllib.request.urlopen('http://127.0.0.1:11434/api/version',timeout=1):
                        break
                except OSError:
                    if server.poll() is not None: raise RuntimeError('Ollama failed to start')
                    time.sleep(.1)
            else:
                raise RuntimeError('Ollama startup timed out')
            apply_model_parameters(profile,ROOT/'model-before-profiles.json')
            gateway=subprocess.Popen(['/Users/jamesadams/.local/bin/hermes','gateway','run','--no-supervise'],stdout=log,stderr=log,start_new_session=True)
            known[gateway.pid]=birth(gateway.pid)
            record['gateway_pid']=gateway.pid
            record['gateway_birth']=known[gateway.pid]
            save_record()
            for _ in range(150):
                if gateway.poll() is not None:raise RuntimeError('Hermes gateway failed to start')
                try:
                    gs=json.loads(Path('/Users/jamesadams/.hermes/gateway_state.json').read_text())
                    if gs.get('pid')==gateway.pid and gs.get('gateway_state')=='running' and birth(gateway.pid)==known[gateway.pid]:break
                except (OSError,ValueError):pass
                if DEADLINE is not None and dt.datetime.now(dt.timezone.utc)>=DEADLINE:
                    stop('requested deadline during startup')
                    break
                time.sleep(.1)
            else:raise RuntimeError('Hermes gateway readiness timed out')
        if stopping:raise SystemExit(0)
        record['ready']=True
        save_record()
        previous_memory_level='normal'
        while not stopping and server.poll() is None:
            if DEADLINE is not None and dt.datetime.now(dt.timezone.utc) >= DEADLINE:
                stop("requested deadline")
                break
            if gateway is not None and gateway.poll() is not None:
                raise RuntimeError('Hermes gateway exited; stopping paired server')
            try:
                vm = subprocess.check_output(["/usr/bin/vm_stat"], text=True, timeout=3)
                page = int(re.search(r"page size of (\d+)", vm).group(1))
                counts = {k: int(v) for k,v in re.findall(r"^([^:\n]+):\s+(\d+)", vm, re.M)}
                available = page * sum(counts.get(k,0) for k in ("Pages free", "Pages inactive", "Pages speculative"))
                pressure = subprocess.check_output(["/usr/bin/memory_pressure", "-Q"], text=True, timeout=3)
                pct = int(re.search(r"free percentage:\s*(\d+)", pressure).group(1))
                probe_health.succeeded()
            except (OSError,subprocess.SubprocessError,AttributeError,ValueError) as error:
                if probe_health.failed():
                    stop('Memory monitoring unavailable for three consecutive checks: '+type(error).__name__)
                    break
                log.write('Memory probe delayed; retrying safely ('+str(probe_health.failures)+'/3).\n')
                time.sleep(3)
                continue
            models=[]
            model_status_known=True
            try:
                if throttle.suspended:raise OSError("Inference temporarily frozen")
                with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=2) as r:
                    models=json.load(r).get("models",[])
            except (OSError, ValueError):
                model_status_known=False
            allocation=sum(m.get("size",0) for m in models)
            physical=ai_footprint()
            row={"time":dt.datetime.now(dt.timezone.utc).isoformat(), "available_bytes":available,
                 "pressure_free_pct":pct,"model_allocated_bytes":allocation,
                 "ai_physical_footprint_bytes":physical,
                 "model_status_known":model_status_known,
                 "models":[m.get("name") for m in models]}
            try:
                saved=validate_settings(json.loads((CONTROL_HOME/'settings.json').read_text()))
                reserve=saved['free_ram_gb']*1_000_000_000
            except (OSError,ValueError,KeyError):pass
            decision=policy.evaluate(int(os.sysconf('SC_PHYS_PAGES'))*int(os.sysconf('SC_PAGE_SIZE')),available,reserve,time.monotonic())
            if decision['level']=='frozen' and previous_memory_level!='frozen':
                throttle.freeze(known)
                alert=ROOT/'memory-freeze.json';temporary=alert.with_suffix('.tmp')
                try:
                    temporary.write_text(json.dumps({'time':row['time'],'reason':f'memory frozen: At trigger, {available/1e9:.2f} GB available; selected reserve {reserve/1e9:g} GB. Waiting for sustained recovery.'}));temporary.replace(alert)
                except OSError:pass
            previous_memory_level=decision['level']
            row['throttle']=decision
            row['thresholds']={'ai_soft_bytes':args.max_ai_bytes,'ai_hard_bytes':20_000_000_000,'minimum_headroom_bytes':reserve,'emergency_floor_bytes':FLOOR,'minimum_pressure_free_pct':20}
            row['stop_triggers']=[name for name,triggered in (
                ('headroom_emergency_floor',available<=FLOOR),
                ('reserve_not_recovered_after_evaluation',decision['stop']),
                ('ai_soft_ceiling_exceeded',max(allocation,physical)>args.max_ai_bytes),
                ('ai_hard_above_20gb',max(allocation,physical)>20_000_000_000),
                ('pressure_below_20pct',pct<20)) if triggered]
            metrics.write(json.dumps(row)+"\n")
            # Leave margin inside the 20 GB AI ceiling for Hermes/tools and OS variability.
            unhealthy=max(allocation,physical) > args.max_ai_bytes or pct < 20
            bad=bad+1 if unhealthy else 0
            if max(allocation,physical) > 20_000_000_000 or decision['stop']:
                # Record cheap VM evidence, but do not enumerate processes above the hard cap.
                try: diagnostics.observe(row,counts,page,sample_processes=False,write=False)
                except Exception: pass
                stop("resource ceiling: " + json.dumps(row))
                break
            try: diagnostics.observe(row,counts,page)
            except Exception: pass # Evidence collection is never a prerequisite for shutdown.
            if bad >= 2:
                stop("resource ceiling: " + json.dumps(row))
                break
            throttle.wait(known,decision['duty'],lambda:stopping,duration=1 if decision['budget_used']>=.9 else 3)
    finally:
        stop("guard exit")
        log.close()
