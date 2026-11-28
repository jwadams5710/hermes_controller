"""System-memory budget throttling; no inference that freezing frees memory."""
import os,signal,time
FLOOR=2_000_000_000
def admission_delay(level):
    """Spacing between completed procedures; does not discard or skip work."""
    return {'normal':0,'optimal':0,'watch':0,'slight':2,'medium':5,
            'heavy':10,'extreme':20,'recovering':5,'frozen':None,'emergency':None}.get(level,0)

class MemoryPolicy:
    def __init__(self):
        self.frozen_at=None;self.recovery_since=None;self.ramp_started=None
    def evaluate(self,total,available,reserve,now):
        if reserve<FLOOR or reserve>=total:raise ValueError('Free RAM reserve must be at least 2 GB and below physical RAM')
        ratio=max(0,(total-available)/(total-reserve))
        def result(level,duty,stop=False):return {'level':level,'duty':duty,'stop':stop,'budget_used':ratio}
        if available<=FLOOR:return result('emergency',0,True)
        if available<reserve:
            if self.frozen_at is None:self.frozen_at=now
            self.recovery_since=None;self.ramp_started=None
            return result('frozen',0,now-self.frozen_at>=10)
        if self.frozen_at is not None:
            # A transient spike must not send the model straight back to full speed.
            if available<reserve+500_000_000:self.recovery_since=None
            elif self.recovery_since is None:self.recovery_since=now
            if self.recovery_since is None or now-self.recovery_since<5:
                return result('frozen',0,now-self.frozen_at>=10)
            self.frozen_at=None;self.recovery_since=None;self.ramp_started=now
        level,duty=next(((name,duty) for threshold,name,duty in [(1,'extreme',.1),(.99,'heavy',.3),(.97,'medium',.6),(.95,'slight',.85),(.90,'watch',1),(.85,'optimal',1)] if ratio>=threshold),('normal',1))
        if self.ramp_started is not None:
            elapsed=now-self.ramp_started
            if elapsed<30:
                cap=.3 if elapsed<10 else (.6 if elapsed<20 else .85)
                if duty>cap:return result('recovering',cap)
            else:self.ramp_started=None
        return result(level,duty)

class ProcessThrottle:
    """Signal only supplied owned PID/birth pairs, never the monitor or desktop."""
    def __init__(self,birth,send=os.kill):self.birth=birth;self.send=send;self.suspended={}
    def resume(self):
        for pid,identity in list(self.suspended.items()):
            if self.birth(pid)==identity:
                try:self.send(pid,signal.SIGCONT)
                except ProcessLookupError:pass
            self.suspended.pop(pid,None)
    def freeze(self,owned):
        for pid,identity in list(owned.items()):
            if pid<=1 or pid==os.getpid() or identity is None or self.birth(pid)!=identity:continue
            try:self.send(pid,signal.SIGSTOP);self.suspended[pid]=identity
            except ProcessLookupError:pass
    def wait(self,owned,duty,stopping,duration=3):
        # Short bounded pulses reduce submissions and CPU work, not retained allocations.
        if duty==0:
            self.freeze(owned);time.sleep(duration);return
        self.resume()
        deadline=time.monotonic()+duration
        try:
            while not stopping() and time.monotonic()<deadline:
                time.sleep(min(duty,max(0,deadline-time.monotonic())))
                if duty<1 and not stopping():
                    self.freeze(owned);time.sleep(min(1-duty,max(0,deadline-time.monotonic())));self.resume()
        finally:self.resume()
