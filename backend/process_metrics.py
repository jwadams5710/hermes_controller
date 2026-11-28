"""Darwin child enumeration without spawning fragile system-wide ps probes."""
import ctypes

LIB=ctypes.CDLL('/usr/lib/libproc.dylib')
LIB.proc_listchildpids.argtypes=[ctypes.c_int,ctypes.c_void_p,ctypes.c_int]
LIB.proc_listchildpids.restype=ctypes.c_int

def descendants(roots):
    seen=set(roots);pending=list(roots)
    while pending:
        parent=pending.pop();buffer=(ctypes.c_int*4096)()
        count=LIB.proc_listchildpids(parent,buffer,ctypes.sizeof(buffer))
        if count<0:continue
        for child in list(buffer)[:min(count,4096)]:
            if child>0 and child not in seen:
                seen.add(child);pending.append(child)
    return seen

class MonitorHealth:
    def __init__(self):self.failures=0
    def failed(self):
        self.failures+=1
        return self.failures>=3
    def succeeded(self):self.failures=0
