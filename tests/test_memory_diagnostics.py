import ast
import ctypes
import datetime as dt
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from memory_diagnostics import MemoryDiagnostics,NativeProcessSampler

class MemoryDiagnosticTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def row(self,available=6_000_000_000):return {'time':'2026-11-04T12:00:00+00:00','available_bytes':available,'pressure_free_pct':30,'ai_physical_footprint_bytes':8_000_000_000,'stop_triggers':[]}
    def test_growth_uses_same_birth_and_top_ten_bounds(self):
        samples=[[{'pid':i,'birth':1000+i,'name':f'process-{i}','footprint_bytes':i*100} for i in range(2,22)],
                 [{'pid':i,'birth':9999 if i==21 else 1000+i,'name':f'process-{i}','footprint_bytes':i*200} for i in range(2,22)]]
        diag=MemoryDiagnostics(self.root/'evidence.jsonl',sampler=lambda:samples.pop(0))
        diag.observe(self.row(),{'Pages free':100},4096)
        second=diag.observe(self.row(),{'Pages free':99},4096)
        self.assertEqual(len(second['top_processes']),10);self.assertEqual(len(second['top_increases']),10)
        self.assertEqual(second['top_increases'][0]['pid'],20)
        self.assertEqual(second['top_increases'][0]['increase_bytes'],2000)
        self.assertNotIn(21,[p['pid'] for p in second['top_increases']])
    def test_ring_preserves_raw_vm_keys_and_twenty_recent_snapshots(self):
        diag=MemoryDiagnostics(self.root/'evidence.jsonl',sampler=lambda:[])
        for i in range(30):diag.observe(dict(self.row(),time=str(i)),{'Pages inactive':i,'Pages occupied by compressor':5,'Pageouts':9},16384)
        self.assertEqual(len(diag.ring),20);self.assertEqual(diag.ring[0]['time'],'10')
        self.assertEqual(diag.ring[-1]['vm_counts'],{'Pages inactive':29,'Pages occupied by compressor':5,'Pageouts':9})
        self.assertEqual(diag.ring[-1]['page_bytes'],16384)
        self.assertTrue(diag.dump('resource test'))
        logged=json.loads(diag.path.read_text());self.assertEqual(logged['event'],'resource_stop');self.assertEqual(len(logged['snapshots']),20)
    def test_near_headroom_events_throttled_to_fifteen_seconds(self):
        times=iter([0,3,14,15,29,30]);diag=MemoryDiagnostics(self.root/'evidence.jsonl',sampler=lambda:[],clock=lambda:next(times))
        for _ in range(6):diag.observe(self.row(5_000_000_000),{},4096)
        self.assertEqual(len(diag.path.read_text().splitlines()),3)
    def test_rotation_keeps_only_current_and_one_backup(self):
        diag=MemoryDiagnostics(self.root/'evidence.jsonl',sampler=lambda:[],max_bytes=160)
        for i in range(9):self.assertTrue(diag._append({'event':'fixture','text':'x'*60,'number':i}))
        self.assertLessEqual(diag.path.stat().st_size,160)
        self.assertLessEqual(diag.path.with_name(diag.path.name+'.1').stat().st_size,160)
        self.assertEqual({p.name for p in self.root.iterdir()},{'evidence.jsonl','evidence.jsonl.1'})
    def test_diagnostic_io_or_sampler_failure_is_nonfatal(self):
        diag=MemoryDiagnostics(self.root/'evidence.jsonl',sampler=lambda:(_ for _ in ()).throw(OSError('process vanished')))
        with patch('memory_diagnostics.os.replace',side_effect=OSError('disk unavailable')):
            diag.path.write_text('x'*2000);diag.max_bytes=1000
            snapshot=diag.observe(self.row(4_000_000_000),{'Pages free':1},4096)
            self.assertEqual(snapshot['sampler_error'],'OSError');self.assertFalse(diag.dump('resource test'));self.assertEqual(diag.last_error,'OSError')
        self.assertEqual(len(diag.ring),1)
    def test_native_enumeration_uses_byte_count_and_rusage_offsets(self):
        calls=[]
        class FakeLib:
            def proc_listpids(self,kind,info,buffer,size):
                for i,pid in enumerate((101,102,103,104)):buffer[i]=pid
                return 8 # exactly TWO PIDs, not eight PIDs
            def proc_pid_rusage(self,pid,flavor,buffer):
                calls.append(pid);address=ctypes.addressof(buffer._obj)
                ctypes.memmove(address+72,(pid*10).to_bytes(8,'little'),8)
                ctypes.memmove(address+80,(pid+1000).to_bytes(8,'little'),8);return 0
            def proc_name(self,pid,buffer,size):ctypes.memmove(buffer,b'fixture\0',8);return 7
        processes=NativeProcessSampler(pid_limit=4,lib=FakeLib())()
        self.assertEqual(calls,[101,102]);self.assertEqual(processes[0],{'pid':101,'birth':1101,'name':'fixture','footprint_bytes':1010})
    def test_guard_shutdown_still_finishes_if_diagnostic_dump_raises(self):
        source=Path(__file__).resolve().parents[1]/'runtime_guard.py';tree=ast.parse(source.read_text())
        stop=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='stop')
        events=[];server=SimpleNamespace(pid=20,poll=lambda:1,wait=lambda timeout:events.append('reaped'))
        scope={'throttle':SimpleNamespace(resume=lambda:None),'stopping':False,'ai_footprint':lambda:0,'ROOT':self.root,'dt':dt,'json':json,'Path':Path,
               'gateway':None,'known':{20:120},'birth':lambda _:120,'os':SimpleNamespace(kill=lambda pid,sig:events.append(sig)),
               'signal':signal,'time':SimpleNamespace(sleep=lambda _:None),'server':server,'subprocess':subprocess,
               'diagnostics':SimpleNamespace(dump=lambda _:(_ for _ in ()).throw(OSError('disk unavailable')))}
        exec(compile(ast.Module(body=[stop],type_ignores=[]),str(source),'exec'),scope)
        scope['stop']('resource ceiling: fixture')
        self.assertEqual(events,[signal.SIGTERM,signal.SIGKILL,'reaped']);self.assertTrue(scope['stopping'])
    def test_hard_cap_stops_before_process_sampling_and_records_exact_triggers(self):
        source=Path(__file__).resolve().parents[1]/'runtime_guard.py';tree=ast.parse(source.read_text())
        loop=next(n for n in ast.walk(tree) if isinstance(n,ast.While) and any(isinstance(x,ast.Assign) and any(isinstance(t,ast.Subscript) and isinstance(t.value,ast.Name) and t.value.id=='row' and isinstance(t.slice,ast.Constant) and t.slice.value=='thresholds' for t in x.targets) for x in n.body))
        start=next(i for i,n in enumerate(loop.body) if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Subscript) and isinstance(n.targets[0].value,ast.Name) and n.targets[0].value.id=='row')
        events=[];row=self.row();observes=[]
        scope={'decision':{'stop':False},'reserve':4_000_000_000,'FLOOR':2_000_000_000,'row':row,'args':SimpleNamespace(max_ai_bytes=18_000_000_000),'allocation':21_000_000_000,'physical':1,
               'available':6_000_000_000,'pct':30,'metrics':SimpleNamespace(write=lambda _:None),'json':json,'bad':0,
               'diagnostics':SimpleNamespace(observe=lambda *a,**kw:observes.append(kw)),'counts':{},'page':4096,
               'stop':lambda reason:events.append(reason),'time':SimpleNamespace(sleep=lambda _:None)}
        segment=ast.While(test=ast.Constant(True),body=loop.body[start:],orelse=[])
        exec(compile(ast.fix_missing_locations(ast.Module(body=[segment],type_ignores=[])),str(source),'exec'),scope)
        self.assertEqual(observes,[{'sample_processes':False,'write':False}]);self.assertEqual(len(events),1)
        self.assertEqual(row['stop_triggers'],['ai_soft_ceiling_exceeded','ai_hard_above_20gb'])

if __name__=='__main__':unittest.main()
