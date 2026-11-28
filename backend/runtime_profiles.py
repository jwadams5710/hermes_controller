"""Measured-headroom presets; preserve context/model and all safety thresholds."""
import json,os,re,urllib.request
from pathlib import Path

def available_bytes(vm):
    page=int(re.search(r'page size of (\d+)',vm).group(1))
    counts={k:int(v) for k,v in re.findall(r'^([^:\n]+):\s+(\d+)',vm,re.M)}
    return page*sum(counts.get(k,0) for k in ('Pages free','Pages inactive','Pages speculative'))

def select_profile(workers,available,cpu_count=None,minimum_headroom=4_000_000_000):
    if workers not in (1,2):raise ValueError('Only one or two active workers supported')
    if minimum_headroom<2_000_000_000 or available<minimum_headroom:raise ValueError('Insufficient starting headroom for the selected free RAM reserve')
    capacity=available-minimum_headroom+4_000_000_000
    threads=max(1,min(6 if workers==2 else 8,max(1,(cpu_count or os.cpu_count() or 4)-2)))
    if workers==2:cache,batch,label=256,128,'two-agent-conservative'
    elif capacity>=18_000_000_000:cache,batch,label=2048,512,'single-agent-roomy'
    elif capacity>=15_000_000_000:cache,batch,label=1024,256,'single-agent-balanced'
    elif capacity>=13_500_000_000:cache,batch,label=512,256,'single-agent-conservative'
    elif capacity>=10_000_000_000:cache,batch,label=256,128,'single-agent-tight'
    else:cache,batch,label=128,64,'single-agent-minimal'
    return {'name':label,'workers':workers,'cpu_nice':5 if workers==2 else 0,'starting_available_bytes':available,'prompt_cache_mb':cache,'parameters':{'num_ctx':65536,'num_batch':batch,'num_thread':threads},'context_length':65536,'inference_streams':1}

def apply_model_parameters(profile,backup,host='http://127.0.0.1:11434'):
    def post(route,payload):
        request=urllib.request.Request(host+route,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=15) as response:return json.load(response)
    old=post('/api/show',{'model':'incubator-qwen9b'})
    backup=Path(backup)
    if not backup.exists():backup.write_text(json.dumps(old,indent=2))
    current=old.get('parameters','')
    if all(re.search(r'^'+key+r'\s+'+str(value)+r'\s*$',current,re.M) for key,value in profile['parameters'].items()):return
    result=post('/api/create',{'model':'incubator-qwen9b','from':'incubator-qwen9b','parameters':profile['parameters'],'stream':False})
    if result.get('status')!='success':raise RuntimeError('Model throttling parameters were not applied')
    new=post('/api/show',{'model':'incubator-qwen9b'})
    if not all(re.search(r'^'+key+r'\s+'+str(value)+r'\s*$',new.get('parameters',''),re.M) for key,value in profile['parameters'].items()):raise RuntimeError('Model throttling parameters were not verified')
