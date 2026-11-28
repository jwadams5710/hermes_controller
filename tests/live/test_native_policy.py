from pathlib import Path
import sys,uuid,json
from contextlib import redirect_stdout
sys.path.insert(0,str(Path.home()/'.hermes/hermes-agent'));sys.path.insert(1,str(Path(__file__).resolve().parent/'backend'))
with redirect_stdout(sys.stderr):
 from run_agent import AIAgent
 from hermes_state import SessionDB
 from hermes_cli.plugins import PluginContext,PluginManifest,get_plugin_manager,get_pre_tool_call_directive
 from toolsets import create_custom_toolset
 import tools.file_tools
 from research_policy import ResearchPolicy
 create_custom_toolset('control_cache_read','Read evidence cache only',tools=['read_file'])
 db=SessionDB();sid='control-policy-test-'+uuid.uuid4().hex;db.ensure_session(sid,source='hermes-control',model='incubator-qwen9b')
 parent=AIAgent(model='incubator-qwen9b',provider='custom',base_url='http://127.0.0.1:11434/v1',api_key='no-key-required',api_mode='chat_completions',enabled_toolsets=['delegation','web','control_cache_read'],quiet_mode=True,max_iterations=12,max_tokens=8192,skip_context_files=True,skip_memory=True,skip_background_review=True,session_id=sid,session_db=db)
 try:
  names=set(parent.valid_tool_names);assert names<={'delegate_task','web_search','web_extract','read_file'},names
  ctx=PluginContext(PluginManifest(name='hermes-control-test',source='entrypoint',provides_hooks=['pre_tool_call','transform_tool_result']),get_plugin_manager());policy=ResearchPolicy(Path.home()/'.hermes',True,searches=3);lease=ctx.register_hook('pre_tool_call',policy.before_tool)
  transform=ctx.register_hook('transform_tool_result',policy.transform_result)
  try:
   from hermes_cli.lifecycle import invoke_hook
   raw=json.dumps({'success':True,'data':{'web':[{'title':'Official source','url':'https://example.org','description':'example '*10000}]}})
   transformed=invoke_hook('transform_tool_result',tool_name='web_search',args={},result=raw,session_id=sid)
   first=next(x for x in transformed if isinstance(x,str))
   assert len(first)<7000 and 'https://example.org' in first
   for query in ('query one','query two','query three'):
    directive=get_pre_tool_call_directive('web_search',{'query':query},session_id=sid)
    assert directive[0] is None,directive
   assert policy.workers[sid]['searches']==3
   directive=get_pre_tool_call_directive('web_search',{'query':'query four'},session_id=sid);assert directive[0]=='block',directive
   directive=get_pre_tool_call_directive('terminal',{'command':'echo no'},session_id=sid);assert directive[0]=='block',directive
  finally:lease.dispose();transform.dispose()
 finally:parent.close();db.end_session(sid,'completed')
print('PASS: actual Hermes runtime tool schema:',sorted(names))
print('PASS: actual plugin middleware modifies allowed calls and blocks excess searches/unapproved tools, without executing any tool.')
