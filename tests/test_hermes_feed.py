from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from hermes_feed import Feed
class DB:
 def __init__(self):self.rows={};self.sources={}
 def ensure_session(self,sid,source,**kw):self.rows.setdefault(sid,[]);self.sources[sid]=source
 def get_messages(self,sid):return self.rows[sid]
 def set_session_title(self,*a):pass
 def append_message(self,sid,**message):self.rows[sid].append(message)
class FeedTests(unittest.TestCase):
 def test_transcript_tail_restart_dedup_partial_lines_and_cycle_isolation(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);live=root/'live';path=live/'deleg_one/task-0.log';path.parent.mkdir(parents=True)
   path.write_text('goal: HC-cycle-a-brainstorm-0-r1 | Brainstorming\n10:00:00 assistant | original idea\n10:00:01 think | exposed reasoning\n10:00:02 assistant | unfinished')
   flow={'cycle':'cycle-a','project':str(root),'jobs':[{'id':'brainstorm-0-r1','stage':'brainstorm','status':'running','attempts':1}]};db=DB();feed=Feed(db,lambda s:s.replace('SECRET','[redacted]'))
   feed.sync(flow,{'status':'Running'},live);sid=feed.sid;count=len(db.rows[sid]);self.assertEqual(db.sources[sid],'webui')
   feed.sync(flow,{'status':'Running'},live);self.assertEqual(len(db.rows[sid]),count)
   restarted=Feed(db,lambda s:s.replace('SECRET','[redacted]'));restarted.sync(flow,{'status':'Running'},live);self.assertEqual(len(db.rows[sid]),count)
   with path.open('a') as f:f.write(' SECRET\n')
   restarted.sync(flow,{'status':'Running'},live);self.assertEqual(len(db.rows[sid]),count+1);self.assertIn('[redacted]',db.rows[sid][-1]['content'])
   self.assertTrue(any(r.get('reasoning_content')=='exposed reasoning' for r in db.rows[sid]))
   restarted.sync({**flow,'cycle':'cycle-b'},{'status':'Running'},live)
   self.assertFalse(any('original idea' in r.get('content','') for r in db.rows[restarted.sid]))
