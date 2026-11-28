"""Independent personal-idea workstreams with explicit synthesis barriers."""
import json,re
from plans import RULES
from review_quality import add_review_schema,_validate_objections,_substantive,validate_responses,latest_primary_review,objection_references
DEFAULT_STREAMS=[{'id':'A','title':'Feasibility','instructions':'Investigate practical feasibility, constraints, legal/operating requirements when relevant, licences, owner duties and dependencies. Seek a workable path and document evidence gaps.'},{'id':'B','title':'Implementation','instructions':'Investigate technology, models/tools/platforms, economics, costs, evidence/data, testing, deployment and failure recovery. Seek a workable implementation and document evidence gaps.'}]
PARTS={'research_part','critic_part','revision_part'}

def streams_from_text(text,fallback=None):
    matches=list(re.finditer(r'(?im)^\[WORKSTREAM ([AB])\]\s*$',text))
    found={}
    for i,m in enumerate(matches):
        body=text[m.end():matches[i+1].start() if i+1<len(matches) else len(text)].strip()
        title,_,instructions=body.partition('\n')
        found[m[1]]={'id':m[1],'title':title.strip()[:50] or m[1],'instructions':(instructions.strip() or body)[:3000]}
    if set(found)=={'A','B'}:return [found['A'],found['B']]
    return [dict(x) for x in (fallback or DEFAULT_STREAMS)]

def parallel(flow):return flow.get('mode')=='personal' and flow.get('personal_request',{}).get('parallel',False)
def parts(flow,stage,r):return [j for j in flow['jobs'] if j['stage']==stage and j['round']==r]
def finished(flow,stage,r):return [j for j in parts(flow,stage,r) if j['status']=='completed']
def both(flow,stage,r):return len(finished(flow,stage,r))==2

def add_parts(w,stage,r):
    for stream in w.data['personal_request']['workstreams']:
        identifier=f"{stage}-{stream['id']}-r{r}"
        if not any(j['id']==identifier for j in w.data['jobs']):
            label={'research_part':'Research','critic_part':'Criticism','revision_part':'Revising'}[stage]
            w.data['jobs'].append({'id':identifier,'stage':stage,'idea_id':1,'round':r,'status':'pending','attempts':0,'workstream':stream['id'],'title':label+' — '+stream['title']+(' ('+str(r)+' of 3)' if stage!='research_part' else '')})

def ready(flow,job):
    stage=job['stage'];r=job['round'];entry=flow.get('parallel_entry_round',1)
    if stage=='research_part':return r==entry and (r==1 or bool(finished(flow,'revision',r-1)))
    if stage=='approach':return both(flow,'research_part',1)
    if stage=='synthesis':return both(flow,'research_part',r)
    barrier=bool(finished(flow,'approach',1)) and (r==1 or bool(finished(flow,'revision',r-1)))
    if entry>1 and r>=entry:barrier=barrier and bool(finished(flow,'synthesis',entry))
    if stage=='critic_part':return barrier
    if stage=='critic':return both(flow,'critic_part',r)
    if stage=='revision_part':return bool(finished(flow,'critic',r)) and barrier
    if stage=='revision':return both(flow,'revision_part',r) and bool(finished(flow,'critic',r))
    if stage=='pitch':return bool(finished(flow,'revision',3)) and barrier_for_pitch(flow)
    return False

def barrier_for_pitch(flow):
    return all(finished(flow,'critic',r) and finished(flow,'revision',r) for r in range(1,4))

def refs_for(w,job):
    review=latest_primary_review(w.data,job)
    return [r for r in objection_references(review) if r['id'].startswith(job['workstream']+str(job['round'])+'-')]

def task(w,job):
    stage=job['stage'];r=job['round'];stream=next(s for s in w.data['personal_request']['workstreams'] if s['id']==job['workstream'])
    schema={'type':'object','properties':{'report':{'type':'string','maxLength':6000}},'required':['report']}
    goal='Work independently on '+stream['title']+'. '+stream['instructions']+' Keep other workstream assumptions visible; flag cross-stream conflicts and do not make unsupported legal/profit claims. Follow the owner objective and explicit capital/risk limits.'
    if stage=='research_part':
        schema['required']+=['sources'];schema['properties']['sources']={'type':'array','minItems':1,'maxItems':6,'items':{'type':'object','properties':{'url':{'type':'string'},'finding':{'type':'string'}},'required':['url','finding']}}
        goal+=' Investigate this portion with actual searches and fetched primary sources. Return a practical, evidence-based report and sources with URL/finding; label unresolved jurisdiction or facts unknown. Reuse provided prior research and focus on unresolved questions rather than repeat completed work.'
    elif stage=='critic_part':
        add_review_schema(schema,'critic',r);ob=schema['properties']['objections'];ob['minItems']=1 if r==1 else 0;ob['maxItems']=3
        schema['properties']['resolution_summary']={'type':'string'}
        ob['items']['properties']['id']['pattern']='^'+stream['id']+str(r)+'-[A-Za-z0-9_-]{1,35}$'
        for k,v in ob['items']['properties'].items():
            if k not in ('id','severity'):v['maxLength']=1200
        goal+=' Independently challenge the merged plan in your assigned domain. Return specific structured objections, with unique IDs beginning '+stream['id']+str(r)+'-. Fields: id,claim,problem,severity,evidence_or_uncertainty,required_fix. Initial round needs a material domain objection; later rounds may return zero only with a substantive resolution_summary explaining prior concerns checked/resolved. Never manufacture objections or soften critical risks. Note dependencies on the other stream.'
    else:
        add_review_schema(schema,'revision',r);refs=refs_for(w,job);field=schema['properties']['responses'];field['minItems']=field['maxItems']=len(refs)
        field['items']['properties']['objection_id']['enum']=[x['id'] for x in refs]
        for k,v in field['items']['properties'].items():
            if k not in ('objection_id','status'):v['maxLength']=1200
        goal+=' Repair ONLY these assigned critic IDs, returning one response each with objection_id,status resolved/unresolved,explanation,change_or_remaining_risk: '+json.dumps(refs,ensure_ascii=False)+'. Include a coherent proposed domain plan in report. Preserve unresolved concerns and explicitly flag changes affecting the other domain. With no assigned IDs, verify the domain plan and return responses:[]. Do not claim another stream has approved a dependency.'
    return {'goal':'HC-'+w.data['cycle']+'-'+job['id']+' | '+goal,'context':RULES+'\n'+w.context(job),'output_schema':schema}

