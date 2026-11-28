"""Durable, checkpoint-boundary plan queue; never bypasses workflow approval gates."""
import math,time
from workflow import atomic
from services import read_json

class Planner:
    def __init__(self,path,clock=time.monotonic):
        self.path=path;self.clock=clock
        saved=read_json(path,{}) or {}
        if not isinstance(saved,dict):saved={}
        if not isinstance(saved.get('blocks',[]),list):saved={}
        if not isinstance(saved.get('index',0),int) or isinstance(saved.get('index',0),bool) or not 0<=saved.get('index',0)<=len(saved.get('blocks',[])):saved={}
        elapsed=saved.get('elapsed_seconds',0)
        if isinstance(elapsed,bool) or not isinstance(elapsed,(int,float)) or not math.isfinite(elapsed) or elapsed<0:saved['elapsed_seconds']=0
        self.data={'blocks':saved.get('blocks',[]),'index':saved.get('index',0),'elapsed_seconds':saved.get('elapsed_seconds',0),'pending_advance':saved.get('pending_advance',False),'running':False,'error':''}
        self.last=None;self.save()
    def save(self):atomic(self.path,self.data)
    def snapshot(self):
        self.accrue();self.save();return dict(self.data)
    def configure(self,blocks,plans,ideas):
        if self.data['running']:raise ValueError('Pause the planner before editing blocks')
        if not isinstance(blocks,list) or len(blocks)>30:raise ValueError('Use at most 30 planner blocks')
        clean=[];seen=set()
        for b in blocks:
            if not isinstance(b,dict):raise ValueError('Invalid planner block')
            identifier=b.get('id');plan=b.get('plan');mode=b.get('mode')
            if not isinstance(identifier,str) or not identifier or len(identifier)>100 or identifier in seen:raise ValueError('Planner block IDs must be unique')
            if plan!='pause' and plan not in plans:raise ValueError('Choose an available plan for every block')
            if mode not in ('timed','until_finished'):raise ValueError('Choose a time limit or Until finished')
            if plan=='pause' and mode!='timed':raise ValueError('Pause blocks require a duration')
            minutes=b.get('minutes',60)
            if isinstance(minutes,bool) or not isinstance(minutes,(int,float)) or not math.isfinite(minutes) or not 0<=minutes<=9_223_372_036_854_775_807 or int(minutes)!=minutes:raise ValueError('Block time must be a nonnegative whole number of minutes')
            row={'id':identifier,'plan':plan,'mode':mode,'minutes':minutes}
            if plan=='personal':
                if b.get('idea_id') not in ideas:raise ValueError('Choose a saved personal idea')
                row['idea_id']=b['idea_id']
            clean.append(row);seen.add(identifier)
        if clean!=self.data['blocks']:self.data.update(blocks=clean,index=0,elapsed_seconds=0,pending_advance=False,error='')
        self.save()
    def current(self):
        i=self.data['index'];blocks=self.data['blocks']
        return blocks[i] if 0<=i<len(blocks) else None
    def play(self):
        if not self.data['blocks']:raise ValueError('Add a planner block first')
        if self.data['running']:return
        if self.current() is None:self.data.update(index=0,elapsed_seconds=0,pending_advance=False)
        self.data.update(running=True,error='');self.last=self.clock();self.save()
    def accrue(self):
        now=self.clock()
        if self.data['running'] and self.last is not None:self.data['elapsed_seconds']+=max(0,now-self.last)
        self.last=now if self.data['running'] else None
    def pause(self,error=''):
        self.accrue();self.data.update(running=False,error=error);self.last=None;self.save()
    def request_advance(self):self.data['pending_advance']=True;self.save()
    def expired(self):
        self.accrue();b=self.current()
        return bool(b and b['mode']=='timed' and self.data['elapsed_seconds']>=b['minutes']*60)
    def advance(self):
        self.data.update(index=self.data['index']+1,elapsed_seconds=0,pending_advance=False);self.last=self.clock()
        if self.current() is None:self.data['running']=False;self.last=None
        self.save()
