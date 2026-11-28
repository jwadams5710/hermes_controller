"""Persistent local coordinator. File IPC lets the native UI close and reconnect."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from services import Services,read_json,birth
from process_metrics import descendants
from settings import load as load_settings, validate as validate_settings, seconds as stage_seconds
from plans import discover, BUILTINS
from personal_ideas import PersonalIdeas
from planner import Planner
from memory_policy import admission_delay
from pitch_notifications import publish as publish_pitch
from workflow import Workflow,STAGES,atomic,now,assignment_matches,indexed_results

class Supervisor:
    def __init__(self, home, config):
        self.home=Path(home);self.home.mkdir(parents=True,exist_ok=True)
        self.commands=self.home/'commands';self.commands.mkdir(exist_ok=True)
        self.config=config;self.services=Services(config['runtime'])
        self.personal=PersonalIdeas(self.home,config['workspace'])
        self.planner=Planner(self.home/'planner.json')
        self.next_admission_at=0;self.admission_level='normal'
        if hasattr(self.services,'env'):self.services.env['HERMES_CONTROL_HOME']=str(self.home)
        self.plans_folder=Path(config.get('plans',str(Path(config['workspace']).parent/'Plans')))
        self.catalog,self.plan_errors=discover(self.plans_folder)
        self.state=read_json(self.home/'state.json',{}) or {}
        self.settings,self.settings_error=load_settings(self.home/'settings.json')
        previous_status=self.state.get('status')
        previous_detail=self.state.get('detail')
        self.state.update(status='Stopped',detail='Ready to start. Saved work will be restored.',active=False,safe_to_close=not self.services.alive(),backend_pid=os.getpid(),backend_birth=birth(os.getpid()))
        self.state.setdefault('plan','incubator');self.state.setdefault('workers',[self.worker(0),self.worker(1)])
        self.state['plan_title']='Business incubator'
        self.batch=None;self.process=None;self.events=queue.Queue();self.want_pause=False;self.shutdown_at=None
        self.flow=self.load_flow(self.state['plan']);self.last_metrics=0;self.last_tail=0;self.tail_positions={}
        self.caffeinate=None;self.running=True
        if self.flow.data:
            jobs=[j for j in self.flow.data['jobs'] if j['status']=='running']
            if jobs:
                # Reconcile already returned children before considering a retry after a controller crash.
                self.reconcile_results()
                for j in jobs:
                    if j['status']=='running':j['status']='interrupted'
                self.flow.save();self.state.update(status='Recovery needed',detail='An earlier stage was interrupted. Safe Shutdown first, then Continue to retry only unfinished work.',safe_to_close=False)
            elif not self.flow.complete() and previous_status=='Needs attention':
                self.state.update(status='Needs attention',detail=previous_detail or 'A saved workflow needs your review.')
            elif not self.flow.complete() and previous_status not in ('Stopped','Safe to close',None):
                self.state.update(status='Paused',detail='Saved plan restored. Continue will run the next unfinished stage.',safe_to_close=False)
        if (self.home/'emergency-stop.json').exists():
            self.want_pause=True
            self.transition('Recovery needed','Emergency stop used. Current unsaved work may be lost. Use Safe Shutdown to verify cleanup, then Continue to recover saved work.')
        self.save()

    @staticmethod
    def worker(slot):return {'slot':slot,'stage':'Not assigned','activity':'Idle','job_id':None,'logs':[]}

    def load_flow(self,plan):
        path=self.home/('workflow-'+plan+'.json')
        if plan=='personal' and self.state.get('personal_idea_id'):path=self.personal.record(self.state['personal_idea_id'])
        return Workflow(self.config['workspace'],path)

    def reconcile_results(self):
        if not self.flow.data:return
        descriptor=read_json(Path(self.flow.data['project'])/'active-batch.json',{})
        journal=Path(descriptor.get('journal','/nonexistent'))
        if not journal.is_file():return
        valid_calls=set()
        for line in journal.read_text().splitlines():
            try:
                event=json.loads(line)
                if event.get('type')=='tool_use' and event.get('name')=='delegate_task':
                    actual=event.get('input',{}).get('tasks',[])
                    if isinstance(actual,str):actual=json.loads(actual)
                    if descriptor.get('expected_tasks') and assignment_matches(actual,descriptor['expected_tasks']):valid_calls.add(event.get('tool_call_id'))
                if event.get('type')!='tool_result' or event.get('name')!='delegate_task' or event.get('is_error'):continue
                if event.get('tool_call_id') not in valid_calls:continue
                results=indexed_results(json.loads(event['output']).get('results',[]),len(descriptor.get('job_ids',[])))
                for identifier,child in zip(descriptor.get('job_ids',[]),results):
                    job=next((j for j in self.flow.data['jobs'] if j['id']==identifier),None)
                    if job and job['status'] in ('running','interrupted','error'):
                        try:self.flow.accept(job,child)
                        except (ValueError,RuntimeError,OSError) as error:job['last_error']=str(error)
            except (ValueError,KeyError):continue

    def save(self):
        if self.state['status']=='Needs attention':
            detail = self.state.get('detail', 'The workflow stopped.')
            issue = self.state.get('workflow_issue')
            if not issue or issue['message']!=detail:
                jobs = self.flow.data['jobs'] if self.flow.data else []
                retryable = any(j['status'] in ('pending','interrupted') or
                                (j['status']=='error' and j.get('attempts',0)<3) for j in jobs)
                self.state['workflow_issue'] = {
                    'id':uuid.uuid4().hex, 'message':detail, 'can_continue':retryable
                }
        else:
            self.state.pop('workflow_issue',None)
        self.state['updated_at']=now()
        self.state['planner']=self.planner.snapshot()
        self.state['settings']=self.settings;self.state['settings_error']=self.settings_error
        self.state['personal_ideas']=self.personal.snapshots()
        worker_pid=self.process.pid if self.process is not None and self.process.poll() is None else None
        self.state['worker_pid']=worker_pid;self.state['worker_birth']=birth(worker_pid) if worker_pid else None
        self.state['project']=self.flow.data['project'] if self.flow.data else ''
        choices=BUILTINS+[{'id':p['id'],'title':p['title']} for p in self.catalog.values()]
        if self.flow.data and self.state['plan'] not in {p['id'] for p in choices}:
            choices.append({'id':self.state['plan'],'title':self.flow.data.get('definition',{}).get('title','Saved plan')})
        self.state['plans']=choices;self.state['plan_errors']=self.plan_errors;self.state['plans_folder']=str(self.plans_folder)
        self.state['plan_title']=next((p['title'] for p in choices if p['id']==self.state['plan']),'Saved plan')
        self.state['active']=self.batch is not None or self.state['status'] in ('Starting','Running','Pausing','Resuming','Shutting down','Cooling off')
        atomic(self.home/'state.json',self.state)

    def log(self,message,slot=None,kind='info'):
        for worker in self.state['workers'] if slot is None else [self.state['workers'][slot]]:
            worker['logs'].append({'id':uuid.uuid4().hex,'time':now(),'message':message,'kind':kind})
            worker['logs']=worker['logs'][-180:]
        with (self.home/'events.jsonl').open('a') as f:f.write(json.dumps({'time':now(),'slot':slot,'message':message,'kind':kind})+'\n')
        self.save()

    def transition(self,status,detail,safe=False):
        self.state.update(status=status,detail=detail,safe_to_close=safe)
        self.log(f'{status} — {detail}',kind='control')

    def awake(self,on):
        if on and (self.caffeinate is None or self.caffeinate.poll() is not None):
            self.caffeinate=subprocess.Popen(['/usr/bin/caffeinate','-i','-w',str(os.getpid())],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        elif not on and self.caffeinate is not None:
            self.caffeinate.terminate()
            try:self.caffeinate.wait(timeout=3)
            except subprocess.TimeoutExpired:self.caffeinate.kill();self.caffeinate.wait()
            self.caffeinate=None

    def command(self, data):
        action=data.get('action');plan=data.get('plan',self.state['plan'])
        if isinstance(action,str) and action.startswith('planner_'):
            self.planner_command(action,data);return
        if action in ('pause','shutdown','start','continue','personal_select','personal_submit') and not data.get('_planner'):
            self.planner.pause()
        if action in ('personal_select','personal_submit'):
            self.state['personal_request_id']=data.get('id','');self.state['personal_error']=''
            try:
                if self.batch or self.state['active']:raise ValueError('Pause or Safe Shutdown before switching ideas or submitting updates')
                identifier=data.get('idea_id','new')
                if action=='personal_select':
                    if not self.personal.get(identifier):raise ValueError('Saved idea was not found')
                else:identifier,_=self.personal.submit(identifier,data.get('text',''),data.get('title',''),data.get('jurisdiction'))
                self.state['personal_idea_id']=identifier;self.state['plan']='personal';self.flow=self.load_flow('personal')
                self.transition('Stopped','Personal idea restored. Open it to update or resume its saved stage.',safe=not self.services.alive())
                if action=='personal_submit' and data.get('run',True):self.command({'action':'start','plan':'personal'})
            except (ValueError,OSError,RuntimeError) as error:
                self.state['personal_error']=str(error);self.save()
            return
        if action=='settings':
            try:
                updated=validate_settings(data.get('settings'))
                if updated['max_active_workers']!=self.settings['max_active_workers'] and self.services.alive():raise ValueError('Safe Shutdown before changing active workers; then Save and Continue to load the matching memory profile.')
                atomic(self.home/'settings.json',updated)
                self.settings=updated;self.settings_error=''
                if self.batch:self.batch['limit']=stage_seconds(updated,self.batch['jobs'])
                self.state['settings_request_id']=data.get('id','')
                self.log(f"Settings saved — normal stages {updated['normal_minutes']} minutes; pitch writing {updated['pitch_minutes']} minutes; web searches {updated['web_searches_per_stage']} per worker stage. Current stage elapsed time still counts.",kind='control')
            except (ValueError,OSError) as error:
                self.settings_error=str(error);self.state['settings_request_id']=data.get('id','');self.save()
            return
        if action in ('start','continue') and (self.home/'emergency-stop.json').exists():
            raise RuntimeError('Emergency stop is locked. Use Safe Shutdown to verify cleanup before restarting work.')
        if action=='start':
            if self.batch or (self.state['status'] in ('Starting','Shutting down','Pausing') and not data.get('_planner')):return
            if self.state['status']=='Recovery needed':raise RuntimeError('Use Safe Shutdown to reconcile interrupted work before starting again')
            self.catalog,self.plan_errors=discover(self.plans_folder)
            if plan not in ('incubator','check','personal') and plan not in self.catalog:raise ValueError('Plan missing or invalid; check the Plans folder')
            self.state['plan']=plan;self.flow=self.load_flow(plan)
            if plan=='personal':
                if not self.flow.data:raise ValueError('Use New idea to enter a Personal Idea first')
                if self.flow.complete():
                    self.transition('Plan complete','This personal idea version finished. Open the idea and enter an update to investigate more.');return
            self.state['run_started']=time.time()
            self.transition('Starting','Starting the guarded model service and restoring checkpoints.')
            if hasattr(self.services,'env'):self.services.env['HERMES_ACTIVE_WORKERS']=str(self.settings['max_active_workers']);self.services.env['HERMES_FREE_RAM_GB']=str(self.settings['free_ram_gb'])
            self.services.resume()
            self.reconcile_results()
            if self.flow.complete() and plan=='incubator':self.flow.next_cycle()
            elif not self.flow.data or self.flow.complete():self.flow.create(plan,use_checkpoint=self.flow.data is None,definition=self.catalog.get(plan))
            self.flow.prepare_resume();self.want_pause=False
            self.transition('Running','Research-only plan started. No business launch or spending is authorized.')
            self.awake(True)
        elif action=='pause':
            if self.state['status'] in ('Paused','Safe to close','Stopped'):return
            self.want_pause=True
            self.transition('Pausing','No new assignments. Active workers may finish and save their stage.')
            self.services.pause()
        elif action=='continue':
            if self.batch or self.state['status']=='Shutting down':return
            if self.state['status']=='Recovery needed':raise RuntimeError('Safe Shutdown is required before retrying an unknown interrupted turn')
            self.flow=self.load_flow(self.state['plan'])
            if not self.flow.data:raise RuntimeError('Use Start to create the first plan')
            if self.flow.data.get('mode')=='personal' and self.flow.complete():
                self.transition('Plan complete','This personal idea version finished. Open the idea to add an update.');return
            self.state['run_started']=time.time()
            self.transition('Resuming','Restoring the last saved stage; completed jobs will not repeat.')
            if hasattr(self.services,'env'):self.services.env['HERMES_ACTIVE_WORKERS']=str(self.settings['max_active_workers']);self.services.env['HERMES_FREE_RAM_GB']=str(self.settings['free_ram_gb'])
            self.services.resume()
            self.reconcile_results()
            self.flow.prepare_resume();self.want_pause=False;self.awake(True)
            self.transition('Running','Continuing from the last verified checkpoint.')
        elif action=='shutdown':
            if self.state['status']=='Shutting down':return
            self.want_pause=True;self.shutdown_at=time.monotonic()+25
            self.transition('Shutting down','Saving active work. Remaining requests will be cancelled safely after a short grace period.')
            self.services.pause()
        else:raise ValueError('Unknown control action')

    def notify_pitch(self,job,phase):
        try:publish_pitch(self.home,self.flow,job,phase)
        except Exception:
            # Notifications are optional; a delivery failure must never invalidate saved work.
            pass

    def planner_command(self,action,data):
        try:
            if action=='planner_save':
                if self.batch or self.state['active']:raise ValueError('Pause and wait for the checkpoint before editing blocks')
                self.catalog,self.plan_errors=discover(self.plans_folder)
                self.planner.configure(data.get('blocks'),{p['id'] for p in BUILTINS}|set(self.catalog),{p['id'] for p in self.personal.snapshots()})
            elif action=='planner_play':
                if self.batch or self.state['status'] in ('Running','Starting','Resuming','Pausing','Shutting down'):raise ValueError('Pause current work and wait for its checkpoint before playing the planner')
                if self.state['status']=='Recovery needed':raise ValueError('Safe Shutdown is required before planner recovery')
                self.catalog,self.plan_errors=discover(self.plans_folder)
                self.planner.configure(self.planner.data['blocks'],{p['id'] for p in BUILTINS}|set(self.catalog),{p['id'] for p in self.personal.snapshots()})
                self.planner.play();self.start_planner_block()
            elif action=='planner_skip':
                if not self.planner.data['running']:raise ValueError('Start the planner before skipping a block')
                self.planner.request_advance();self.want_pause=True
                self.transition('Pausing','Safely skipping: waiting for active work to save before the next block.')
                self.services.pause()
            elif action=='planner_pause':self.command({'action':'pause'})
            else:raise ValueError('Unknown planner action')
            self.planner.data['error']='';self.save()
        except (ValueError,RuntimeError,OSError) as error:
            self.planner.pause(str(error))
            if self.state['status'] in ('Running','Starting','Resuming','Pausing'):
                self.want_pause=True;self.services.pause()
                self.transition('Pausing','Planner needs attention: '+str(error))
            self.save()

    def start_planner_block(self):
        block=self.planner.current()
        if not block:return
        if block['plan']=='pause':
            if self.batch:raise RuntimeError('A pause block must wait for the active checkpoint')
            if self.flow.data:self.flow.save()
            self.services.shutdown()
            self.planner.last=self.planner.clock()
            self.want_pause=False;self.awake(True)
            for worker in self.state['workers']:
                worker.update(stage='Planned pause',activity='Cooling off — model unloaded',job_id=None)
            self.transition('Cooling off',f"Planned pause for {block['minutes']} minutes. The next block will start automatically.",safe=False)
            return
        if block['plan']=='personal':
            if not self.personal.get(block.get('idea_id')):raise ValueError('Saved personal idea is unavailable')
            self.state['personal_idea_id']=block['idea_id']
        if self.flow.data:self.flow.save()
        self.command({'action':'start','plan':block['plan'],'_planner':True})
        self.log('Planner block '+str(self.planner.data['index']+1)+' started.',kind='control')

    def tick_planner(self):
        if not self.planner.data['running']:return
        if self.state['status'] in ('Needs attention','Recovery needed','Shutting down','Safe to close'):
            self.planner.pause(self.state.get('detail','Plan needs attention'));return
        complete=self.flow.complete() if self.flow.data else False
        block=self.planner.current()
        finite_complete=block['plan']!='pause' and complete and (self.flow.data.get('mode')!='incubator' or block['mode']=='until_finished')
        if self.planner.expired() or finite_complete:self.planner.request_advance()
        if self.planner.data['pending_advance']:
            if self.batch:
                if not self.want_pause:
                    self.want_pause=True;self.services.pause()
                    self.transition('Pausing','Planner block ended. Waiting for active work to save before advancing.')
                return
            if self.services.alive() and self.services.active().get('active_count',0):return
            if self.flow.data:self.flow.save()
            self.planner.advance();self.want_pause=False
            if self.planner.data['running']:self.start_planner_block()
            else:
                self.want_pause=True;self.services.pause();self.awake(False)
                for worker in self.state['workers']:worker['activity']='Planner finished — checkpoint saved'
                self.transition('Paused','Planner finished. All block checkpoints are saved.'+(' Use Safe Shutdown to unload the model.' if self.services.alive() else ' Model is unloaded.'))

    def jobs_for_batch(self):
        level=self.services.metrics().get('throttle',{}).get('level','normal')
        if level in ('heavy','extreme','frozen','emergency'):return []
        workers=1 if level=='medium' else self.settings['max_active_workers']
        jobs=self.flow.pending()[:workers]
        # Separate stage classes so each uses its selected timing and tool limits.
        if len({j['stage']=='pitch' for j in jobs})>1:return jobs[:1]
        if any(not self.flow.web_allowed(j) for j in jobs) and any(self.flow.web_allowed(j) for j in jobs):return jobs[:1]
        return jobs

    def launch(self):
        level=self.services.metrics().get('throttle',{}).get('level','normal')
        delay=admission_delay(level)
        if delay is None:return
        if delay>(admission_delay(self.admission_level) or 0):self.next_admission_at=max(self.next_admission_at,time.monotonic()+delay)
        self.admission_level=level
        if time.monotonic()<self.next_admission_at:return
        jobs=self.jobs_for_batch()
        if not jobs:return
        tasks=[self.flow.task(j) for j in jobs]
        for task,job in zip(tasks,jobs):
            limit=self.settings['web_searches_per_stage']
            rule=f'Up to {limit} web searches per worker stage (owner-adjustable in Settings), at most four extracted pages.' if self.flow.web_allowed(job) else 'No web tools are available in this stage.'
            task['context']='STAGE RESEARCH LIMITS: '+rule+'\n'+task['context']
        batch_id=uuid.uuid4().hex
        project=Path(self.flow.data['project']);journal=project/(batch_id+'.jsonl')
        prompt=('You are the native delegation dispatcher for a local control app. Call delegate_task DIRECTLY exactly ONCE, using the exact tasks array below. Pass tasks as a real JSON array, never a quoted string. Preserve the HC- identifiers. Do not perform the workers\' jobs yourself, do not add tasks, and do not call tool_call. After the real child results return, end with a brief dispatch summary. Report failures honestly.\nTASKS:\n'+json.dumps(tasks,ensure_ascii=False))
        prompt_path=project/(batch_id+'-assignment.txt');prompt_path.write_text(prompt)
        tasks_path=project/(batch_id+'-tasks.json');atomic(tasks_path,{'tasks':tasks})
        toolsets='delegation,web' if any(self.flow.web_allowed(j) for j in jobs) else 'delegation'
        if not self.services.rpc_python:raise RuntimeError('Hermes Python environment was not verified')
        cmd=[self.services.rpc_python,str(Path(__file__).with_name('native_delegate.py')),'--tasks',str(tasks_path),'--call-id',batch_id,'--tools',toolsets,'--workspace',str(self.flow.workspace),'--search-limit',str(self.settings['web_searches_per_stage']),'--settings-file',str(self.home/'settings.json')]
        for slot,j in enumerate(jobs):
            j.update(status='running',attempts=j.get('attempts',0)+1)
            self.state['workers'][slot].update(stage=self.flow.title(j),activity='Director preparing native assignment',job_id=j['id'])
            self.log('Assigned '+self.flow.title(j)+'. Waiting for a confirmed native child.',slot)
        for slot in range(len(jobs),2):
            queued=self.flow.pending()
            self.state['workers'][slot].update(stage=self.flow.title(queued[0]) if queued else 'Waiting',activity='Queued — one active worker to preserve memory' if queued and self.settings['max_active_workers']==1 else 'No assignment',job_id=None)
        self.flow.save()
        self.batch={'id':batch_id,'jobs':jobs,'journal':str(journal),'started':time.monotonic(),'limit':stage_seconds(self.settings,jobs),'wall_started':time.time(),'calls':0,'valid_call':None,'expected_tasks':tasks,'results':None,'session_id':None}
        atomic(project/'active-batch.json',{'batch_id':batch_id,'job_ids':[j['id'] for j in jobs],'expected_tasks':tasks,'journal':str(journal),'started_at':now()})
        self.process=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1,env=self.services.env,start_new_session=True)
        process=self.process
        def read():
            with journal.open('w',buffering=1) as stream:
                for line in process.stdout:
                    stream.write(line)
                    try:self.events.put(('event',batch_id,json.loads(line)))
                    except ValueError:
                        if line.startswith('Session: '):self.events.put(('session',batch_id,line.split(': ',1)[1].strip()))
            self.events.put(('exit',batch_id,process.wait()))
        threading.Thread(target=read,daemon=True).start();self.save()

    def event(self,kind,batch_id,payload):
        if not self.batch or self.batch['id']!=batch_id:return
        if kind=='session':self.batch['session_id']=payload;return
        if kind=='exit':self.finish(payload);return
        if payload.get('type')=='policy':self.log(payload.get('message','Research policy applied'),kind='warning' if payload.get('blocked') else 'info')
        if payload.get('type')=='tool_use' and payload.get('name')=='delegate_task':
            self.batch['calls']+=1
            args=payload.get('input',{}).get('tasks',[])
            if isinstance(args,str):
                try:args=json.loads(args)
                except ValueError:args=[]
            if assignment_matches(args,self.batch['expected_tasks']) and self.batch['valid_call'] is None:
                self.batch['valid_call']=payload.get('tool_call_id')
                for slot,(task,job) in enumerate(zip(args,self.batch['jobs'])):
                    token='HC-'+self.flow.data['cycle']+'-'+job['id']
                    if token not in json.dumps(task):continue
                    self.state['workers'][slot]['activity']='Native worker requested; sharing one model'
                    self.log('Native delegate_task requested for this stage.',slot)
            elif not assignment_matches(args,self.batch['expected_tasks']):
                self.log('The dispatcher changed an assignment. Its output will not advance the plan.',kind='warning')
            else:
                self.want_pause=True;self.state.update(status='Pausing',detail='Unexpected repeated delegation detected. Finishing current work, then holding the plan.')
                self.log('Unexpected repeated delegation detected; no later stage will be assigned automatically.',kind='warning')
        elif payload.get('type')=='tool_result' and payload.get('name')=='delegate_task':
            if payload.get('is_error'):
                self.log('Delegation call returned an error; awaiting a bounded correction.',kind='warning')
            else:
                try:
                    if payload.get('tool_call_id')!=self.batch['valid_call']:return
                    result=json.loads(payload.get('output','{}'));children=result.get('results',[])
                    self.batch['results']=indexed_results(children,len(self.batch['jobs']))
                except ValueError:self.log('Delegation output could not be read; stage will not be advanced.',kind='warning')
        elif payload.get('type')=='result' and payload.get('session_id'):self.batch['session_id']=payload['session_id']
        self.save()

    def memory_stop_reason(self):
        # The guard stays alive briefly while cancelling children: its stop record is authoritative.
        data=read_json(Path(self.config['runtime'])/'guard-stop.json',{}) or {}
        try:
            when=dt.datetime.fromisoformat(data.get('time','')).timestamp()
            floor=max((self.batch or {}).get('wall_started',self.state.get('last_batch_started',0)),self.state.get('run_started',0))
            if not floor or when<floor:return None
            reason=data.get('reason','')
            if not reason.startswith('resource ceiling: '):return None
            row=json.loads(reason.split(': ',1)[1])
            labels={'headroom_emergency_floor':'2 GB emergency floor reached','reserve_not_recovered_after_evaluation':'selected free RAM reserve did not recover','ai_soft_ceiling_exceeded':'AI memory operating limit exceeded','ai_hard_above_20gb':'20 GB AI memory ceiling exceeded','pressure_below_20pct':'system memory pressure too high'}
            triggers=', '.join(labels.get(x,x) for x in row.get('stop_triggers',[])) or 'recorded memory protection limit'
            return f"Memory protection stopped the model: {triggers}. At the stop: system headroom {row['available_bytes']/1e9:.2f} GB; selected reserve {row.get('thresholds',{}).get('minimum_headroom_bytes',4_000_000_000)/1e9:g} GB; measured AI {row['ai_physical_footprint_bytes']/1e9:.2f} GB. Live headroom may recover afterward. Interrupted stages were saved for retry."
        except (ValueError,KeyError,TypeError):return None

    def finish(self,code):
        resource_reason=self.memory_stop_reason()
        batch=self.batch;children=batch['results'] or []
        self.state['last_batch_started']=batch.get('wall_started',time.time())
        for slot,job in enumerate(batch['jobs']):
            try:
                if slot>=len(children):raise ValueError('No confirmed child result returned')
                self.flow.accept(job,children[slot])
                self.state['workers'][slot]['activity']='Checkpoint saved'
                self.log('Completed '+self.flow.title(job)+'. Result and checkpoint saved.',slot)
                if job.get('pitch_path'):
                    self.log('Finished proposal saved in Business Pitches.',slot)
                    self.notify_pitch(job,'ready')
            except Exception as e:
                job['status']='interrupted' if self.want_pause or resource_reason else 'error';job['last_error']=resource_reason or str(e)
                repair=(not resource_reason and slot<len(children) and self.flow.queue_review_repair(job,children[slot],e))
                if repair:
                    job['status']='interrupted' if self.want_pause else 'pending'
                    self.log('Review saved for one correction attempt: '+str(e),slot,kind='warning')
                elif (not self.want_pause and not resource_reason and isinstance(e,ValueError)
                      and slot<len(children) and children[slot].get('status')=='completed'
                      and self.flow.skip_unqualified_idea(job)):
                    self.state['workers'][slot]['activity']='Idea set aside — verification failed'
                    self.log('Set aside unqualified idea '+str(job['idea_id'])+' and continuing with the remaining work. '+str(e),slot,kind='warning')
                else:
                    self.log(('Interrupted — partial log preserved. ' if self.want_pause else 'Stage needs attention. ')+str(e),slot,kind='warning')
                    if not self.want_pause and not resource_reason:
                        self.state.update(status='Needs attention',detail=f"{self.flow.title(job)} stopped. {str(e)[:260]}")
        self.flow.save();self.batch=None;self.process=None
        level=self.services.metrics().get('throttle',{}).get('level','normal')
        self.next_admission_at=time.monotonic()+(admission_delay(level) or 0);self.admission_level=level
        if resource_reason:
            self.want_pause=True;self.shutdown_at=time.monotonic()
            self.state['resource_stop_detail']=resource_reason
            self.transition('Shutting down',resource_reason)
        if self.state['status']=='Needs attention':self.awake(False)
        self.save()

    def tail_workers(self):
        if not self.batch:return
        for slot,job in enumerate(self.batch['jobs']):
            token='HC-'+self.flow.data['cycle']+'-'+job['id']
            for path in (Path.home()/'.hermes/cache/delegation/live').glob('deleg_*/task-*.log'):
                try:
                    if path.stat().st_mtime<self.batch['wall_started']-1:continue
                    with path.open() as f:
                        head=f.read(6000)
                        if token not in head:continue
                        key=str(path);position=self.tail_positions.get(key,0);f.seek(position)
                        lines=f.readlines();self.tail_positions[key]=f.tell()
                    for line in lines:
                        match=re.search(r'\b(start|tool|result|final)\s*\|\s*(.*)',line)
                        if not match:continue
                        event,text=match.groups()
                        # Never expose private thinking text or entire fetched pages.
                        if event=='start':
                            message='Native worker started: '+self.flow.title(job);self.state['workers'][slot]['activity']='Working — one shared inference stream'
                            if job['stage']=='pitch':
                                self.notify_pitch(job,'started')
                        elif event=='tool':
                            if 'web_extract(' in text:
                                old=job.setdefault('attempted_source_urls',[])
                                for url in re.findall(r'https?://[^\s),]+',text):
                                    if url not in old and len(old)<12:old.append(url.rstrip("\"'"))
                                self.flow.save()
                            message='Tool: '+text[:250];self.state['workers'][slot]['activity']='Using '+text[:80]
                        elif event=='result':message='Tool returned: '+text.split(':',1)[0][:180]
                        else:
                            message='Worker finished; verifying its result.';self.state['workers'][slot]['activity']='Returned — waiting for validation'
                        self.log(message,slot)
                except OSError:continue

    def finish_shutdown(self):
        if self.process is not None:
            # SDK workers belong to this observed process, not to a detached GUI client.
            owned={pid:birth(pid) for pid in descendants({self.process.pid})}
            for pid,identity in owned.items():
                if identity and birth(pid)==identity:
                    try:os.kill(pid,signal.SIGTERM)
                    except ProcessLookupError:pass
            try:self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=5)
            for pid,identity in owned.items():
                if identity and birth(pid)==identity:
                    try:os.kill(pid,signal.SIGKILL)
                    except ProcessLookupError:pass
            if self.process.poll() is None:raise RuntimeError('A native worker process has not stopped')
        self.services.shutdown()
        if self.batch:
            for job in self.batch['jobs']:
                if job['status']=='running':job['status']='interrupted'
            self.flow.save();self.batch=None;self.process=None
        for w in self.state['workers']:w['activity']='Saved — safe to close'
        self.shutdown_at=None;self.awake(False)
        (self.home/'emergency-stop.json').unlink(missing_ok=True)
        reason=self.state.pop('resource_stop_detail',None)
        self.transition('Safe to close',reason+' Services are now stopped.' if reason else 'Plan records saved. Active requests stopped and the model unloaded.',safe=True)

    def tick(self):
        for path in sorted(self.commands.glob('*.json'),key=lambda p:p.stat().st_mtime):
            try:
                data=json.loads(path.read_text());path.unlink();self.command(data)
            except Exception as e:
                self.want_pause=True;self.transition('Needs attention',str(e))
        while not self.events.empty():self.event(*self.events.get())
        self.tick_planner()
        if self.shutdown_at is not None:
            if self.batch is None or time.monotonic()>=self.shutdown_at:self.finish_shutdown()
        elif self.want_pause and self.batch is None and self.state['status']=='Pausing':
            activity=self.services.active() if self.services.alive() else {'active_count':0}
            if activity.get('active_count')==0:
                self.awake(False)
                for w in self.state['workers']:w['activity']='Paused — checkpoint saved'
                self.transition('Paused','This plan is checkpointed. No new jobs will be assigned.')
        elif self.state['status']=='Running' and self.batch is None:
            if self.flow.complete():
                if self.flow.data.get('mode')=='incubator' and not self.want_pause:
                    previous=self.flow.next_cycle()
                    self.log('Cycle '+previous+' archived. Starting fresh ideas; existing pitches remain pending owner approval.',kind='control')
                    self.transition('Running','Previous cycle archived. Starting a fresh batch of ideas.')
                else:
                    self.awake(False)
                    self.transition('Plan complete','This plan finished. Saved reports are ready to review.')
            elif self.flow.pending():self.launch()
            else:
                self.awake(False)
                self.transition('Needs attention','No runnable stage. Saved stage errors or unresolved dependencies need attention; Start or Continue will retry eligible work.')
        if self.batch and time.monotonic()-self.batch['started']>self.batch.get('limit',600):
            self.want_pause=True;self.shutdown_at=time.monotonic()
            self.log('Stage time limit reached. Saving logs and stopping actual gateway work.',kind='warning')
        if time.monotonic()-self.last_tail>2:self.tail_workers();self.last_tail=time.monotonic()
        if time.monotonic()-self.last_metrics>3:
            self.catalog,self.plan_errors=discover(self.plans_folder)
            m=self.services.metrics();self.state['model_gb']=m.get('model_allocated_bytes',0)/1e9 if self.services.alive() else 0
            self.state['headroom_gb']=m.get('available_bytes',0)/1e9
            level=m.get('throttle',{}).get('level','normal')
            if level!=self.state.get('memory_throttle','normal'):
                self.state['memory_throttle']=level
                self.log('Memory control: '+level+'. Free RAM target '+str(self.settings['free_ram_gb'])+' GB; emergency floor 2 GB.',kind='control')
            late_reason=self.memory_stop_reason() if self.state['status']=='Needs attention' else None
            if late_reason:
                self.want_pause=True;self.shutdown_at=time.monotonic();self.state['resource_stop_detail']=late_reason
                for job in self.flow.data['jobs'] if self.flow.data else []:
                    if job['status']=='error' and job.get('last_error','').startswith('Hermes child did not complete: interrupted'):job['status']='interrupted';job['last_error']=late_reason
                if self.flow.data:self.flow.save()
                self.transition('Shutting down',late_reason)
            if self.state['status'] in ('Running','Pausing','Resuming') and not self.services.alive():
                self.want_pause=True;self.shutdown_at=time.monotonic()
                self.transition('Shutting down','The resource guard stopped the service. Cancelling unavailable-model retries and saving interrupted stages.')
            self.last_metrics=time.monotonic();self.save()

    def ensure_hermes_feed(self):
        # Isolated UI/tests must never publish fixture sessions to the owner's Hermes database.
        if self.home.resolve()!=(Path.home()/'.hermes/control-center').resolve():return
        process=getattr(self,'feed_process',None)
        if process is not None and process.poll() is None:return
        if time.monotonic()<getattr(self,'feed_retry_at',0):return
        self.feed_retry_at=time.monotonic()+30
        roots=sorted((Path.home()/'.hermes/installs').glob('*/environments/*/venv/bin/python'),key=lambda p:p.stat().st_mtime,reverse=True)
        if not roots:return
        log=self.home/'hermes-feed.log'
        if log.exists() and log.stat().st_size>1_000_000:log.replace(log.with_suffix('.log.1'))
        try:
            with log.open('a') as output:
                self.feed_process=subprocess.Popen([str(roots[0]),str(Path(__file__).with_name('hermes_feed.py')),'--home',str(self.home),'--parent',str(os.getpid())],stdout=output,stderr=output,env=self.services.env)
            self.state['feed_pid']=self.feed_process.pid;self.state['feed_birth']=birth(self.feed_process.pid)
        except OSError as error:self.log('Hermes activity chat unavailable: '+str(error),kind='warning')

    def run(self):
        while self.running:
            self.ensure_hermes_feed()
            try:self.tick()
            except Exception as e:
                self.want_pause=True
                self.transition('Needs attention','Control operation failed: '+str(e))
            time.sleep(.4)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--config',required=True);parser.add_argument('--home',default=str(Path.home()/'.hermes/control-center'))
    args=parser.parse_args();home=Path(args.home);home.mkdir(parents=True,exist_ok=True)
    lock=(home/'supervisor.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    supervisor=Supervisor(home,json.loads(Path(args.config).read_text()))
    # UI process exit never cancels work. An explicit shutdown command owns cancellation.
    signal.signal(signal.SIGTERM,lambda *_:setattr(supervisor,'running',False))
    supervisor.run()
    feed=getattr(supervisor,'feed_process',None)
    if feed is not None and feed.poll() is None:
        feed.terminate()
        try:feed.wait(timeout=3)
        except subprocess.TimeoutExpired:feed.kill()
    supervisor.awake(False)

if __name__=='__main__':main()
