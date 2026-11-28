"""Deterministic Director: call Hermes's native delegation with unchanged jobs."""
import argparse
import datetime as dt
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import signal
import sys
import threading

OUTPUT=sys.stdout
LOCK=threading.Lock()
def emit(event):
    with LOCK:
        event.setdefault('time',dt.datetime.now().astimezone().isoformat(timespec='seconds'))
        OUTPUT.write(json.dumps(event,ensure_ascii=False)+'\n');OUTPUT.flush()

def main():
    p=argparse.ArgumentParser();p.add_argument('--tasks',required=True);p.add_argument('--call-id',required=True);p.add_argument('--tools',required=True);p.add_argument('--workspace',required=True);p.add_argument('--preflight-only',action='store_true');p.add_argument('--search-limit',type=int,default=5);p.add_argument('--settings-file')
    args=p.parse_args();payload=json.loads(Path(args.tasks).read_text());tasks=payload['tasks']
    if not isinstance(tasks,list) or not 1<=len(tasks)<=2:raise ValueError('Expected one or two exact worker assignments')
    home=Path.home()/'.hermes';os.environ['HERMES_HOME']=str(home)
    sys.path.insert(0,str(home/'hermes-agent'))
    sys.path.insert(1,str(Path(__file__).resolve().parent))
    parent=None;leases=[]
    try:
        with redirect_stdout(sys.stderr):
            from run_agent import AIAgent
            from tools.delegate_tool import delegate_task
            from hermes_state import SessionDB
            from research_policy import ResearchPolicy
            from hermes_cli.plugins import PluginContext,PluginManifest,get_plugin_manager
            toolsets=args.tools.split(',')
            if 'web' in toolsets:
                from toolsets import create_custom_toolset
                import tools.file_tools
                create_custom_toolset('control_cache_read','Read saved web evidence only (enforced by Control policy)',tools=['read_file'])
                toolsets.append('control_cache_read')
            db=SessionDB()
            db.ensure_session('control-'+args.call_id,source='hermes-control',model='incubator-qwen9b')
            parent=AIAgent(model='incubator-qwen9b',provider='custom',base_url='http://127.0.0.1:11434/v1',api_key='no-key-required',api_mode='chat_completions',enabled_toolsets=toolsets,quiet_mode=True,max_iterations=12,max_tokens=8192,run_budget_seconds=540,skip_context_files=True,skip_memory=True,skip_background_review=True,cwd=args.workspace,session_id='control-'+args.call_id,session_db=db)
            allowed={'delegate_task'}|({'web_search','web_extract','read_file'} if 'web' in toolsets else set())
            unexpected=set(parent.valid_tool_names)-allowed
            if unexpected:raise RuntimeError('Unexpected research tool surface: '+','.join(sorted(unexpected)))
            policy=ResearchPolicy(home,'web' in toolsets,emit,searches=args.search_limit,settings_file=args.settings_file)
            hooks=PluginContext(PluginManifest(name='hermes-control-run',source='entrypoint',provides_hooks=['pre_tool_call','pre_api_request','transform_tool_result']),get_plugin_manager())
            leases.append(hooks.register_hook('pre_tool_call',policy.before_tool))
            leases.append(hooks.register_hook('pre_api_request',policy.observe_request))
            leases.append(hooks.register_hook('transform_tool_result',policy.transform_result))
            emit({'type':'policy_audit','event':'policy_registered','tools':sorted(parent.valid_tool_names),'search_limit':policy.search_limit(),'page_limit':4})
            def interrupted(*_):
                parent.interrupt('Safe shutdown requested from Hermes Control')
            signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
            if args.preflight_only:
                emit({'type':'result','exit_code':0,'preflight':True});return 0
            if (home/'ESTOP').exists():raise RuntimeError('Paused before native worker dispatch; no new children started')
            emit({'type':'tool_use','name':'delegate_task','tool_call_id':args.call_id,'input':{'tasks':tasks}})
            result=delegate_task(tasks=tasks,background=False,parent_agent=parent)
            parsed=json.loads(result)
            emit({'type':'tool_result','name':'delegate_task','tool_call_id':args.call_id,'output':result,'is_error':'error' in parsed})
            emit({'type':'result','exit_code':0 if 'error' not in parsed else 1,'session_id':parent.session_id})
            return 0 if 'error' not in parsed else 1
    except Exception as e:
        emit({'type':'result','exit_code':1,'error':type(e).__name__+': '+str(e)[:500]});return 1
    finally:
        if parent is not None:
            with redirect_stdout(sys.stderr):parent.close()
        for lease in leases:lease.dispose()

if __name__=='__main__':raise SystemExit(main())
