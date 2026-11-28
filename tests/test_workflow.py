import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from workflow import Workflow,CRITERIA,assignment_matches,indexed_results
from process_metrics import MonitorHealth,descendants
from test_review_quality import review_result

def child(result,tools=None):return {'status':'completed','summary':json.dumps(result),'model':'incubator-qwen9b','tool_trace':tools or []}

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.w=Workflow(self.root/'workspace',self.root/'record.json');self.w.workspace.mkdir()
        (self.root/'MASTER-DIRECTIVE-v3.md').write_text('Unit test owner directive: research only; no launch authority.')
    def tearDown(self):self.tmp.cleanup()
    def brainstorm(self):
        self.w.create('incubator',use_checkpoint=False)
        ideas=[{'id':i,'name':f'Idea {i}','customer':'Test group','experiment':'Unverified small pilot'} for i in range(1,21)]
        self.w.accept(self.w.pending()[0],child({'report':'Ideas are unverified hypotheses; demand and costs need independent validation. '*5,'ideas':ideas}))
    def screen(self):
        self.brainstorm();j=self.w.pending()[0]
        a=[{'idea_id':i,'scores':{k:2 for k in CRITERIA},'decision':'shortlist' if i<3 else 'hold','reason':'Unverified estimate'} for i in range(1,21)]
        self.w.accept(j,child({'report':'Screened all twenty ideas; all scores are estimates and no commercial claims were verified. '*5,'selected_ids':[1,2],'assessments':a}))
    def viable(self,j):
        self.w.accept(j,child({'report':'Viability remains uncertain; costs and demand are hypothetical and require owner review. '*5,'sources':[{'url':'https://example.invalid/fact','finding':'Unit-test source fixture'}]},[{'tool':'web_search','status':'ok'},{'tool':'web_extract','status':'ok','input_summary':{'targets':{'urls':['https://example.invalid/fact']}}}]))
    def test_brainstorm_and_screen_can_advance_with_short_summaries(self):
        self.w.create('incubator',use_checkpoint=False)
        ideas = [{'id': i, 'name': f'Idea {i}', 'customer': 'Test group', 'experiment': 'Pilot'} for i in range(1,21)]
        self.w.accept(self.w.pending()[0],child({'report':'Twenty ideas for screening.','ideas':ideas}))
        assessments = [{'idea_id':i,'scores':{k:2 for k in CRITERIA},'decision':'hold','reason':'Estimate'} for i in range(1,21)]
        self.w.accept(self.w.pending()[0],child({'report':'Shortlist recorded.','selected_ids':[1,2],'assessments':assessments}))
        self.assertEqual([j['stage'] for j in self.w.pending()],['viability','viability'])

    def test_incomplete_screen_cannot_advance(self):
        self.brainstorm();j=self.w.pending()[0]
        with self.assertRaises(ValueError):self.w.accept(j,child({'report':'Pick these','selected_ids':[1,2]}))
        self.assertNotEqual(j['status'],'completed')
        self.assertFalse(any(x['stage']=='viability' for x in self.w.data['jobs']))
    def test_completed_jobs_survive_reload_and_continue(self):
        self.screen();w=Workflow(self.w.workspace,self.w.path)
        w.retry_interrupted()
        self.assertEqual([j['stage'] for j in w.pending()],['viability','viability'])
        self.assertEqual(sum(j['status']=='completed' for j in w.data['jobs']),2)
    def test_no_web_constraint_is_enforced(self):
        self.w.create('check');j=self.w.data['jobs'][0]
        with self.assertRaises(ValueError):self.w.accept(j,child({'report':'323'},[{'tool':'web_search','status':'ok'}]))
    def test_research_check_requires_real_tool_trace(self):
        self.w.create('check');j=self.w.data['jobs'][1]
        with self.assertRaises(ValueError):self.w.accept(j,child({'report':'https://sqlite.org/copyright.html'}))
    def test_revision_schema_lists_exact_primary_objection_ids(self):
        self.screen();self.viable(next(j for j in self.w.pending() if j['idea_id']==1))
        j=next(j for j in self.w.pending() if j['stage']=='critic');self.w.accept(j,child(review_result('critic')))
        revision=next(j for j in self.w.pending() if j['stage']=='revision')
        task=self.w.task(revision);schema=task['output_schema']['properties']['responses']
        self.assertEqual(set(schema['items']['properties']['objection_id']['enum']),{x['id'] for x in j['result']['objections']})
        self.assertEqual(schema['minItems'],schema['maxItems'])
        self.assertIn('Do not read project files',task['context'])
    def test_structured_criticism_can_use_a_short_report_index(self):
        self.screen();self.viable(next(j for j in self.w.pending() if j['idea_id']==1))
        j=next(j for j in self.w.pending() if j['stage']=='critic')
        result=review_result('critic');result['report']='Criticism is in the structured objections below.'
        self.w.accept(j,child(result));self.assertEqual(j['status'],'completed')
    def test_three_critic_cycles_then_archive(self):
        self.screen()
        self.viable(next(j for j in self.w.pending() if j['idea_id']==1))
        for round_ in range(1,4):
            for stage in ('critic','revision','final'):
                j=next(j for j in self.w.pending() if j['idea_id']==1 and j['stage']==stage and j['round']==round_)
                self.w.accept(j,child(review_result(stage,'revise')))
        self.assertFalse(any(j['idea_id']==1 for j in self.w.pending()))
        self.assertTrue(any(j.get('archived') for j in self.w.data['jobs']))
        self.assertFalse((self.w.workspace/'Business Pitches').exists())
    def test_borderline_final_rejection_reaches_owner_review(self):
        self.screen()
        for stage in ('viability', 'critic', 'revision', 'final'):
            job = next(j for j in self.w.pending() if j['idea_id'] == 1 and j['stage'] == stage)
            if stage == 'viability':
                self.viable(job)
            else:
                result = review_result(stage, 'reject')
                if stage == 'final':
                    result['pitch_readiness_pct'] = 50
                self.w.accept(job, child(result))
        self.assertEqual(job['result']['decision'], 'reject')
        pitch = next(j for j in self.w.pending() if j['idea_id'] == 1 and j['stage'] == 'pitch')
        from pitch_pdf import SECTION_TITLES
        sections = [{'title': title, 'body': 'Proposed approach needs verification and a small validation experiment. ' * 2} for title in SECTION_TITLES[:6]]
        payload = {'report': 'Borderline draft for review.', 'sections': sections[:5]}
        with self.assertRaisesRegex(ValueError, 'at least 6'):
            self.w.accept(pitch, child(payload))
        payload['sections'] = sections
        self.w.accept(pitch, child(payload))
        exported = Path(pitch['pitch_path']).read_text()
        self.assertIn('Problems and Open Questions', exported)
        self.assertIn('Missing or incomplete sections', exported)
        self.assertIn('Independent reviewer recommendation: reject', exported)
        self.assertIn('Pending approval', exported)

    def test_pitch_only_after_independent_final_review_and_sections(self):
        self.screen()
        for stage in ('viability','critic','revision','final'):
            j=next(j for j in self.w.pending() if j['idea_id']==1 and j['stage']==stage)
            if stage=='viability':self.viable(j)
            else:self.w.accept(j,child(review_result(stage,'advance')))
        j=next(j for j in self.w.pending() if j['stage']=='pitch')
        with self.assertRaises(ValueError):self.w.accept(j,child({'report':'Buy this business'}))
        from pitch_pdf import SECTION_TITLES
        payload={'business_name':'Synthetic handoff validation','report':'Presentation plus detailed implementation handoff.', 'summary':{k:'Hypothetical test only, pending owner review.' for k in ('concept','customer','economics','autonomy','pilot','decision')},'sections':[{'title':title,'body':'This is a synthetic test of the handoff format. No business is approved. '*25} for title in SECTION_TITLES]}
        self.w.accept(j,child(payload))
        self.assertTrue(Path(j['pdf_path']).read_bytes().startswith(b'%PDF'))
        pitch=Path(j['pitch_path']);self.assertEqual(pitch.parent.name,'Business Pitches')
        self.assertIn('Pending approval',pitch.read_text())
        before=len(self.w.data['jobs']);self.w.accept(j,child(payload))
        self.assertEqual(before,len(self.w.data['jobs']))
    def test_pdf_export_failure_never_completes_pitch(self):
        from unittest.mock import patch
        from pitch_pdf import SECTION_TITLES
        self.screen()
        for stage in ('viability','critic','revision','final'):
            stage_job=next(j for j in self.w.pending() if j['idea_id']==1 and j['stage']==stage)
            if stage=='viability':self.viable(stage_job)
            else:self.w.accept(stage_job,child(review_result(stage,'advance')))
        j=next(j for j in self.w.pending() if j['stage']=='pitch')
        payload={'business_name':'Synthetic export failure','report':'Handoff','summary':{k:'Test' for k in ('concept','customer','economics','autonomy','pilot','decision')},'sections':[{'title':t,'body':'Unapproved synthetic test fixture. '*55} for t in SECTION_TITLES]}
        with patch('pitch_pdf.render_pitch',side_effect=RuntimeError('runtime missing')):
            with self.assertRaisesRegex(RuntimeError,'runtime missing'):self.w.accept(j,child(payload))
        self.assertEqual(j['status'],'pending')
        self.assertNotIn('pitch_path',j)
    def test_review_dependencies_block_out_of_order_jobs_and_repaired_primary(self):
        self.screen();self.viable(next(j for j in self.w.pending() if j['idea_id']==1))
        self.w.add('revision',1);self.w.add('final',1);self.w.add('pitch',1)
        self.assertEqual([j['stage'] for j in self.w.pending() if j['idea_id']==1],['critic'])
        critic=next(j for j in self.w.pending() if j['stage']=='critic')
        self.w.accept(critic,child(review_result('critic')))
        self.assertEqual([j['stage'] for j in self.w.pending() if j['idea_id']==1],['revision'])
        critic['status']='pending';critic.pop('result');self.w.save()
        self.assertEqual([j['stage'] for j in self.w.pending() if j['idea_id']==1],['critic'])
        self.w.accept(critic,child(review_result('critic')))
        revision=next(j for j in self.w.pending() if j['stage']=='revision');revision_result=review_result('revision');revision_result['report']='Review complete; see the substantive responses below.';self.w.accept(revision,child(revision_result))
        self.assertEqual([j['stage'] for j in self.w.pending() if j['idea_id']==1],['final'])
        final=next(j for j in self.w.pending() if j['stage']=='final');self.w.accept(final,child(review_result('final','reject')))
        self.assertFalse(any(j['stage']=='pitch' for j in self.w.pending()))
    def test_status_only_critic_never_advances_to_revision(self):
        self.screen();self.viable(next(j for j in self.w.pending() if j['idea_id']==1))
        j=next(j for j in self.w.pending() if j['stage']=='critic')
        with self.assertRaisesRegex(ValueError,'material objections'):
            self.w.accept(j,child({'report':'Current cycle status: research completed. Ready to proceed to Primary Critic stage. '*8}))
        self.assertEqual(j['status'],'pending');self.assertFalse(any(x['stage']=='revision' for x in self.w.data['jobs']))
    def test_one_json_report_wrapped_in_visible_prose_is_reconciled(self):
        self.w.create('check');j=self.w.data['jobs'][0]
        self.w.accept(j,{'status':'completed','summary':'Visible answer: 323.\n{"report":"17 multiplied by 19 is 323"}','tool_trace':[]})
        self.assertEqual(j['status'],'completed')
    def test_dispatcher_cannot_reorder_or_rewrite_assignments(self):
        self.w.create('check');tasks=[self.w.task(j) for j in self.w.pending()]
        self.assertTrue(assignment_matches(tasks,tasks))
        self.assertFalse(assignment_matches(tasks[::-1],tasks))
        altered=json.loads(json.dumps(tasks));altered[0]['goal']='Different task'
        self.assertFalse(assignment_matches(altered,tasks))
        with self.assertRaises(ValueError):indexed_results([{'task_index':0},{'task_index':0}],2)
    def test_viability_requires_fetched_evidence(self):
        self.screen();j=self.w.pending()[0]
        with self.assertRaises(ValueError):self.w.accept(j,child({'report':'Unverified citations must not advance this stage. '*8,'sources':[{'url':'https://example.invalid','finding':'Unsupported'}]}))
        self.assertNotEqual(j['status'],'completed')
    def test_missing_owner_directive_prevents_business_start(self):
        (self.root/'MASTER-DIRECTIVE-v3.md').unlink()
        with self.assertRaises(ValueError):self.w.create('incubator')
    def test_single_monitor_delay_does_not_stop_and_success_resets(self):
        h=MonitorHealth();self.assertFalse(h.failed());h.succeeded()
        self.assertFalse(h.failed());self.assertFalse(h.failed());self.assertTrue(h.failed())
    def test_native_child_enumeration_tracks_owned_child(self):
        import subprocess,os
        p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(5)'])
        try:self.assertIn(p.pid,descendants({os.getpid()}))
        finally:p.terminate();p.wait()

