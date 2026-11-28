import ast
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from resource_roots import registered_roots

class ResourceRootTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.home=Path(self.tmp.name)
        self.identities={101:1001,102:1002,103:1003,104:1004}
    def tearDown(self):self.tmp.cleanup()
    def save(self,state,client=None):
        (self.home/'state.json').write_text(json.dumps(state))
        if client is not None:(self.home/'client.json').write_text(json.dumps(client))
    def test_controller_and_ui_are_measured_but_only_helper_is_stoppable(self):
        self.save({'backend_pid':101,'backend_birth':1001,'worker_pid':102,'worker_birth':1002,'ui_pid':103,'ui_birth':1003},{'pid':104,'birth':1004})
        measured,stoppable=registered_roots(self.home,self.identities.get)
        self.assertEqual(measured,{101,102,103,104});self.assertEqual(stoppable,{102})
    def test_reused_pid_and_bad_identity_cannot_grant_accounting_or_stop(self):
        self.save({'backend_pid':101,'backend_birth':999,'worker_pid':102,'worker_birth':999,'ui_pid':True,'ui_birth':1003},{'pid':104,'birth':None})
        self.assertEqual(registered_roots(self.home,self.identities.get),(set(),set()))
    def test_guard_and_gui_cannot_be_marked_stoppable_by_duplicate_role(self):
        self.save({'backend_pid':101,'backend_birth':1001,'worker_pid':101,'worker_birth':1001})
        measured,stoppable=registered_roots(self.home,self.identities.get)
        self.assertEqual(measured,{101});self.assertFalse(stoppable)
        self.save({'worker_pid':os.getpid(),'worker_birth':777})
        measured,stoppable=registered_roots(self.home,lambda _:777)
        self.assertEqual(measured,{os.getpid()});self.assertFalse(stoppable)
    def test_malformed_state_does_not_hide_valid_gui_client(self):
        (self.home/'state.json').write_text('not JSON')
        (self.home/'client.json').write_text(json.dumps({'pid':104,'birth':1004}))
        self.assertEqual(registered_roots(self.home,self.identities.get),({104},set()))
    def test_unavailable_birth_probe_grants_nothing(self):
        self.save({'worker_pid':102,'worker_birth':1002})
        def unavailable(_):raise OSError('process disappeared')
        self.assertEqual(registered_roots(self.home,unavailable),(set(),set()))
    def test_guard_accounts_overlapping_trees_once_and_preserves_control_processes(self):
        # Compile only the guard's sampling seam; importing its CLI would start services.
        source=Path(__file__).resolve().parents[1]/'runtime_guard.py'
        tree=ast.parse(source.read_text());function=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='ai_footprint')
        graph={10:{20,30},20:{21},30:set(),40:{10,50,60},50:{51},60:set(),70:{40}}
        def descendants(roots):
            seen=set();pending=list(roots)
            while pending:
                p=pending.pop()
                if p not in seen:seen.add(p);pending.extend(graph.get(p,set()))
            return seen
        known={40:1040,60:1060} # Earlier bad role records must not retain cancellation authority.
        scope={'registered_roots':lambda *_:({40,50,60,70},{50}),'CONTROL_HOME':self.home,
               'birth':lambda pid:1000+pid,'server':SimpleNamespace(pid=20),'gateway':SimpleNamespace(pid=30),
               'os':SimpleNamespace(getpid=lambda:10),'descendants':descendants,'known':known,'footprint':lambda pid:pid}
        exec(compile(ast.Module(body=[function],type_ignores=[]),str(source),'exec'),scope)
        self.assertEqual(scope['ai_footprint'](),sum({10,20,21,30,40,50,51,60,70}))
        self.assertEqual(set(known),{20,21,30,50,51})

if __name__=='__main__':unittest.main()