def validate_part(w,job,result):
    stage=job['stage'];r=job['round']
    if stage=='research_part':
        if len(result.get('report',''))<250:raise ValueError('Research workstream needs a substantive report')
    elif stage=='critic_part':
        objections=_validate_objections(result,1 if r==1 else 0)
        prefix=job['workstream']+str(r)+'-'
        if any(not o['id'].startswith(prefix) for o in objections):raise ValueError('Workstream critic IDs need the assigned prefix '+prefix)
        if not objections:_substantive(result.get('resolution_summary'),'Resolved earlier concerns',minimum=8)
        result['_review_round']=r
    else:validate_responses(result,refs_for(w,job))

def context_roles(flow,job):
    completed=[j for j in flow['jobs'] if j.get('result')]
    if job['stage']=='pitch':selected=[j for j in completed if j['stage'] not in PARTS]
    elif job['stage']=='revision':selected=[j for j in completed if j['stage'] not in PARTS or (j['stage']=='revision_part' and j['round']==job['round'])]
    elif job['stage'] in ('approach','synthesis'):selected=[j for j in completed if j['stage'] not in PARTS or (j['stage']=='research_part' and j['round']==job['round'])]
    else:selected=[j for j in completed if j['stage'] not in PARTS]
    return [{'stage':j['stage'],'round':j['round'],'output':j['result']} for j in selected]

def after_part(w,job):
    stage=job['stage'];r=job['round']
    if not both(w.data,stage,r):return
    if stage=='research_part':w.add('approach' if r==1 else 'synthesis',1,r)
    elif stage=='revision_part':w.add('revision',1,r)
    else:
        from review_quality import _words
        items=finished(w.data,'critic_part',r);objections=[]
        for item in items:
            for original in item['result']['objections']:
                existing=next((o for o in objections if _words(o['claim'])==_words(original['claim']) or _words(o['problem'])==_words(original['problem'])),None)
                if existing:
                    existing.setdefault('also_raised_by',[]).append(original['id'])
                    levels=['low','medium','high','critical'];existing['severity']=max([existing['severity'],original['severity']],key=levels.index)
                    for k in ('evidence_or_uncertainty','required_fix'):existing[k]=(existing[k]+' / '+original[k])[:6000]
                else:objections.append(dict(original))
        result={'report':'\n\n'.join('## '+i['title']+'\n'+i['result']['report'] for i in items),'objections':objections,'resolution_summary':' '.join(i['result'].get('resolution_summary','') for i in items)}
        w.add('critic',1,r);merged=next(j for j in w.data['jobs'] if j['id']=='critic-1-r'+str(r));merged['derived_from']=[j['id'] for j in items]
        w.accept(merged,{'status':'completed','summary':json.dumps(result),'model':'controller-merge','derived_from':merged['derived_from'],'tool_trace':[]})

def validate_merged_revision(w,job,result):
    for part in finished(w.data,'revision_part',job['round']):
        for response in part['result']['responses']:
            merged=next(r for r in result['responses'] if r['objection_id']==response['objection_id'])
            if response['status']=='unresolved' and merged['status']=='resolved':raise ValueError('Synthesis must not silently upgrade an unresolved workstream objection')
    if len(result.get('report',''))<500:raise ValueError('Merged revision needs a coherent updated plan, not a status index')
    if not isinstance(result.get('cross_stream_conflicts'),list):raise ValueError('Merged revision must disclose cross-stream conflicts or explicitly return an empty list')

def enable_at_checkpoint(w,streams,prompt_update):
    if not finished(w.data,'revision',2) or any(j['status']=='running' for j in w.data['jobs']):raise ValueError('Expected a saved repair-round-2 checkpoint')
    pending=[j for j in w.data['jobs'] if j['status']!='completed']
    if any(j['id']!='critic-1-r3' for j in pending):raise ValueError('Checkpoint moved; migration needs reassessment')
    w.data['jobs']=[j for j in w.data['jobs'] if j['status']=='completed']
    request=w.data['personal_request'];request.update(parallel=True,workstreams=streams)
    request.setdefault('updates',[]).append({'version':request['version'],'type':'workflow_routing','text':prompt_update})
    w.data.setdefault('workflow_updates',[]).append({'id':'parallel-routing-v1','text':prompt_update})
    w.data['parallel_entry_round']=3
    add_parts(w,'research_part',3);w.save()
