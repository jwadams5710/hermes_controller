import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from supervisor import Supervisor

class FakeServices:
    def __init__(self,*_):self.live=False;self.active_count=0;self.calls=[]
    def resume(self):self.calls.append('resume');self.live=True
    def pause(self):self.calls.append('pause')
    def start(self):self.live=True
    def shutdown(self):self.calls.append('shutdown');self.live=False
    def alive(self):return self.live
    def active(self):return {'active_count':self.active_count}
    def metrics(self):return {}

class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        with patch('supervisor.Services',FakeServices):self.s=Supervisor(root/'home',{'workspace':str(root/'workspace'),'runtime':str(root/'runtime')})
        self.s.awake=lambda *_:None
        self.s.flow=self.s.load_flow('check');self.s.flow.create('check');self.s.state['plan']='check';self.s.state['status']='Running';self.s.services.live=True
    def test_incubator_rollover_respects_pause_and_other_plan_completion(self):
        from unittest.mock import Mock
        self.s.flow.complete=Mock(return_value=True)
        self.s.flow.data['mode']='incubator';self.s.flow.next_cycle=Mock(return_value='old-cycle')
        self.s.tick();self.s.flow.next_cycle.assert_called_once()
        self.s.flow.next_cycle.reset_mock();self.s.want_pause=True;self.s.state['status']='Pausing'
        self.s.tick();self.s.flow.next_cycle.assert_not_called();self.assertEqual(self.s.state['status'],'Paused')
        self.s.want_pause=False;self.s.state['status']='Running';self.s.flow.data['mode']='check'
        self.s.tick();self.s.flow.next_cycle.assert_not_called();self.assertEqual(self.s.state['status'],'Plan complete')
    def test_start_retries_saved_error_without_repeating_completed_job(self):
        first,second=self.s.flow.data['jobs'];first['status']='completed';second.update(status='error',attempts=1)
        self.s.flow.save();self.s.command({'action':'start','plan':'check'})
        self.assertEqual(self.s.flow.data['jobs'][0]['status'],'completed')
        self.assertEqual(self.s.flow.data['jobs'][1]['status'],'pending')
    def test_running_without_runnable_work_reports_attention(self):
        for job in self.s.flow.data['jobs']:job.update(status='error',attempts=3)
        self.s.tick();self.assertEqual(self.s.state['status'],'Needs attention')
    def test_memory_throttle_limits_assignments_without_launching_empty_batch(self):
        from unittest.mock import Mock
        self.s.flow.data['jobs']=[{'id':str(i),'stage':'check_math','status':'pending','round':1} for i in range(2)]
        self.s.settings['max_active_workers']=2
        self.s.services.metrics=lambda:{'throttle':{'level':'medium'}}
        self.assertEqual(len(self.s.jobs_for_batch()),1)
        self.s.services.metrics=lambda:{'throttle':{'level':'heavy'}}
        self.assertEqual(self.s.jobs_for_batch(),[])
        self.s.flow.task=Mock(side_effect=AssertionError('Must not launch an empty batch'))
        self.s.launch();self.s.flow.task.assert_not_called()
    def test_personal_submission_and_selection_do_not_overwrite_other_plan(self):
        original=self.s.flow.path.read_bytes()
        self.s.state.update(status='Stopped',active=False)
        self.s.command({'id':'personal-new','action':'personal_submit','idea_id':'new','text':'Design a low-maintenance garden','title':'Garden Plan','jurisdiction':'Unknown','run':False})
        self.assertEqual(self.s.state['personal_error'],'');self.assertEqual(self.s.state['plan'],'personal')
        identifier=self.s.state['personal_idea_id'];self.assertTrue(identifier.startswith('idea-'))
        self.assertEqual(self.s.flow.pending()[0]['stage'],'research_part')
        self.assertEqual(len(self.s.flow.pending()),2)
        self.assertEqual((self.s.home/'workflow-check.json').read_bytes(),original)
        self.s.command({'id':'personal-select','action':'personal_select','idea_id':identifier})
        self.assertEqual(self.s.state['personal_request_id'],'personal-select')
        self.assertEqual(self.s.state['status'],'Stopped');self.assertFalse(self.s.state['active'])
    def test_personal_submit_rejects_switch_during_active_work(self):
        self.s.state['active']=True
        self.s.command({'id':'busy','action':'personal_submit','idea_id':'new','text':'An idea','run':False})
        self.assertIn('Pause or Safe Shutdown',self.s.state['personal_error'])
    def tearDown(self):self.tmp.cleanup()
    def test_invalid_brainstorm_retries_once_then_exposes_stable_issue(self):
        self.s.flow.data.update(mode='incubator', jobs=[])
        self.s.flow.add('brainstorm')
        job = self.s.flow.data['jobs'][0]
        draft = {'status':'completed','summary':json.dumps({'report':'Incomplete batch','ideas':[]})}
        for attempts in (1,2):
            job.update(status='running',attempts=attempts)
            self.s.batch = {'jobs':[job],'results':[draft]}
            self.s.finish(0)
            if attempts == 1:
                self.assertEqual(job['status'],'pending')
                self.assertEqual(self.s.state['status'],'Running')
                self.assertNotIn('workflow_issue',self.s.state)
        self.assertEqual(job['status'],'error')
        self.assertEqual(self.s.state['status'],'Needs attention')
        issue = self.s.state['workflow_issue'].copy()
        self.assertTrue(issue['can_continue'])
        self.assertIn('Brainstorming stopped',issue['message'])
        self.s.save()
        self.assertEqual(self.s.state['workflow_issue'],issue)

    def test_unqualified_incubator_failure_keeps_other_idea_runnable(self):
        self.s.flow.data.update(mode='incubator', jobs=[])
        self.s.flow.add('viability', 1)
        self.s.flow.add('viability', 2)
        failed, other = self.s.flow.data['jobs']
        failed['status'] = 'running'
        result = {'report': 'An unverified assessment. ' * 20, 'sources': []}
        self.s.batch = {'jobs': [failed], 'results': [{'status': 'completed', 'summary': json.dumps(result)}]}
        self.s.finish(0)
        self.assertEqual(failed['status'], 'skipped')
        self.assertIn('fetched source', failed['skip_reason'])
        self.assertEqual(self.s.state['status'], 'Running')
        self.assertEqual(self.s.flow.pending(), [other])
        other['status'] = 'completed'
        self.assertTrue(self.s.flow.complete())

    def test_memory_stop_is_not_misreported_as_a_verification_failure(self):
        import datetime,time
        job=self.s.flow.data['jobs'][0];job['status']='running'
        self.s.batch={'jobs':[job],'results':[{'status':'interrupted'}],'wall_started':time.time()-10}
        self.s.services.live=False
        runtime=Path(self.s.config['runtime']);runtime.mkdir(exist_ok=True)
        (runtime/'guard-stop.json').write_text(json.dumps({'time':datetime.datetime.now(datetime.timezone.utc).isoformat(),'reason':'resource ceiling: '+json.dumps({'available_bytes':3800000000,'ai_physical_footprint_bytes':11000000000})}))
        self.s.finish(0)
        self.assertEqual(job['status'],'interrupted')
        self.assertEqual(self.s.state['status'],'Shutting down')
        self.assertIn('3.80 GB',self.s.state['detail'])
        self.assertIsNotNone(self.s.shutdown_at)
    def test_stop_record_arriving_after_worker_failure_is_reconciled(self):
        import datetime,time
        job=self.s.flow.data['jobs'][0];job['status']='running'
        self.s.batch={'jobs':[job],'results':[{'status':'interrupted'}],'wall_started':time.time()-10}
        self.s.finish(0);self.assertEqual(job['status'],'error')
        runtime=Path(self.s.config['runtime']);runtime.mkdir(exist_ok=True)
        (runtime/'guard-stop.json').write_text(json.dumps({'time':datetime.datetime.now(datetime.timezone.utc).isoformat(),'reason':'resource ceiling: '+json.dumps({'available_bytes':3100000000,'ai_physical_footprint_bytes':11500000000})}))
        self.s.services.live=False;self.s.tick()
        self.assertEqual(job['status'],'interrupted');self.assertIn('Memory protection',self.s.state['detail'])
        self.s.tick();self.assertEqual(self.s.state['status'],'Safe to close');self.assertIn('3.10 GB',self.s.state['detail'])
    def test_stop_record_wins_while_guard_is_still_alive(self):
        import datetime,time
        job=self.s.flow.data['jobs'][0];job['status']='running'
        self.s.batch={'jobs':[job],'results':[{'status':'interrupted'}],'wall_started':time.time()-10}
        self.s.services.live=True
        runtime=Path(self.s.config['runtime']);runtime.mkdir(exist_ok=True)
        (runtime/'guard-stop.json').write_text(json.dumps({'time':datetime.datetime.now(datetime.timezone.utc).isoformat(),'reason':'resource ceiling: '+json.dumps({'available_bytes':3100000000,'ai_physical_footprint_bytes':11500000000})}))
        self.s.finish(0)
        self.assertEqual(self.s.state['status'],'Shutting down');self.assertEqual(job['status'],'interrupted')
        self.s.finish_shutdown();self.assertIn('3.10 GB',self.s.state['detail'])
    def test_old_stop_record_does_not_taint_a_new_run(self):
        import datetime,time
        self.s.state['run_started']=time.time()+10
        self.s.batch={'wall_started':time.time()-10}
        runtime=Path(self.s.config['runtime']);runtime.mkdir(exist_ok=True)
        (runtime/'guard-stop.json').write_text(json.dumps({'time':datetime.datetime.now(datetime.timezone.utc).isoformat(),'reason':'resource ceiling: '+json.dumps({'available_bytes':3100000000,'ai_physical_footprint_bytes':11500000000})}))
        self.assertIsNone(self.s.memory_stop_reason())
    def test_guard_stop_cancels_retries_instead_of_waiting_for_stage_timeout(self):
        import time
        self.s.batch={'jobs':[],'started':time.monotonic(),'limit':1800}
        self.s.services.live=False;self.s.tail_workers=lambda:None
        self.s.tick()
        self.assertEqual(self.s.state['status'],'Shutting down')
        self.assertIsNotNone(self.s.shutdown_at)
        self.s.tick()
        self.assertEqual(self.s.state['status'],'Safe to close')
    def test_shutdown_cancels_native_helper_descendants(self):
        import os,subprocess,time
        from services import birth
        record=self.s.home/'child.pid'
        code='import subprocess,pathlib,time; p=subprocess.Popen(["/bin/sleep","90"]); pathlib.Path('+repr(str(record))+').write_text(str(p.pid)); time.sleep(90)'
        process=subprocess.Popen([sys.executable,'-c',code]);self.s.process=process
        try:
            for _ in range(100):
                if record.exists():break
                time.sleep(.02)
            child_pid=int(record.read_text());identity=birth(child_pid)
            self.s.finish_shutdown()
            self.assertIsNotNone(process.returncode)
            for _ in range(100):
                if birth(child_pid)!=identity:break
                time.sleep(.02)
            self.assertNotEqual(birth(child_pid),identity)
        finally:
            if process.poll() is None:process.kill();process.wait(timeout=3)
            if record.exists():
                try:os.kill(int(record.read_text()),9)
                except ProcessLookupError:pass
    def test_pitch_and_normal_stages_do_not_share_a_timing_batch(self):
        self.s.settings['max_active_workers']=2
        self.s.flow.data['jobs']=[{'stage':'viability','status':'pending'},{'stage':'pitch','status':'pending'}]
        self.assertEqual([j['stage'] for j in self.s.jobs_for_batch()],['viability'])
        self.s.flow.data['jobs']=[{'stage':'viability','status':'pending'},{'stage':'viability','status':'pending'}]
        self.assertEqual(len(self.s.jobs_for_batch()),2)
    def test_settings_persist_and_update_running_batch_without_starting_services(self):
        self.s.batch={'jobs':[{'stage':'pitch'}],'limit':1800}
        self.s.command({'id':'preferences-one','action':'settings','settings':{'version':1,'normal_minutes':45,'pitch_minutes':90}})
        self.assertEqual(self.s.batch['limit'],5400)
        self.assertEqual(self.s.state['settings_request_id'],'preferences-one')
        self.assertTrue(all('Settings saved' in w['logs'][-1]['message'] for w in self.s.state['workers']))
        with patch('supervisor.Services',FakeServices):restored=Supervisor(self.s.home,self.s.config)
        self.assertEqual(restored.settings['normal_minutes'],45)
        self.assertEqual(restored.settings['pitch_minutes'],90)
        self.assertEqual(restored.services.calls,[])
    def test_invalid_settings_do_not_pause_or_change_the_active_plan(self):
        self.s.command({'id':'invalid','action':'settings','settings':{'version':1,'normal_minutes':0,'pitch_minutes':30}})
        self.assertEqual(self.s.state['status'],'Running')
        self.assertFalse(self.s.want_pause)
        self.assertEqual(self.s.settings['normal_minutes'],10)
        self.assertTrue(self.s.state['settings_error'])
        self.assertFalse((self.s.home/'settings.json').exists())
    def test_saved_shorter_limit_uses_elapsed_time_in_timeout_enforcement(self):
        import time
        self.s.batch={'jobs':[{'stage':'custom'}],'limit':600,'started':time.monotonic()-120}
        self.s.tail_workers=lambda:None
        self.s.command({'id':'shorten','action':'settings','settings':{'version':1,'normal_minutes':1,'pitch_minutes':30}})
        self.s.tick()
        self.assertTrue(self.s.want_pause)
        self.assertIsNotNone(self.s.shutdown_at)
    def test_export_failure_during_recovery_preserves_controller_and_job(self):
        job=self.s.flow.data['jobs'][0];job['status']='running';self.s.flow.save();self.s.save()
        project=Path(self.s.flow.data['project']);tasks=[self.s.flow.task(job)];journal=project/'recovery.jsonl'
        events=[{'type':'tool_use','name':'delegate_task','tool_call_id':'one','input':{'tasks':tasks}},{'type':'tool_result','name':'delegate_task','tool_call_id':'one','output':json.dumps({'results':[{'task_index':0,'status':'completed','summary':'{"report":"323"}'}]})}]
        journal.write_text('\n'.join(json.dumps(x) for x in events))
        (project/'active-batch.json').write_text(json.dumps({'journal':str(journal),'expected_tasks':tasks,'job_ids':[job['id']]}))
        with patch('supervisor.Services',FakeServices),patch('supervisor.Workflow.accept',side_effect=RuntimeError('PDF runtime unavailable')):
            restored=Supervisor(self.s.home,self.s.config)
        self.assertEqual(restored.state['status'],'Recovery needed')
        self.assertEqual(restored.flow.data['jobs'][0]['status'],'interrupted')
        self.assertIn('PDF runtime',restored.flow.data['jobs'][0]['last_error'])
    def test_custom_plan_is_discovered_and_started_by_supervisor(self):
        folder=self.s.plans_folder/'custom';folder.mkdir(parents=True,exist_ok=True)
        (folder/'instructions.md').write_text('Research only.')
        (folder/'plan.json').write_text(json.dumps({'version':1,'id':'custom','title':'Custom workflow','mode':'research','stages':[{'id':'review','title':'Review request','instructions':'Write a report.','web':False}]}))
        self.s.command({'action':'start','plan':'custom'})
        self.assertEqual(self.s.flow.data['mode'],'custom')
        self.assertEqual(self.s.state['plan_title'],'Custom workflow')
        self.assertIn('custom',[x['id'] for x in self.s.state['plans']])
        self.assertIn('Write a report',self.s.flow.task(self.s.flow.pending()[0])['goal'])
    def test_emergency_lock_blocks_start_and_continue_until_verified_shutdown(self):
        marker=self.s.home/'emergency-stop.json';marker.write_text('{}')
        for action in ('start','continue'):
            with self.assertRaisesRegex(RuntimeError,'Emergency stop is locked'):self.s.command({'action':action})
        self.assertEqual(self.s.services.calls,[])
        self.s.command({'action':'shutdown'});self.s.finish_shutdown()
        self.assertFalse(marker.exists());self.assertTrue(self.s.state['safe_to_close'])
    def test_failed_shutdown_preserves_emergency_lock(self):
        marker=self.s.home/'emergency-stop.json';marker.write_text('{}')
        self.s.services.shutdown=lambda:(_ for _ in ()).throw(RuntimeError('unverified'))
        self.s.command({'action':'shutdown'})
        with self.assertRaises(RuntimeError):self.s.finish_shutdown()
        self.assertTrue(marker.exists())
    def test_emergency_relaunch_is_inert_and_reports_to_both_workers(self):
        (self.s.home/'emergency-stop.json').write_text('{}')
        with patch('supervisor.Services',FakeServices):restored=Supervisor(self.s.home,self.s.config)
        self.assertEqual(restored.state['status'],'Recovery needed')
        self.assertEqual(restored.services.calls,[])
        self.assertTrue(all('Emergency stop used' in w['logs'][-1]['message'] for w in restored.state['workers']))
    def test_pause_waits_for_running_work_and_broadcasts_to_both(self):
        self.s.batch={'id':'running','jobs':[],'started':10**15};self.s.command({'action':'pause'})
        self.assertEqual(self.s.state['status'],'Pausing')
        self.assertTrue(all('Pausing' in w['logs'][-1]['message'] for w in self.s.state['workers']))
        self.s.batch=None;self.s.tick();self.assertEqual(self.s.state['status'],'Paused')
    def test_shutdown_never_claims_safe_on_failed_cleanup(self):
        self.s.services.shutdown=lambda:(_ for _ in ()).throw(RuntimeError('still loaded'))
        self.s.command({'action':'shutdown'})
        with self.assertRaises(RuntimeError):self.s.finish_shutdown()
        self.assertFalse(self.s.state['safe_to_close'])
    def test_safe_shutdown_broadcasts_confirmed_state(self):
        self.s.command({'action':'shutdown'});self.s.finish_shutdown()
        self.assertTrue(self.s.state['safe_to_close'])
        self.assertEqual(self.s.state['status'],'Safe to close')
        self.assertTrue(all('Safe to close' in w['logs'][-1]['message'] for w in self.s.state['workers']))
    def test_start_is_ignored_while_batch_is_running(self):
        self.s.batch={'id':'existing'};self.s.command({'action':'start'})
        self.assertEqual(self.s.services.calls,[])
    def test_continue_does_not_repeat_completed_job(self):
        j=self.s.flow.data['jobs'][0];self.s.flow.accept(j,{'status':'completed','summary':'{"report":"323"}','tool_trace':[]})
        self.s.flow.data['jobs'][1]['status']='interrupted';self.s.flow.save()
        self.s.state['status']='Paused';self.s.command({'action':'continue'})
        self.assertEqual([j['stage'] for j in self.s.flow.pending()],['check_research'])

if __name__=='__main__':unittest.main()
