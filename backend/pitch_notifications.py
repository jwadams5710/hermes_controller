"""Durable, deduplicated notification events; exporting a pitch is the readiness gate."""
import datetime as dt
import json
from pathlib import Path


def publish(home, flow, job, phase):
    if phase not in ('started','ready') or job.get('stage')!='pitch':return False
    data=getattr(flow,'data',flow)
    identifier=':'.join((data['cycle'],job['id'],phase))
    home=Path(home);path=home/'pitch-notifications.json'
    records=json.loads(path.read_text()) if path.exists() else []
    if any(item.get('id')==identifier for item in records):return False
    title=next((idea.get('name') for idea in data.get('ideas',[]) if idea.get('id')==job.get('idea_id')),data.get('personal_request',{}).get('title','Idea'))
    event={'id':identifier,'phase':phase,'idea_title':str(title)[:160], 'time':dt.datetime.now().astimezone().isoformat(timespec='seconds')}
    if phase=='ready':
        if job.get('status')!='completed':return False
        pdf=Path(job.get('pdf_path',''));markdown=Path(job.get('pitch_path',''))
        expected=Path(getattr(flow,'workspace',pdf.parent.parent)).resolve()/'Business Pitches'
        if not all(p.is_file() and p.resolve().parent==expected for p in (pdf,markdown)):return False
        event['path']=str(pdf.resolve())
    records.append(event);home.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(records[-1000:],ensure_ascii=False,indent=2)+'\n');temporary.replace(path)
    return True
