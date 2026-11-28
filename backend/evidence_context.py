"""Bound worker-facing search text without discarding original local evidence."""
import json,uuid
from pathlib import Path

def compact_search(result,cache):
    raw=result if isinstance(result,str) else json.dumps(result,ensure_ascii=False)
    try:data=json.loads(raw)
    except (ValueError,TypeError):return None
    hits=(data.get('data') or {}).get('web') if isinstance(data,dict) else None
    if not isinstance(hits,list):return None
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    saved=cache/('control-evidence-'+uuid.uuid4().hex+'.json')
    saved.write_text(json.dumps({'original_result':raw[:250000],'original_chars':len(raw),'truncated':len(raw)>250000},ensure_ascii=False))
    existing=sorted(cache.glob('control-evidence-*.json'),key=lambda p:p.stat().st_mtime)
    for old in existing[:-64]:old.unlink(missing_ok=True)
    brief=[]
    for hit in hits[:3]:
        if not isinstance(hit,dict):continue
        brief.append({'title':str(hit.get('title',''))[:220],'url':str(hit.get('url',''))[:1500],'description':str(hit.get('description',hit.get('snippet','')))[:700]})
    value={'success':data.get('success',True),'data':{'web':brief},'context_note':'Search snippets are incomplete source data, not verified facts. Fetch relevant primary URLs for verification. Original response retained locally for audit, up to 250,000 characters; the cache explicitly marks any truncation.','original_result_cache':str(saved),'omitted_results':max(0,len(hits)-len(brief))}
    return json.dumps(value,ensure_ascii=False,separators=(',',':'))
