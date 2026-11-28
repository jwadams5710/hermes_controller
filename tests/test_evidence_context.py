import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from evidence_context import compact_search
from research_policy import ResearchPolicy
from settings import validate
class EvidenceTests(unittest.TestCase):
 def test_search_context_shrinks_with_urls_and_original_preserved(self):
  with tempfile.TemporaryDirectory() as root:
   raw=json.dumps({'success':True,'data':{'web':[{'title':'Official source','url':'https://example.org/'+str(i),'description':'detail '*10000,'markdown':'unnecessary '*10000} for i in range(5)]}})
   result=json.loads(compact_search(raw,root))
   self.assertLess(len(json.dumps(result)),7000)
   self.assertEqual(result['data']['web'][0]['url'],'https://example.org/0')
   self.assertTrue(Path(result['original_result_cache']).exists())
   self.assertEqual(len(result['data']['web']),3)
 def test_policy_caps_search_result_count(self):
  with tempfile.TemporaryDirectory() as root:
   result=ResearchPolicy(root,True).before_tool(tool_name='web_search',args={'query':'test','limit':100},session_id='worker')
   self.assertEqual(result['args']['limit'],3)
 def test_serial_is_default_and_previous_preferences_preserved(self):
  value=validate({'version':1,'normal_minutes':120,'pitch_minutes':120,'web_searches_per_stage':10})
  self.assertEqual(value['max_active_workers'],1);self.assertEqual(value['web_searches_per_stage'],10)
  with self.assertRaises(ValueError):validate({**value,'max_active_workers':3})
