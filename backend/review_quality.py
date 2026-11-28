"""Review contracts and conservative legacy audit; structure is not proof of truth."""
import re

REVIEW_STAGES={'critic','revision','final'}
OBJECTION_FIELDS=('id','claim','problem','severity','evidence_or_uncertainty','required_fix')
STOPWORDS=set('a an the of to and or in on for is are be as it its this that with from by at has have had was were will would should can could may must not no any all more much very each their there then than only needs need required review report stage complete completed current cycle next ready proceed provide provided primary final critic criticism research systematic challenge verified verification done task'.split())
PLACEHOLDERS={'tbd','todo','unknown','none','na','not applicable','needs more research','insufficient evidence','risk exists','requires review','check assumptions','everything looks good'}
SEVERITIES={'low','medium','high','critical'}


def _words(text):return {w for w in re.findall(r'[a-z][a-z0-9_-]*',text.lower()) if w not in STOPWORDS and not w.startswith(('obj-','legacy-'))}

def _substantive(value,label,minimum=4):
    if not isinstance(value,str) or not value.strip() or len(value)>6000:raise ValueError(label+' must contain a specific bounded explanation')
    normalized=re.sub(r'[^a-z0-9 ]',' ',value.lower());normalized=' '.join(normalized.split())
    if normalized in PLACEHOLDERS or len(_words(value))<minimum:raise ValueError(label+' is generic or empty; name the actual assumption, failure mechanism, evidence gap or corrective action')
    sentences=[re.sub(r'\s+',' ',s.strip().lower()) for s in re.split(r'[.!?\n]+',value) if s.strip()]
    if len(sentences)>=4 and len(set(sentences))<=len(sentences)/2:raise ValueError(label+' repeats filler instead of giving a substantive assessment')


def looks_status_only(report):
    if not isinstance(report,str) or not report.strip():return True
    lowered=report.lower()
    status=bool(re.search(r'current (?:cycle )?status|ready to proceed|ready for (?:the )?(?:primary|final|revision)|next stage|needs systematic challenge|(?:research|stage|task|review) (?:is |has been )?(?:completed|complete)|awaiting (?:the )?(?:primary|final|critic)|will (?:now )?(?:begin|provide|start)|proceed to (?:the )?(?:primary|final|critic|revision)',lowered))
    explicit=len(re.findall(r'(?m)^\s*(?:#{1,6}\s*)?(?:\d+[.)]|(?:\*\*)?(?:claim|challenge|problem|objection)\s*[:—-])',lowered))
    causal=len(set(re.findall(r'\b(?:because|unless|unverified|uncertain|unsupported|refund|loss|failure|fails|risk|conversion|overstated|understated)\b',lowered)))
    return status and explicit<3 and causal<2


def _validate_objections(result,minimum=2):
    objections=result.get('objections')
    if not isinstance(objections,list) or not minimum<=len(objections)<=20:
        raise ValueError(f'Review needs at least {minimum} distinct material objections, not a status update')
    ids=set();pairs=set();claims=set();problems=set()
    for objection in objections:
        if not isinstance(objection,dict):raise ValueError('Each objection must contain structured fields')
        identifier=objection.get('id')
        if not isinstance(identifier,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,47}',identifier) or identifier in ids:raise ValueError('Objection IDs must be unique stable identifiers')
        ids.add(identifier)
        if objection.get('severity') not in SEVERITIES:raise ValueError('Objection severity must be low, medium, high or critical')
        for key in ('claim','problem','evidence_or_uncertainty','required_fix'):_substantive(objection.get(key),'Objection '+identifier+' '+key)
        claim=frozenset(_words(objection['claim']));problem=frozenset(_words(objection['problem']));pair=(claim,problem)
        if pair in pairs or claim in claims or problem in problems:raise ValueError('Objections repeat the same claim or failure mechanism; provide distinct material challenges')
        pairs.add(pair);claims.add(claim);problems.add(problem)
        if claim==problem:raise ValueError('An objection must explain why the claim may fail, not restate it')
    return objections


