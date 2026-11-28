"""Bounded, local memory evidence. Native process names only: never command lines/env."""
from collections import deque
import ctypes
import datetime as dt
import json
import os
from pathlib import Path
import time

MAX_PIDS=2048

class NativeProcessSampler:
    """Sample Darwin physical footprints without spawning ps or per-PID processes."""
    def __init__(self,pid_limit=MAX_PIDS,lib=None):
        if type(pid_limit) is not int or not 1<=pid_limit<=4096:raise ValueError('Invalid process sample bound')
        self.pid_limit=pid_limit;self.lib=lib or ctypes.CDLL('/usr/lib/libproc.dylib')
        if lib is None:
            self.lib.proc_listpids.argtypes=[ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_int]
            self.lib.proc_listpids.restype=ctypes.c_int
            self.lib.proc_pid_rusage.argtypes=[ctypes.c_int,ctypes.c_int,ctypes.c_void_p]
            self.lib.proc_pid_rusage.restype=ctypes.c_int
            self.lib.proc_name.argtypes=[ctypes.c_int,ctypes.c_void_p,ctypes.c_uint32]
            self.lib.proc_name.restype=ctypes.c_int
    def __call__(self):
        buffer=(ctypes.c_int*self.pid_limit)()
        # proc_listpids returns BYTES; proc_listchildpids elsewhere returns a PID COUNT.
        used=self.lib.proc_listpids(1,0,buffer,ctypes.sizeof(buffer))
        if used<0:raise OSError('Native process enumeration failed')
        count=min(max(0,used)//ctypes.sizeof(ctypes.c_int),self.pid_limit)
        result=[];seen=set()
        for pid in list(buffer)[:count]:
            if pid<=1 or pid in seen:continue
            seen.add(pid);usage=ctypes.create_string_buffer(512)
            if self.lib.proc_pid_rusage(pid,2,ctypes.byref(usage))!=0:continue
            footprint=int.from_bytes(usage.raw[72:80],'little');birth=int.from_bytes(usage.raw[80:88],'little')
            if not birth:continue
            name_buffer=ctypes.create_string_buffer(128)
            n=self.lib.proc_name(pid,name_buffer,len(name_buffer))
            name=name_buffer.value.decode('utf-8',errors='replace')[:96] if n>0 else 'unknown'
            result.append({'pid':pid,'birth':birth,'name':name,'footprint_bytes':footprint})
        return result


class MemoryDiagnostics:
    """Twenty compact snapshots, growth deltas, throttled evidence, one rotated backup."""
    def __init__(self,path,sampler=None,clock=time.monotonic,max_bytes=5_000_000):
        self.path=Path(path);self.sampler=sampler;self.clock=clock;self.max_bytes=max_bytes
        self.ring=deque(maxlen=20);self.previous={};self.last_near=None;self.last_error=None
    def _append(self,event):
        try:
            line=json.dumps(event,ensure_ascii=True,separators=(',',':'))+'\n'
            encoded=line.encode('utf-8')
            if len(encoded)>self.max_bytes:raise ValueError('Diagnostic event exceeds disk bound')
            self.path.parent.mkdir(parents=True,exist_ok=True)
            if self.path.exists() and self.path.stat().st_size+len(encoded)>self.max_bytes:
                os.replace(self.path,self.path.with_name(self.path.name+'.1'))
            with self.path.open('ab') as stream:stream.write(encoded)
            return True
        except (OSError,ValueError,TypeError) as error:
            self.last_error=type(error).__name__;return False
    def observe(self,row,vm_counts,page_bytes,sample_processes=True,write=True):
        error=None;processes=[]
        if sample_processes:
            try:
                if self.sampler is None:self.sampler=NativeProcessSampler()
                for process in self.sampler()[:4096]:
                    if not isinstance(process,dict):continue
                    pid=process.get('pid');birth=process.get('birth');footprint=process.get('footprint_bytes')
                    if type(pid) is not int or pid<=1 or type(birth) is not int or birth<=0 or type(footprint) is not int or footprint<0:continue
                    processes.append({'pid':pid,'birth':birth,'name':str(process.get('name','unknown'))[:96],'footprint_bytes':footprint})
            except Exception as failure:error=type(failure).__name__
        current={(p['pid'],p['birth']):p for p in processes}
        growth=[]
        for identity,process in current.items():
            previous=self.previous.get(identity)
            if previous is not None:
                delta=process['footprint_bytes']-previous['footprint_bytes']
                if delta>0:growth.append(dict(process,increase_bytes=delta))
        if sample_processes and error is None:self.previous=current
        metrics={key:row[key] for key in ('available_bytes','pressure_free_pct','model_allocated_bytes','ai_physical_footprint_bytes','model_status_known') if key in row and isinstance(row[key],(int,float,bool))}
        metrics['models']=[str(name)[:128] for name in row.get('models',[])[:4]]
        metrics['stop_triggers']=[str(name)[:80] for name in row.get('stop_triggers',[])[:8]]
        metrics['thresholds']={str(key)[:80]:value for key,value in list(row.get('thresholds',{}).items())[:8] if type(value) is int}
        raw={str(k)[:96]:v for k,v in list(vm_counts.items())[:128] if type(v) is int}
        snapshot={'time':str(row.get('time',dt.datetime.now(dt.timezone.utc).isoformat()))[:80],
                  'page_bytes':page_bytes,'vm_counts':raw,'metrics':metrics,
                  'top_processes':sorted(current.values(),key=lambda p:p['footprint_bytes'],reverse=True)[:10],
                  'top_increases':sorted(growth,key=lambda p:p['increase_bytes'],reverse=True)[:10],
                  'sampled_processes':len(current),'process_sampling_skipped':not sample_processes}
        if error:snapshot['sampler_error']=error
        self.ring.append(snapshot)
        available=row.get('available_bytes')
        now=self.clock()
        if write and isinstance(available,(int,float)) and available<=5_000_000_000 and (self.last_near is None or now-self.last_near>=15):
            self.last_near=now
            self._append({'event':'near_headroom','snapshot':snapshot})
        return snapshot
    def dump(self,reason):
        # reason can include a full metrics row; keep the diagnostic header bounded.
        return self._append({'event':'resource_stop','reason':str(reason)[:4096],'snapshots':list(self.ring)})
