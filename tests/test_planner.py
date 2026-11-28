import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from planner import Planner
from supervisor import Supervisor
from test_supervisor import FakeServices

class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.t=0
        self.p=Planner(self.root/'planner.json',lambda:self.t)
    def tearDown(self):self.tmp.cleanup()
    def block(self,id='a',plan='check',mode='timed',minutes=1,**kw):return dict(id=id,plan=plan,mode=mode,minutes=minutes,**kw)
    def test_clock_pause_restart_preserves_remaining_time(self):
        self.p.configure([self.block()],{'check'},set());self.p.play();self.t=30;self.p.pause()
        self.t=900;self.p.play();self.t=929;self.assertFalse(self.p.expired());self.t=930;self.assertTrue(self.p.expired())
        self.p.snapshot();restored=Planner(self.p.path,lambda:self.t)
        self.assertFalse(restored.data['running']);self.assertEqual(restored.data['elapsed_seconds'],60)
    def test_zero_and_typed_values_above_slider_range(self):
        for minutes in [0,120,121,1441,10000]:
            self.p.configure([self.block(minutes=minutes)],{'check'},set())
            self.assertEqual(self.p.current()['minutes'],minutes)
        self.p.configure([self.block(minutes=0)],{'check'},set());self.p.play()
        self.assertTrue(self.p.expired())
        self.p.pause()
        for minutes in [-1,1.5,True]:
            with self.assertRaises(ValueError):self.p.configure([self.block(minutes=minutes)],{'check'},set())
    def test_cooling_block_unloads_model_and_continues_after_timer(self):
        s=self.supervisor();s.flow=s.load_flow('check');s.flow.create('check');s.services.live=True
        s.planner.configure([self.block(plan='pause'),self.block('b')],{'check'},set())
        s.planner.clock=lambda:self.t;s.planner.play();s.start_planner_block()
        self.assertEqual(s.state['status'],'Cooling off');self.assertFalse(s.services.alive())
        self.t=59;s.tick_planner();self.assertEqual(s.planner.data['index'],0)
        self.t=60;s.tick_planner();self.assertEqual(s.planner.data['index'],1)
        self.assertEqual(s.state['status'],'Running');self.assertTrue(s.services.alive())
    def test_pause_block_requires_duration(self):
        with self.assertRaises(ValueError):self.p.configure([self.block(plan='pause',mode='until_finished')],set(),set())
    def test_validation_is_atomic(self):
        self.p.configure([self.block()],{'check'},set());before=self.p.path.read_bytes()
        for blocks in [[self.block(),self.block()], [self.block(plan='unknown')], [self.block(minutes=float('nan'))], [self.block(plan='personal',idea_id='missing')]]:
            with self.assertRaises(ValueError):self.p.configure(blocks,{'check','personal'},set())
            self.assertEqual(self.p.path.read_bytes(),before)
    def test_completed_queue_play_restarts_from_first(self):
        self.p.configure([self.block()],{'check'},set());self.p.play();self.p.request_advance();self.p.advance()
        self.assertFalse(self.p.data['running']);self.assertIsNone(self.p.current());self.p.play();self.assertEqual(self.p.current()['id'],'a')
    def supervisor(self):
        with patch('supervisor.Services',FakeServices):s=Supervisor(self.root/'home',{'workspace':str(self.root/'workspace'),'runtime':str(self.root/'runtime')})
        s.awake=lambda *_:None
        return s
    def test_skip_waits_for_save_then_starts_next_block(self):
        s=self.supervisor();s.planner.configure([self.block(),self.block('b')],{'check'},set());s.planner.play()
        s.state.update(status='Running',plan='check');s.flow=s.load_flow('check');s.flow.create('check');s.services.live=True
        s.batch={'jobs':[]};s.command({'action':'planner_skip'});s.tick_planner()
        self.assertEqual(s.planner.data['index'],0);self.assertTrue(s.want_pause)
        s.batch=None;s.tick_planner();self.assertEqual(s.planner.data['index'],1);self.assertEqual(s.state['status'],'Running')
    def test_until_finished_intercepts_incubator_rollover(self):
        s=self.supervisor();s.planner.configure([self.block(plan='incubator',mode='until_finished')],{'incubator'},set());s.planner.play()
        s.flow.data={'project':str(self.root),'jobs':[],'mode':'incubator'};s.flow.complete=Mock(return_value=True);s.flow.next_cycle=Mock()
        s.state['status']='Running';s.tick_planner()
        s.flow.next_cycle.assert_not_called();self.assertEqual(s.state['status'],'Paused');self.assertFalse(s.planner.data['running'])
    def test_timed_incubator_continues_cycles_before_deadline(self):
        s=self.supervisor();s.planner.configure([self.block(plan='incubator')],{'incubator'},set());s.planner.play()
        s.flow.data={'project':str(self.root),'jobs':[],'mode':'incubator'};s.flow.complete=Mock(return_value=True);s.state['status']='Running'
        s.tick_planner();self.assertEqual(s.planner.data['index'],0);self.assertTrue(s.planner.data['running'])
    def test_error_and_shutdown_never_advance(self):
        s=self.supervisor();s.planner.configure([self.block(),self.block('b')],{'check'},set());s.planner.play();s.planner.request_advance()
        s.state['status']='Needs attention';s.tick_planner();self.assertFalse(s.planner.data['running']);self.assertEqual(s.planner.data['index'],0)
        s.planner.play();s.command({'action':'shutdown'});self.assertFalse(s.planner.data['running']);self.assertEqual(s.planner.data['index'],0)
    def test_timer_does_not_interrupt_active_stage(self):
        s=self.supervisor();s.flow=s.load_flow('check');s.flow.create('check');s.state['status']='Running';s.services.live=True
        s.planner.configure([self.block(),self.block('b')],{'check'},set());s.planner.clock=lambda:self.t;s.planner.play();s.batch={'jobs':[]}
        self.t=61;s.tick_planner();self.assertEqual(s.planner.data['index'],0);self.assertEqual(s.state['status'],'Pausing');self.assertTrue(s.planner.data['pending_advance'])
    def test_corrupt_saved_timer_does_not_crash(self):
        self.p.path.write_text(json.dumps({'blocks':[],'index':'bad','elapsed_seconds':None}));p=Planner(self.p.path);self.assertFalse(p.data['running']);self.assertEqual(p.data['index'],0)

if __name__=='__main__':unittest.main()