def add_review_schema(schema,stage,round_=1):
    if stage not in REVIEW_STAGES:return schema
    if stage in ('critic','final'):
        schema['required']+=['objections']
        schema['properties']['objections']={'type':'array','minItems':2 if round_==1 else 0,'maxItems':20,'items':{'type':'object','properties':{k:({'type':'string','enum':sorted(SEVERITIES)} if k=='severity' else {'type':'string'}) for k in OBJECTION_FIELDS},'required':list(OBJECTION_FIELDS)}}
    if stage=='revision':
        fields=('objection_id','status','explanation','change_or_remaining_risk')
        schema['required']+=['responses']
        schema['properties']['responses']={'type':'array','minItems':3,'items':{'type':'object','properties':{k:({'type':'string','enum':['resolved','unresolved']} if k=='status' else {'type':'string'}) for k in fields},'required':list(fields)}}
    if stage=='final':
        schema['required']+=['decision_rationale','resolved_ids','unresolved_ids']
        schema['properties'].update(decision_rationale={'type':'string'},resolved_ids={'type':'array','items':{'type':'string'}},unresolved_ids={'type':'array','items':{'type':'string'}})
    return schema


def objection_references(result):
    """Use explicit new IDs, or preserve numbered legacy claims without inventing a new review."""
    if not isinstance(result,dict):raise ValueError('A completed primary critic is required before revision or final review')
    if 'objections' in result:return _validate_objections(result,0 if result.get('_review_round',1)>1 else 2)
    report=result.get('report','')
    if looks_status_only(report):raise ValueError('Primary critic returned only workflow status; rerun the critic before revision')
    headings=list(re.finditer(r'(?m)^\s*#{1,6}\s+(\d+)[.)]\s+(.+)$',report))
    if not headings:headings=list(re.finditer(r'(?m)^\s*(\d+)[.)]\s+([^\n]+)$',report))
    refs=[];seen=set()
    for i,match in enumerate(headings):
        number=match.group(1)
        if number in seen:continue
        seen.add(number);body=report[match.end():headings[i+1].start() if i+1<len(headings) else len(report)]
        claim_match=re.search(r'(?im)^\s*(?:\*\*)?Claim(?:\*\*)?\s*:\s*(.+)$',body)
        severity_match=re.search(r'(?im)(?:\*\*)?Severity(?:\*\*)?\s*:\s*([A-Z -]+)',body)
        severity=severity_match.group(1).strip().lower() if severity_match else 'high'
        severity='critical' if 'critical' in severity else 'high' if 'high' in severity else 'medium' if 'medium' in severity else 'low' if 'low' in severity else 'high'
        refs.append({'id':'legacy-'+number,'claim':claim_match.group(1) if claim_match else match.group(2),'problem':body.strip() or match.group(2),'severity':severity,'legacy':True})
    if len(refs)<3:raise ValueError('Legacy review preserved, but needs explicit numbered objection references before a new revision can address every objection')
    return refs


def latest_primary_review(data,job):
    candidates=[j for j in data.get('jobs',[]) if j.get('stage')=='critic' and j.get('status')=='completed' and j.get('idea_id')==job.get('idea_id') and j.get('round',1)<=job.get('round',1) and isinstance(j.get('result'),dict)]
    if not candidates:return None
    return max(candidates,key=lambda j:j.get('round',1))['result']


def validate_responses(result,refs):
    expected={r['id'] for r in refs}
    responses=result.get('responses')
    if not isinstance(responses,list) or len(responses)!=len(expected):raise ValueError('Revision must respond to every primary-critic objection ID exactly once')
    identifiers=[r.get('objection_id') if isinstance(r,dict) else None for r in responses]
    if any(not isinstance(identifier,str) for identifier in identifiers) or len(set(identifiers))!=len(identifiers) or set(identifiers)!=expected:raise ValueError('Revision response IDs do not match every primary-critic objection')
    explanations=set()
    for response in responses:
        if response.get('status') not in ('resolved','unresolved'):raise ValueError('Each response must say resolved or unresolved')
        _substantive(response.get('explanation'),'Revision explanation')
        _substantive(response.get('change_or_remaining_risk'),'Revision change or remaining risk')
        signature=frozenset(_words(response['explanation']))
        if signature in explanations:raise ValueError('Revision repeats a generic response; address each objection specifically')
        explanations.add(signature)
    return