if __name__=='__main__':unittest.main()

class ReviewRepairTests(unittest.TestCase):
    def test_correction_is_bounded_and_preserves_draft(self):
        with tempfile.TemporaryDirectory() as d:
            w=Workflow(Path(d)/'workspace',Path(d)/'record.json')
            j={'stage':'final'};c=child({'report':'Original evidence and unresolved risk'})
            self.assertTrue(w.queue_review_repair(j,c,ValueError('wrong IDs')))
            self.assertEqual(j['review_repair']['draft'],c['summary'])
            self.assertEqual(j['review_repair']['validation_error'],'wrong IDs')
            self.assertFalse(w.queue_review_repair(j,c,ValueError('still wrong')))
    def test_failed_child_or_other_stage_does_not_retry(self):
        with tempfile.TemporaryDirectory() as d:
            w=Workflow(Path(d)/'workspace',Path(d)/'record.json')
            self.assertFalse(w.queue_review_repair({'stage':'final'},{'status':'interrupted'},'error'))
            self.assertFalse(w.queue_review_repair({'stage':'brainstorm'},child({'report':'draft'}),'error'))

class CycleRolloverTests(unittest.TestCase):
    def test_finished_cycle_is_archived_and_fresh_brainstorm_is_pending(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'MASTER-DIRECTIVE-v3.md').write_text('Research only')
            w=Workflow(root/'workspace',root/'flow.json');w.create('incubator',False)
            w.data['ideas']=[{'id':1,'name':'Previous rejected idea'}]
            for j in w.data['jobs']:j['status']='completed'
            old=json.loads(json.dumps(w.data));w.next_cycle()
            archive=json.loads((Path(old['project'])/'cycle-complete.json').read_text())
            self.assertEqual(archive['jobs'],old['jobs']);self.assertNotEqual(w.data['cycle'],old['cycle'])
            self.assertEqual(w.pending()[0]['stage'],'brainstorm');self.assertFalse(w.web_allowed(w.pending()[0]))
            self.assertIn('Previous rejected idea',w.context(w.pending()[0]));self.assertFalse(w.data['business_approval'])
    def test_incomplete_and_other_plans_cannot_roll_over(self):
        with tempfile.TemporaryDirectory() as d:
            w=Workflow(Path(d)/'workspace',Path(d)/'flow.json');w.create('check')
            with self.assertRaises(ValueError):w.next_cycle()
            for j in w.data['jobs']:j['status']='completed'
            with self.assertRaises(ValueError):w.next_cycle()

