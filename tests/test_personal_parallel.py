from pathlib import Path
import json,sys,tempfile,unittest,copy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from personal_ideas import PersonalIdeas
from workflow import Workflow
from personal_parallel import enable_at_checkpoint,DEFAULT_STREAMS,streams_from_text
from test_review_quality import review_result

def child(result,tools=None):return {'status':'completed','summary':json.dumps(result),'tool_trace':tools or []}
class ParallelTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.home=self.root/'home';self.home.mkdir();store=PersonalIdeas(self.home,self.root/'workspace')
  identifier,_=store.submit('new','Investigate an owner-approved local research system','Parallel Test')
  self.w=Workflow(store.workspace,store.record(identifier))
 def tearDown(self):self.temp.cleanup()
 def research(self):
  jobs=self.w.pending();self.assertEqual(len(jobs),2)
  for j in jobs:
   url='https://example.invalid/'+j['workstream'];result={'report':('Fixture evidence and scoped practical requirements for '+j['workstream']+'. ')*10,'sources':[{'url':url,'finding':'A labelled test fixture, not verified real-world evidence.'}]}
   trace=[{'tool':'web_search','status':'ok'},{'tool':'web_extract','status':'ok','input_summary':{'targets':{'urls':[url]}}}]
   self.w.accept(j,child(result,trace))
 def merge(self):
  j=self.w.pending()[0];self.assertEqual(j['stage'],'approach');self.assertFalse(self.w.web_allowed(j))
  result={'report':'The two scoped evidence reports are combined into a practical plan with documented dependencies and uncertainty. '*8,'sources':[{'url':'https://example.invalid/'+i,'finding':'Fixture source'} for i in ('A','B')],'cross_stream_conflicts':[]}
  self.w.accept(j,child(result))
 def round(self,r):
  jobs=self.w.pending();self.assertEqual(len(jobs),2);self.assertEqual({j['stage'] for j in jobs},{'critic_part'})
  for j in jobs:
   index=0 if j['workstream']=='A' else 1;ob=copy.deepcopy(review_result('critic')['objections'][index]);ob['id']=j['workstream']+str(r)+'-risk'
   self.w.accept(j,child({'report':'Specific domain criticism is recorded in the structured objection.','objections':[ob]}))
  merged=next(j for j in self.w.data['jobs'] if j['id']=='critic-1-r'+str(r));self.assertEqual(merged['status'],'completed');self.assertEqual(len(merged['derived_from']),2)
  jobs=self.w.pending();self.assertEqual({j['stage'] for j in jobs},{'revision_part'});responses=[]
  for j in jobs:
   index=0 if j['workstream']=='A' else 1;response=copy.deepcopy(review_result('revision')['responses'][index]);response['objection_id']=j['workstream']+str(r)+'-risk';responses.append(response)
   self.w.accept(j,child({'report':'A proposed domain plan with uncertainty and cross-domain dependencies. '*8,'responses':[response]}))
  j=self.w.pending()[0];self.assertEqual(j['stage'],'revision');result={'report':'A consolidated plan preserves both domain changes and outstanding assumptions, with explicit implementation steps and owner approval gates. '*8,'responses':responses,'cross_stream_conflicts':[]}
  self.w.accept(j,child(result))
 def test_full_split_merge_three_rounds_and_pitch(self):
  self.research();self.merge()
  for r in range(1,4):self.round(r)
  self.assertEqual(self.w.pending()[0]['stage'],'pitch')
  from test_pitch_pdf import SUMMARY,sections
  result={'report':'Personal fixture pitch index.','business_name':'Parallel infrastructure test','summary':SUMMARY,'sections':[{**s,'body':s['body']*2} for s in sections()],'recommendation':'investigate','unresolved_risks':['Fixture only; conversion and financial costs remain unverified.']}
  self.w.accept(self.w.pending()[0],child(result));self.assertTrue(self.w.complete())
 def test_merge_waits_for_both_and_preserves_unresolved(self):
  self.research();self.merge();jobs=self.w.pending();j=jobs[0];ob=review_result('critic')['objections'][0];ob['id']='A1-risk';self.w.accept(j,child({'report':'Domain criticism','objections':[ob]}))
  self.assertEqual([x['stage'] for x in self.w.pending()],['critic_part'])
 def test_prompt_markers_and_legacy_checkpoint_migration(self):
  streams=streams_from_text('[WORKSTREAM A]\nCompany Law\nVerify licences.\n[WORKSTREAM B]\nAI Models\nBenchmark models.')
  self.assertEqual(streams[0]['title'],'Company Law');self.assertEqual(streams[1]['title'],'AI Models')
  # Migration may reuse already-saved rounds, never discard their results.
  w=self.w;w.data['personal_request']['parallel']=False;w.data['jobs']=[]
  for stage,r in [('approach',1),('critic',1),('revision',1),('critic',2),('revision',2)]:
   w.add(stage,1,r);w.data['jobs'][-1].update(status='completed',result={'report':'Preserved checkpoint'})
  w.add('critic',1,3);before=copy.deepcopy(w.data['jobs'][:-1]);enable_at_checkpoint(w,streams,'Owner-authorized routing update')
  self.assertEqual(w.data['jobs'][:5],before);self.assertEqual(len(w.pending()),2);self.assertEqual({j['round'] for j in w.pending()},{3})
  self.research();self.assertEqual(w.pending()[0]['stage'],'synthesis')
 def test_research_cannot_claim_sources_without_tool_evidence(self):
  j=self.w.pending()[0]
  with self.assertRaisesRegex(ValueError,'actual search'):
   self.w.accept(j,child({'report':'A labelled hypothetical research fixture. '*12,'sources':[{'url':'https://example.invalid/A','finding':'Unverified'}]}))
  self.assertNotEqual(j['status'],'completed')
 def test_critic_ids_cannot_cross_workstream_assignment(self):
  self.research();self.merge();j=self.w.pending()[0];ob=review_result('critic')['objections'][0];ob['id']='B1-risk'
  with self.assertRaisesRegex(ValueError,'assigned prefix'):
   self.w.accept(j,child({'report':'Domain criticism','objections':[ob]}))
 def test_synthesis_cannot_upgrade_unresolved_objections(self):
  from personal_parallel import validate_merged_revision
  self.research();self.merge();self.round(1)
  j=next(j for j in self.w.data['jobs'] if j['id']=='revision-1-r1');result=copy.deepcopy(j['result']);result['responses'][0]['status']='resolved'
  with self.assertRaisesRegex(ValueError,'silently upgrade'):validate_merged_revision(self.w,j,result)
