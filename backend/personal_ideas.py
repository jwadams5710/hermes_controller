"""Versioned personal requests; independent checkpoints, no automatic business launch."""
from pathlib import Path
import json,re,uuid
from workflow import atomic,now,Workflow

class PersonalIdeas:
    def __init__(self,home,workspace):
        self.home=Path(home);self.workspace=Path(workspace)
        self.index_path=self.home/'personal-ideas.json'
    def load(self):
        if not self.index_path.exists():return {'version':1,'ideas':[]}
        data=json.loads(self.index_path.read_text())
        if data.get('version')!=1 or not isinstance(data.get('ideas'),list):raise ValueError('Personal ideas index needs attention')
        return data
    def record(self,identifier):
        if not re.fullmatch(r'idea-[0-9a-f]{12}',identifier):raise ValueError('Invalid personal idea identifier')
        return self.home/('workflow-personal-'+identifier+'.json')
    def get(self,identifier):
        return next((i for i in self.load()['ideas'] if i['id']==identifier),None)
    def snapshots(self):
        result=[]
        for idea in self.load()['ideas']:
            path=self.record(idea['id']);flow=json.loads(path.read_text()) if path.exists() else None
            status='Complete' if flow and all(j['status']=='completed' for j in flow['jobs']) else 'Saved'
            if flow and any(j['status']=='error' for j in flow['jobs']):status='Needs attention'
            result.append({**idea,'status':status,'has_checkpoint':bool(flow)})
        return sorted(result,key=lambda i:i.get('updated_at',''),reverse=True)
    def submit(self,identifier,text,title='',jurisdiction=None):
        if not isinstance(text,str) or len(text)>12000:raise ValueError('Idea or update must be text, at most 12,000 characters')
        if not isinstance(title,str) or len(title)>60 or len(title.split())>2:raise ValueError('Use a title of one or two words, up to 60 characters')
        if jurisdiction is not None and (not isinstance(jurisdiction,str) or len(jurisdiction)>200):raise ValueError('Jurisdiction must be text, up to 200 characters')
        data=self.load();existing=None if identifier=='new' else self.get(identifier)
        if identifier!='new' and existing is None:raise ValueError('Saved idea was not found')
        if not text.strip():
            if not existing:raise ValueError('Enter your idea before starting')
            changed=(title.strip() and title.strip()!=existing['title']) or (jurisdiction is not None and jurisdiction.strip()!=existing.get('jurisdiction',''))
            if not changed:return existing['id'],False
            text='Update the saved title/jurisdiction as supplied and reassess affected conclusions.'
        text=text.strip();identifier=existing['id'] if existing else 'idea-'+uuid.uuid4().hex[:12]
        path=self.record(identifier);old=json.loads(path.read_text()) if path.exists() else None
        version=(existing or {}).get('version',0)+1
        if not title.strip():
            words=[w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]*",text) if w.lower() not in {'i','a','an','the','want','to','my','idea','is','for','make','build','would','like'}]
            title=(existing or {}).get('title') or ' '.join(words[:2]).title()[:60].strip() or 'Personal Idea'
        if any(i['id']!=identifier and i['title'].casefold()==title.strip().casefold() for i in data['ideas']):raise ValueError('That short title is already used; choose a different title')
        jurisdiction=(existing or {}).get('jurisdiction','') if jurisdiction is None else jurisdiction.strip()
        request={'id':identifier,'title':title.strip(),'version':version,'original_idea':old.get('personal_request',{}).get('original_idea',text) if old else text,'update':text if old else '', 'jurisdiction':jurisdiction,'submitted_at':now()}
        updates=list(old.get('personal_request',{}).get('updates',[])) if old else []
        if old:updates.append({'version':version,'text':text,'jurisdiction':jurisdiction})
        if len(request['original_idea'])+sum(len(u['text']) for u in updates)>36000:raise ValueError('Accumulated instructions exceed 36,000 characters; submit a consolidated new idea to keep context reliable')
        request['updates']=updates
        if old:atomic(Path(old['project'])/'version-checkpoint.json',old)
        prior=[]
        if old:
            # Full originals remain on disk; keep the model's handoff bounded.
            for job in old.get('jobs',[]):
                if job['stage'].endswith('_part'):continue
                if job.get('result'):prior.append({'stage':job['stage'],'round':job['round'],'result':json.dumps(job['result'],ensure_ascii=False)[:6000]})
            request['previous_project']=old['project'];request['prior_work']=prior[-8:]
        from personal_parallel import streams_from_text
        request['parallel']=True
        request['workstreams']=streams_from_text(text,old.get('personal_request',{}).get('workstreams') if old else None)
        flow=Workflow(self.workspace,path);flow.create_personal(request)
        entry={'id':identifier,'title':title.strip(),'version':version,'summary':text[:500],'jurisdiction':jurisdiction,'updated_at':now()}
        data['ideas']=[i for i in data['ideas'] if i['id']!=identifier]+[entry];atomic(self.index_path,data)
        return identifier,True