class ResumePolicyTests(unittest.TestCase):
    def test_retry_error_preserves_completed_work(self):
        with tempfile.TemporaryDirectory() as d:
            w=Workflow(Path(d)/'workspace',Path(d)/'flow.json');w.create('check')
            w.data['jobs'][0]['status']='completed';w.data['jobs'][1].update(status='error',attempts=1,last_error='Missing evidence')
            w.prepare_resume();self.assertEqual(w.data['jobs'][0]['status'],'completed');self.assertEqual(w.pending()[0]['id'],w.data['jobs'][1]['id'])
    def test_exhausted_incubator_is_archived_without_fake_completion(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'MASTER-DIRECTIVE-v3.md').write_text('Research only')
            w=Workflow(root/'workspace',root/'flow.json');w.create('incubator',False)
            old=Path(w.data['project']);w.data['jobs'][0].update(status='error',attempts=3)
            w.prepare_resume();archive=json.loads((old/'cycle-complete.json').read_text())
            self.assertEqual(archive['outcome'],'retry_exhausted');self.assertEqual(archive['jobs'][0]['status'],'error');self.assertEqual(w.pending()[0]['stage'],'brainstorm')
    def test_exhausted_connection_check_requires_attention(self):
        with tempfile.TemporaryDirectory() as d:
            w=Workflow(Path(d)/'workspace',Path(d)/'flow.json');w.create('check')
            for j in w.data['jobs']:j.update(status='error',attempts=3)
            with self.assertRaises(ValueError):w.prepare_resume()
