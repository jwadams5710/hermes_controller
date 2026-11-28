import json
from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from pitch_notifications import publish
from pitch_pdf import canonical_sections,SECTION_TITLES
from workflow import Workflow

class PitchNotificationTests(unittest.TestCase):
 def test_ready_requires_saved_pdf_and_markdown_and_completed_job(self):
  with tempfile.TemporaryDirectory() as d:
   home=Path(d)/'home';workspace=Path(d)/'workspace';folder=workspace/'Business Pitches';folder.mkdir(parents=True)
   w=Workflow(workspace,home/'flow.json');w.data={'cycle':'test','ideas':[{'id':1,'name':'My idea'}]}
   j={'id':'pitch-1-r3','stage':'pitch','idea_id':1,'status':'running','pdf_path':str(folder/'p.pdf'),'pitch_path':str(folder/'p.md')}
   self.assertFalse(publish(home,w,j,'ready'))
   j['status']='completed';self.assertFalse(publish(home,w,j,'ready'))
   (folder/'p.pdf').write_bytes(b'%PDF-test');(folder/'p.md').write_text('saved')
   self.assertTrue(publish(home,w,j,'ready'));self.assertFalse(publish(home,w,j,'ready'))
   result=json.loads((home/'pitch-notifications.json').read_text());self.assertEqual(len(result),1);self.assertEqual(result[0]['idea_title'],'My idea')
 def test_started_and_ready_are_separate_and_stable_across_reload(self):
  with tempfile.TemporaryDirectory() as d:
   w=Workflow(Path(d)/'workspace',Path(d)/'flow.json');w.data={'cycle':'cycle','ideas':[{'id':1,'name':'Idea'}]};j={'id':'pitch','stage':'pitch','idea_id':1}
   self.assertTrue(publish(d,w,j,'started'));self.assertFalse(publish(d,w,j,'started'))
   self.assertFalse(publish(d,w,{'stage':'critic'},'started'))
 def test_normalization_only_reorders_complete_canonical_titles(self):
  source=[{'title':s.lower().replace('-',' '),'body':s+' substantive original text'} for s in reversed(SECTION_TITLES)]
  result=canonical_sections(source);self.assertEqual([x['title'] for x in result],list(SECTION_TITLES));self.assertIn('Business Overview substantive',result[0]['body'])
  with self.assertRaises(ValueError):canonical_sections(source[:-1])
  source[0]['title']='Executive Summary'
  with self.assertRaises(ValueError):canonical_sections(source)
 def test_pitch_schema_and_bounded_draft_correction(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'MASTER-DIRECTIVE-v3.md').write_text('Owner fixture directive');w=Workflow(root/'workspace',root/'flow.json');w.workspace.mkdir();w.create('check');w.data['mode']='incubator';w.data['ideas']=[{'id':1,'name':'Idea'}];w.add('pitch',1);j=w.data['jobs'][-1]
   draft={'status':'completed','summary':json.dumps({'report':'Unvalidated pitch with real work'})}
   self.assertTrue(w.queue_review_repair(j,draft,'wrong sections'));self.assertFalse(w.queue_review_repair(j,draft,'again'))
   task=w.task(j);schema=task['output_schema']['properties']['sections']
   self.assertEqual(schema['minItems'],6);self.assertEqual(schema['maxItems'],12);self.assertEqual(schema['items']['properties']['title']['enum'],list(SECTION_TITLES))
   self.assertIn('UNVALIDATED_PITCH_TO_CORRECT',task['context']);self.assertIn('Never rename unrelated content',task['goal'])

if __name__=='__main__':unittest.main()
