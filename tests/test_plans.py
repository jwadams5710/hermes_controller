import json
from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from plans import discover,load,attachments
from workflow import Workflow
class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.folder=self.root/'Plans/example';self.folder.mkdir(parents=True)
        (self.folder/'instructions.md').write_text('Summarize the input without making external changes.')
        self.manifest={'version':1,'id':'example','title':'Example','mode':'research','stages':[{'id':'review','title':'Review input','instructions':'Read and summarize.','web':False},{'id':'revise','title':'Revise report','instructions':'Check the previous report.','web':False}]}
        self.write()
    def tearDown(self):self.tmp.cleanup()
    def write(self):(self.folder/'plan.json').write_text(json.dumps(self.manifest))
    def test_folder_discovery_and_actual_native_assignment(self):
        catalog,errors=discover(self.root/'Plans');self.assertEqual(errors,[])
        w=Workflow(self.root/'workspace',self.root/'record.json');w.create('example',definition=catalog['example'])
        task=w.task(w.pending()[0]);self.assertIn('Read and summarize',task['goal']);self.assertIn('Summarize the input',task['context'])
        w.accept(w.pending()[0],{'status':'completed','summary':'{"report":"Reviewed the supplied input."}','tool_trace':[]})
        self.assertEqual(w.pending()[0]['title'],'Revise report');self.assertIn('Reviewed the supplied input',w.task(w.pending()[0])['context'])
        (self.folder/'instructions.md').write_text('Changed after start')
        restored=Workflow(w.workspace,w.path);self.assertNotIn('Changed after start',restored.task(restored.pending()[0])['context'])
    def test_invalid_id_does_not_escape_checkpoint_directory(self):
        self.manifest['id']='../oops';self.write();catalog,errors=discover(self.root/'Plans');self.assertFalse(catalog);self.assertTrue(errors)
    def test_manifest_cannot_grant_trading_tools(self):
        self.manifest['stages'][0]['tools']=['trading'];self.write()
        with self.assertRaises(ValueError):load(self.folder)
    def test_attachment_cannot_escape_folder(self):
        folder=self.folder/'attachments';folder.mkdir();(self.root/'private.txt').write_text('private')
        (folder/'escape.txt').symlink_to(self.root/'private.txt')
        with self.assertRaises(ValueError):attachments(load(self.folder))
    def test_no_web_stage_cannot_advance_after_web_use(self):
        w=Workflow(self.root/'workspace',self.root/'record.json');w.create('example',definition=load(self.folder))
        with self.assertRaises(ValueError):w.accept(w.pending()[0],{'status':'completed','summary':'{"report":"Result"}','tool_trace':[{'tool':'web_search','status':'ok'}]})
        self.assertEqual(len(w.data['jobs']),1)
    def test_large_instructions_rejected_even_without_attachments(self):
        (self.folder/'instructions.md').write_text('x'*60001)
        with self.assertRaisesRegex(ValueError,'60,000'):load(self.folder)
    def test_only_supported_input_types_are_accepted(self):
        folder=self.folder/'attachments';folder.mkdir();(folder/'program.sh').write_text('echo no')
        with self.assertRaises(ValueError):attachments(load(self.folder))
if __name__=='__main__':unittest.main()
