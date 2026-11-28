from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from research_policy import ResearchPolicy
class PolicyTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.home=Path(self.tmp.name);self.policy=ResearchPolicy(self.home,True,searches=3)
 def tearDown(self):self.tmp.cleanup()
 def call(self,name,args,worker='first'):return self.policy.before_tool(tool_name=name,args=args,session_id=worker)
 def test_search_limits_are_per_worker_and_repeated_queries_blocked(self):
  for q in ('one','two','three'):self.assertEqual(self.call('web_search',{'query':q})['action'],'modify')
  self.assertEqual(self.call('web_search',{'query':'four'})['action'],'block')
  self.assertEqual(self.call('web_search',{'query':'one'},'second')['action'],'modify')
  self.assertEqual(self.call('web_search',{'query':'ONE'},'second')['action'],'block')
 def test_extract_counts_pages_and_caps_output(self):
  r=self.call('web_extract',{'urls':['https://example.org/1','https://example.org/2'],'char_limit':100000})
  self.assertEqual(r['args']['char_limit'],6000)
  self.assertEqual(self.call('web_extract',{'urls':['https://example.org/3','https://example.org/4']})['action'],'modify')
  self.assertEqual(self.call('web_extract',{'urls':['https://example.org/5']})['action'],'block')
 def test_unapproved_actions_no_web_stages_and_missing_identity_block(self):
  self.assertEqual(self.call('terminal',{'command':'echo no'})['action'],'block')
  self.assertEqual(ResearchPolicy(self.home,False).before_tool(tool_name='web_search',args={'query':'test'},session_id='x')['action'],'block')
  self.assertEqual(self.policy.before_tool(tool_name='web_search',args={'query':'test'})['action'],'block')
 def test_cache_read_rejects_escape_and_limits_lines(self):
  cache=self.home/'cache/web';cache.mkdir(parents=True);(cache/'page.md').write_text('test')
  self.assertEqual(self.call('read_file',{'path':str(cache/'page.md'),'limit':10000})['args']['limit'],120)
  (cache/'escape.md').symlink_to(self.home/'private.txt')
  self.assertEqual(self.call('read_file',{'path':str(cache/'escape.md')})['action'],'block')
 def test_malformed_extraction_never_fails_open(self):
  for args in ({'urls':'bad'},{'urls':['file:///etc/passwd']},{'urls':['https://user:secret@example.org']},{'urls':[None]}):self.assertEqual(self.call('web_extract',args)['action'],'block')

class DynamicBudgetTests(unittest.TestCase):
 def test_saved_budget_updates_active_worker_without_resetting_used_searches(self):
  import json
  with tempfile.TemporaryDirectory() as root:
   path=Path(root)/'settings.json';path.write_text(json.dumps({'web_searches_per_stage':3}))
   policy=ResearchPolicy(root,True,settings_file=path)
   for i in range(3):self.assertEqual(policy.before_tool(tool_name='web_search',args={'query':str(i)},session_id='worker')['action'],'modify')
   self.assertEqual(policy.before_tool(tool_name='web_search',args={'query':'four'},session_id='worker')['action'],'block')
   path.write_text(json.dumps({'web_searches_per_stage':8}))
   self.assertEqual(policy.before_tool(tool_name='web_search',args={'query':'four'},session_id='worker')['action'],'modify')
   self.assertEqual(policy.workers['worker']['searches'],4)
   path.write_text(json.dumps({'web_searches_per_stage':2}))
   self.assertEqual(policy.before_tool(tool_name='web_search',args={'query':'five'},session_id='worker')['action'],'block')
 def test_no_web_stage_stays_disabled_with_higher_configured_searches(self):
  with tempfile.TemporaryDirectory() as root:
   policy=ResearchPolicy(root,False,searches=100)
   self.assertEqual(policy.before_tool(tool_name='web_search',args={'query':'anything'},session_id='worker')['action'],'block')