def validate_review(stage,result,primary_result=None,round_=1):
    if stage not in REVIEW_STAGES:return
    if not isinstance(result,dict):raise ValueError('Review result must be structured')
    if stage in ('critic','final'):
        _validate_objections(result,2 if round_==1 else 0)
        if round_>1 and not result['objections']:_substantive(result.get('resolution_summary'),'Explanation of earlier concerns checked and resolved',minimum=8)
    if stage=='critic':return
    refs=objection_references(primary_result);expected={r['id'] for r in refs}
    if stage=='revision':return validate_responses(result,refs)
    _substantive(result.get('decision_rationale'),'Final decision rationale',minimum=6)
    if result.get('decision') not in ('advance','revise','reject'):raise ValueError('Final critic must make an explicit decision')
    own=result['objections'];all_refs={r['id']:r for r in refs}
    for objection in own:
        if objection['id'] in all_refs and _words(objection['claim'])!=_words(all_refs[objection['id']]['claim']):raise ValueError('Final objection reused a primary ID for a different claim')
        previous=all_refs.get(objection['id'])
        if previous and ('low','medium','high','critical').index(previous['severity'])>('low','medium','high','critical').index(objection['severity']):
            objection=dict(objection,severity=previous['severity'])
        all_refs[objection['id']]=objection
    if 'primary_resolutions' in result:
        statuses=result['primary_resolutions']
        if not isinstance(statuses,dict) or set(statuses)!=expected:raise ValueError('Each primary objection needs exactly one resolution status')
        statuses=dict(statuses)
        for objection in own:
            if objection['id'] in expected:raise ValueError('Fresh final objections require new IDs')
            statuses[objection['id']]=objection.get('resolution')
        if any(status not in ('resolved','unresolved') for status in statuses.values()):raise ValueError('Every objection resolution must be resolved or unresolved')
        # Derive accounting from individual decisions; never infer that a risk is resolved.
        result['resolved_ids']=[identifier for identifier,status in statuses.items() if status=='resolved']
        result['unresolved_ids']=[identifier for identifier,status in statuses.items() if status=='unresolved']
    lists=[result.get('resolved_ids'),result.get('unresolved_ids')]
    if any(not isinstance(items,list) or any(not isinstance(x,str) for x in items) or len(set(items))!=len(items) for items in lists):raise ValueError('Final review needs unique resolved_ids and unresolved_ids lists')
    resolved,unresolved=map(set,lists)
    if resolved&unresolved or resolved|unresolved!=set(all_refs):raise ValueError('Final resolution lists must cover every primary and final objection exactly once')
    if result['decision']=='advance' and any(all_refs[i]['severity'] in ('high','critical') for i in unresolved):raise ValueError('Cannot advance with unresolved high or critical objections; revise or reject')


def audit_completed_reviews(data):
    """Read-only audit. Legacy prose is reported, never silently revoked or rewritten."""
    audit={'passed_ids':[],'failed_ids':[],'legacy_ids':[],'rerun_ids':[],'reviews':[]}
    for job in data.get('jobs',[]):
        stage=job.get('stage')
        if stage not in REVIEW_STAGES or job.get('status')!='completed':continue
        result=job.get('result',{})
        if not isinstance(result,dict):result={}
        required='responses' if stage=='revision' else 'objections'
        verdict='passed';reason='Structured contract passed; factual truth still requires independent review';rerun=False
        if required not in result:
            if looks_status_only(result.get('report','')):
                verdict='obvious_status_only';reason='Workflow status was returned instead of actual criticism or revision';rerun=True
            else:verdict='legacy_not_structured';reason='Preserved legacy prose lacks the new structured fields; no automatic invalidation'
        else:
            try:validate_review(stage,result,latest_primary_review(data,job),job.get('round',1))
            except (ValueError,TypeError,KeyError) as error:verdict='invalid_structured';reason=str(error);rerun=True
        identifier=job.get('id','unknown')
        audit['passed_ids' if verdict=='passed' else 'failed_ids'].append(identifier)
        if verdict=='legacy_not_structured':audit['legacy_ids'].append(identifier)
        if rerun:audit['rerun_ids'].append(identifier)
        audit['reviews'].append({'job_id':identifier,'stage':stage,'verdict':verdict,'reason':reason,'rerun_recommended':rerun})
    return audit


