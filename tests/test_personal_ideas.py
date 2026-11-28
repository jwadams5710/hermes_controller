import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from personal_ideas import PersonalIdeas
from workflow import Workflow
from test_review_quality import review_result

def child(result,tools=None):return {'status':'completed','summary':json.dumps(result),'tool_trace':tools or []}
class PersonalIdeaTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.home=self.root/'home';self.home.mkdir();self.store=PersonalIdeas(self.home,self.root/'workspace')
 def tearDown(self):self.tmp.cleanup()
 def create(self):
  identifier,_=self.store.submit('new','A practical local research assistant for my own projects','Local Research','Unknown')
  w=Workflow(self.store.workspace,self.store.record(identifier))
  # Explicit legacy checkpoint fixture; new submissions now use parallel workstreams.
  w.data['personal_request']['parallel']=False;w.data['jobs']=[];w.add('approach',1);w.save()
  return identifier,w
 def approach(self,w):
  result={'report':'Investigated practical approaches, installation dependencies, expected costs and unresolved assumptions using primary sources. '*4,'sources':[{'url':'https://example.invalid/source','finding':'Fixture finding, not real evidence'}]}
  tools=[{'tool':'web_search','status':'ok'},{'tool':'web_extract','status':'ok','input_summary':{'targets':{'urls':['https://example.invalid/source']}}}]
  w.accept(w.pending()[0],child(result,tools))
 def test_three_criticism_repair_rounds_then_pitch_and_no_final_or_rollover(self):
  identifier,w=self.create();self.assertEqual(w.pending()[0]['stage'],'approach');self.approach(w)
  for r in range(1,4):
   j=w.pending()[0];self.assertEqual((j['stage'],j['round']),('critic',r));w.accept(j,child(review_result('critic')))
   j=w.pending()[0];self.assertEqual((j['stage'],j['round']),('revision',r));w.accept(j,child(review_result('revision')))
  self.assertEqual(w.pending()[0]['stage'],'pitch');self.assertEqual(len(w.data['jobs']),8)
  self.assertFalse(any(j['stage']=='final' for j in w.data['jobs']))
  self.assertNotIn('OWNER DIRECTIVE:\n# AUTONOMOUS',w.task(w.pending()[0])['context'])
  self.assertIn('recommendation',w.task(w.pending()[0])['output_schema']['required'])
  with self.assertRaises(ValueError):w.next_cycle()
 def test_updates_version_and_preserve_original_records_and_blank_resumes(self):
  identifier,w=self.create();self.approach(w);old_project=Path(w.data['project'])
  resumed,created=self.store.submit(identifier,'');self.assertEqual(resumed,identifier);self.assertFalse(created)
  self.assertEqual(self.store.get(identifier)['version'],1)
  self.store.submit(identifier,'Also require offline use and price comparisons','','Canada')
  new=Workflow(self.store.workspace,self.store.record(identifier));self.assertEqual(new.data['personal_request']['version'],2)
  self.assertIn('own projects',new.data['personal_request']['original_idea']);self.assertIn('offline',new.data['personal_request']['update'])
  self.assertTrue((old_project/'version-checkpoint.json').exists());self.assertTrue(new.data['personal_request']['prior_work'])
  self.assertEqual(new.pending()[0]['stage'],'research_part')
 def test_invalid_ids_titles_text_and_separate_idea_records(self):
  for args in [('new','','',''),('new','x','Too Many Words',''),('../bad','x','',''),('new','x'*12001,'','')]:
   with self.assertRaises(ValueError):self.store.submit(*args)
  first,w=self.create();second,_=self.store.submit('new','Plan a garden using saved water','Water Garden')
  self.assertNotEqual(first,second);self.assertNotEqual(self.store.record(first),self.store.record(second));self.assertEqual(len(self.store.snapshots()),2)
 def test_dependency_gate_blocks_pitch_before_three_repairs(self):
  _,w=self.create();self.approach(w);w.add('pitch',1,3)
  self.assertNotIn('pitch',[j['stage'] for j in w.pending()])

 def test_personal_pitch_writes_pdf_and_stops_without_another_idea(self):
  from test_pitch_pdf import SUMMARY,sections
  _,w=self.create();self.approach(w)
  for r in range(1,4):
   w.accept(w.pending()[0],child(review_result('critic')))
   w.accept(w.pending()[0],child(review_result('revision')))
  result={'report':'Index for the personal idea handoff.','business_name':'Personal infrastructure test','summary':SUMMARY,'sections':[{**x,'body':x['body']*2} for x in sections()],'recommendation':'stop','unresolved_risks':['Infrastructure fixture only; no market or legal facts verified.']}
  j=w.pending()[0];w.accept(j,child(result));self.assertTrue(w.complete());self.assertEqual(w.pending(),[])
  self.assertTrue(Path(j['pdf_path']).read_bytes().startswith(b'%PDF-'))
  self.assertTrue(Path(j['pitch_path']).is_file());self.assertFalse(w.data['business_approval'])
 def test_three_versions_retain_earlier_updates(self):
  identifier,_=self.create();self.store.submit(identifier,'Add offline access')
  self.store.submit(identifier,'Also compare maintenance costs')
  w=Workflow(self.store.workspace,self.store.record(identifier));updates=w.data['personal_request']['updates']
  self.assertEqual(len(updates),2);self.assertIn('offline',updates[0]['text'])

 def test_later_zero_objection_reviews_can_finish_without_manufacturing_objections(self):
  _,w=self.create();self.approach(w)
  w.accept(w.pending()[0],child(review_result('critic')));w.accept(w.pending()[0],child(review_result('revision')))
  for _ in range(2):
   critic={'report':'Earlier concerns checked against the revised implementation and supporting evidence.','objections':[],'resolution_summary':'The revised offline architecture removes external platform dependence, verified licence terms permit redistribution, and measured support logs address earlier owner intervention concerns.'}
   w.accept(w.pending()[0],child(critic));self.assertEqual(w.task(w.pending()[0])['output_schema']['properties']['responses']['maxItems'],0)
   w.accept(w.pending()[0],child({'report':'No additional corrections required; prior concerns have been checked and the implementation remains subject to explicit owner approval.','responses':[]}))
  self.assertEqual(w.pending()[0]['stage'],'pitch')

 def test_generated_title_stays_within_ui_bounds(self):
  identifier,_=self.store.submit('new','x'*200+' practical implementation')
  self.assertLessEqual(len(self.store.get(identifier)['title']),60)

 def test_explicit_jurisdiction_clear_is_versioned_but_omission_resumes(self):
  identifier,_=self.create();self.store.submit(identifier,'');self.assertEqual(self.store.get(identifier)['version'],1)
  _,created=self.store.submit(identifier,'',jurisdiction='');self.assertTrue(created)
  self.assertEqual(self.store.get(identifier)['jurisdiction'],'');self.assertEqual(self.store.get(identifier)['version'],2)
