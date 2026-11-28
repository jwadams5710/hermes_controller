"""Read-only Hermes activity chats, copied from controller checkpoints and redacted transcripts.
No model requests, gateway ownership changes, direct SQL writes, or agent controls.
"""
from pathlib import Path
import argparse,fcntl,hashlib,json,os,re,sys,time

# 'webui' is Hermes's existing foreign-writer history type: native viewers mount it read-only.
# A custom source label would be adopted as a writable GUI chat, which is inappropriate here.
INTRO="""# Hermes Control 3 — live activity
This read-only chat follows the controller's existing work. Start, Pause, Continue and Safe Shutdown remain in Hermes Control 3. Viewing this chat starts no additional AI work.
Drafts, local-model reasoning and unverified research are not final conclusions. Only verified stage results and owner-approved actions may advance. Updates arrive in small batches while the controller is open.
"""

def read(path,default=None):
    try:return json.loads(Path(path).read_text())
    except (OSError,ValueError):return default

def atomic(path,data):
    path=Path(path);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data,indent=2));tmp.replace(path)

def cycle_title(flow):
    if flow.get('mode')=='personal':
        request=flow['personal_request'];return 'Hermes Control 3 — '+request['title']+' — v'+str(request['version'])
    return 'Hermes Control 3 — Business Incubator — '+flow['cycle'][-6:]

class Feed:
    def __init__(self,db,redact):
        self.db=db;self.redact=redact;self.sid=None;self.seen=set();self.offsets={}
    def post(self,key,text,reasoning=None):
        uid='hc-feed-'+hashlib.sha256((self.sid+'|'+key).encode()).hexdigest()
        if uid in self.seen:return False
        body=self.redact(text[:24000])
        thought=self.redact(reasoning[:12000]) if reasoning else None
        if not body and not thought:return False
        self.db.append_message(self.sid,role='assistant',content=body,reasoning_content=thought,message_uid=uid)
        self.seen.add(uid);return True
    def select(self,flow):
        sid='hermes-control-view-'+flow['cycle']
        if self.sid!=sid:
            self.db.ensure_session(sid,source='webui',model='incubator-qwen9b')
            self.sid=sid;self.seen={m.get('message_uid') for m in self.db.get_messages(sid)}
            self.db.set_session_title(sid,cycle_title(flow))
            self.post('intro',INTRO+'\nCycle: '+flow['cycle'])
    def transcript(self,path,label):
        path=Path(path);key=str(path);position=self.offsets.get(key,0)
        size=path.stat().st_size
        if size<position:position=0
        with path.open('rb') as f:
            f.seek(position);chunk=f.read(262144)
        # Keep partial lines for next poll; offsets/UIDs are bytes, not Unicode characters.
        end=chunk.rfind(b'\n')+1
        if not end:return
        for line in chunk[:end].splitlines(keepends=True):
            offset=position;position+=len(line)
            match=re.match(r'(\d\d:\d\d:\d\d)\s+(user|start|assistant|think|tool|result|final)\s*\|\s*(.*)',line.decode('utf-8',errors='replace').rstrip())
            if not match:continue
            clock,kind,text=match.groups()
            if kind=='think':self.post(key+':'+str(offset),'**'+label+' — model reasoning ('+clock+')**',reasoning=text)
            else:self.post(key+':'+str(offset),'**'+label+' — '+{'user':'assignment','start':'started','assistant':'draft output','tool':'search/tool','result':'tool result','final':'returned (awaiting controller validation)'}.get(kind,kind)+' ('+clock+')**\n\n'+text)
        self.offsets[key]=position
    def sync(self,flow,state,live_root):
        self.select(flow);root=Path(live_root).resolve();jobs=flow.get('jobs',[])
        for update in flow.get('workflow_updates',[]):self.post('workflow-update:'+update['id'],'## Workflow / prompt update\n\n'+update['text'])
        # Locate only this cycle's native delegation logs; never mirror unrelated chats.
        candidates={j['id']:[] for j in jobs}
        for path in root.glob('*/task-*.log'):
            if path.is_symlink() or not path.resolve().is_relative_to(root):continue
            try:
                with path.open() as f:header=f.read(6000)
            except OSError:continue
            for job in jobs:
                token='HC-'+flow['cycle']+'-'+job['id']
                if token+' |' in header:candidates[job['id']].append(path)
        ideas={i['id']:i.get('name','') for i in flow.get('ideas',[])}
        for job in jobs:
            if job['status']=='pending' and not job.get('attempts'):continue
            label=job['stage'].capitalize()+' · '+job['id']
            if job.get('idea_id') in ideas:label+=' · '+ideas[job['idea_id']]
            self.post('job:'+job['id'],'## '+label+'\nAssigned by Hermes Control 3.')
            for path in sorted(candidates[job['id']],key=lambda p:p.stat().st_mtime):
                self.transcript(path,label)
            if job.get('result'):
                result=job['result'];text=result.get('report','')
                project=Path(flow['project']);report=project/(job['id']+'.md')
                if report.is_file():text=report.read_text()
                # Long reports stay in their canonical file; the chat links the full artifact.
                text=text[:22000]+('\n\n[Full report]('+report.as_uri()+')' if report.is_file() else '')
                for field in ('pitch_path','pdf_path'):
                    if job.get(field):text+='\n\n['+('Pitch PDF' if field=='pdf_path' else 'Pitch Markdown')+']('+Path(job[field]).as_uri()+')'
                self.post('result:'+job['id'],'## Saved stage result — '+label+'\n\n'+text)
            elif job.get('last_error'):
                self.post('error:'+job['id']+':'+str(job.get('attempts',0))+':'+job['last_error'],'**Stage interrupted or needs attention — '+label+'**\n\n'+job['last_error'])
        status=state.get('status','Unknown')
        self.post('status:'+status+':'+str(state.get('run_started','')),'**Controller: '+status+'**\n\n'+state.get('detail',''))
        return {'session_id':self.sid,'title':cycle_title(flow),'messages_synced':len(self.seen),'last_sync':time.time(),'last_error':''}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--home',required=True);parser.add_argument('--hermes-root',default=str(Path.home()/'.hermes/hermes-agent'));parser.add_argument('--parent',type=int);parser.add_argument('--once',action='store_true');args=parser.parse_args()
    home=Path(args.home);home.mkdir(parents=True,exist_ok=True)
    lock=(home/'hermes-feed.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    sys.path.insert(0,args.hermes_root)
    from hermes_state import SessionDB
    from agent.redact import redact_sensitive_text
    db=SessionDB();feed=Feed(db,lambda text:redact_sensitive_text(text,force=True) or '')
    try:
        while not args.parent or os.getppid()==args.parent:
            try:
                state=read(home/'state.json',{});plan=state.get('plan','incubator')
                if not re.fullmatch(r'[a-zA-Z0-9_-]+',plan):raise ValueError('Invalid plan identifier')
                record=home/('workflow-'+plan+'.json')
                if plan=='personal':
                    idea=state.get('personal_idea_id','')
                    if not re.fullmatch(r'idea-[0-9a-f]{12}',idea):raise ValueError('Select a personal idea to track')
                    record=home/('workflow-personal-'+idea+'.json')
                flow=read(record)
                if flow:atomic(home/'hermes-feed.json',feed.sync(flow,state,Path.home()/'.hermes/cache/delegation/live'))
            except Exception as error:
                atomic(home/'hermes-feed.json',{'last_error':type(error).__name__+': '+str(error)[:300],'last_sync':time.time()})
            if args.once:break
            time.sleep(3)
    finally:db.close()

if __name__=='__main__':main()