def final_allows_pitch(result):
    """An independent rejection can still be reviewed by the owner."""
    readiness = result.get('pitch_readiness_pct')
    if readiness is not None:
        return type(readiness) is int and 50 <= readiness <= 100
    return result.get('decision') == 'advance'


def review_dependencies_ready(data,job):
    """Only assign a review after its own idea/round prerequisites completed."""
    jobs=data.get('jobs',[])
    def completed(stage,round_):
        return next((item for item in jobs if item.get('stage')==stage and item.get('idea_id')==job.get('idea_id') and item.get('round',1)==round_ and item.get('status')=='completed' and isinstance(item.get('result'),dict)),None)
    def ready(stage,round_,seen):
        marker=(stage,round_)
        if marker in seen:return False
        seen=seen|{marker}
        if stage=='critic':
            if not completed('viability',1):return False
            if round_>1:
                previous=completed('final',round_-1)
                return bool(previous and previous['result'].get('decision')=='revise' and ready('final',round_-1,seen))
            return round_==1
        if stage=='revision':
            primary=completed('critic',round_)
            if not primary or not ready('critic',round_,seen):return False
            try:objection_references(primary['result'])
            except (ValueError,TypeError,KeyError):return False
            return True
        if stage=='final':
            revision=completed('revision',round_)
            if not revision or not ready('revision',round_,seen):return False
            if 'responses' in revision['result']:
                try:validate_review('revision',revision['result'],completed('critic',round_)['result'],round_)
                except (ValueError,TypeError,KeyError):return False
                return True
            return not looks_status_only(revision['result'].get('report',''))
        if stage=='pitch':
            final=completed('final',round_)
            if not final or not final_allows_pitch(final['result']) or not ready('final',round_,seen):return False
            if 'objections' in final['result']:
                try:validate_review('final',final['result'],completed('critic',round_)['result'],round_)
                except (ValueError,TypeError,KeyError):return False
                return True
            return not looks_status_only(final['result'].get('report',''))
        return True
    if data.get('mode')=='personal' and data.get('personal_request',{}).get('parallel'):
        from personal_parallel import ready
        return ready(data,job)
    if data.get('mode')=='personal':
        stage=job.get('stage');round_=job.get('round',1)
        if stage=='approach':return True
        approach=completed('approach',1)
        if not approach:return False
        def revision_ready(r):
            primary=completed('critic',r);revision=completed('revision',r)
            if not primary or not revision:return False
            try:validate_review('revision',revision['result'],primary['result'],r)
            except (ValueError,TypeError,KeyError):return False
            return True
        if stage=='critic':return all(revision_ready(r) for r in range(1,round_))
        if stage=='revision':return bool(completed('critic',round_)) and all(revision_ready(r) for r in range(1,round_))
        if stage=='pitch':return all(revision_ready(r) for r in range(1,4))
        return False
    return ready(job.get('stage'),job.get('round',1),set())


def review_markdown(stage,result):
    """Keep human-readable feedback complete without duplicating the model's JSON context."""
    parts=[result.get('report','')]
    if result.get('resolution_summary'):parts.append('## Earlier concerns reviewed\n'+result['resolution_summary'])
    for objection in result.get('objections',[]):
        parts.append('## '+objection['id']+' - '+objection['severity'].upper())
        for key,label in (('claim','Plan claim'),('problem','Why it may fail'),('evidence_or_uncertainty','Evidence or uncertainty'),('required_fix','Required correction')):
            parts.append('**'+label+':** '+objection[key])
    for response in result.get('responses',[]):
        parts.extend(['## '+response['objection_id']+' - '+response['status'],response['explanation'],'**Change or remaining risk:** '+response['change_or_remaining_risk']])
    if stage=='final':
        parts.extend(['## Final decision: '+result['decision'],result['decision_rationale'],'Resolved IDs: '+', '.join(result['resolved_ids']),'Unresolved IDs: '+(', '.join(result['unresolved_ids']) or 'None')])
    return '\n\n'.join(parts)+'\n'
