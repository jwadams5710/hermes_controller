"""In-process native worker policy: bounded research, no external action tools."""
from pathlib import Path
import threading
import json
from urllib.parse import urlsplit

MAX_SEARCHES=5
MAX_PAGES=4
MAX_CACHE_READS=3
MAX_CACHE_FILE_BYTES=512 * 1024
class ResearchPolicy:
    def __init__(self,hermes_home,allow_web,emit=lambda _:None,searches=MAX_SEARCHES,settings_file=None):
        if type(searches) is not int or not 1<=searches<=100:raise ValueError('Invalid search limit')
        self.searches=searches;self.settings_file=Path(settings_file) if settings_file else None
        self.allow_web=allow_web;self.emit=emit;self.lock=threading.Lock();self.workers={};self.audited=set()
        root=Path(hermes_home)/'cache';self.cache_roots=[(root/name).resolve() for name in ('web','spillover')]
    def search_limit(self):
        if self.settings_file is None or not self.settings_file.exists():return self.searches
        if self.settings_file.stat().st_size>4096:raise ValueError('Settings file too large')
        value=json.loads(self.settings_file.read_text()).get('web_searches_per_stage',self.searches)
        if type(value) is not int or not 1<=value<=100:raise ValueError('Invalid saved search limit')
        return value
    def block(self,message):
        try:self.emit({'type':'policy','blocked':True,'message':message})
        except Exception:pass
        return {'action':'block','message':message+' Return your verified findings now, with unknowns and any validation still needed. Do not invent evidence or repeat blocked calls.'}
    def before_tool(self,tool_name='',args=None,session_id='',task_id='',**_):
        try:
            key=session_id or task_id
            if not key:return self.block('Research policy cannot identify the native worker')
            if not self.allow_web:return self.block('This stage has no external tools; reason from the supplied context and return the report')
            if tool_name not in ('web_search','web_extract','read_file'):return self.block('This research run does not permit tool '+str(tool_name))
            if not isinstance(args,dict):return self.block('Malformed tool arguments')
            with self.lock:
                counts=self.workers.setdefault(key,{'searches':0,'pages':0,'reads':0,'queries':set(),'urls':set()})
                modified=dict(args)
                if tool_name=='web_search':
                    query=' '.join(str(args.get('query','')).lower().split())
                    if not query or query in counts['queries']:return self.block('Do not repeat the same research query')
                    limit=self.search_limit()
                    if counts['searches']>=limit:return self.block(f'Search budget exhausted ({limit} searches per worker stage). Adjust Web searches per stage in Settings if more research is needed')
                    counts['searches']+=1;counts['queries'].add(query);modified['limit']=min(3,max(1,int(args.get('limit',3))))
                elif tool_name=='web_extract':
                    urls=args.get('urls')
                    if not isinstance(urls,list) or not urls:return self.block('Page extraction needs a list of public HTTP(S) URLs')
                    if any(not isinstance(u,str) or urlsplit(u).scheme not in ('http','https') or not urlsplit(u).netloc or urlsplit(u).username is not None for u in urls):return self.block('Only HTTP(S) page extraction without embedded credentials is allowed')
                    if len(set(urls))!=len(urls) or any(u in counts['urls'] for u in urls):return self.block('Do not fetch the same source repeatedly; use the saved extract')
                    if counts['pages']+len(urls)>MAX_PAGES:return self.block('Page budget exhausted (4 source pages per worker stage); request only remaining pages or finish with uncertainties')
                    counts['pages']+=len(urls);counts['urls'].update(urls);modified['char_limit']=6000
                else:
                    value=args.get('path',args.get('file_path'))
                    if not isinstance(value,str):return self.block('Cache read path is missing')
                    target=Path(value).expanduser().resolve()
                    if not any(target.is_relative_to(root) for root in self.cache_roots):return self.block('File reads are limited to saved web/spillover cache content')
                    if target.stat().st_size>MAX_CACHE_FILE_BYTES:return self.block('Saved cache file exceeds the 512 KiB size limit; use the supplied page extract and mark unresolved details')
                    if counts['reads']>=MAX_CACHE_READS:return self.block('Cache read budget exhausted')
                    counts['reads']+=1;modified['limit']=min(120,max(1,int(args.get('limit',120))))
                    if 'offset' in args:modified['offset']=max(0,int(args['offset']))
                return {'action':'modify','args':modified}
        except Exception:return self.block('Research policy rejected invalid or unaccountable tool arguments')
    def transform_result(self,tool_name='',result=None,**_):
        if tool_name!='web_search':return None
        try:
            from evidence_context import compact_search
            compact=compact_search(result,self.cache_roots[1])
            if compact is not None:
                try:self.emit({'type':'policy_audit','event':'context_compacted','original_chars':len(result) if isinstance(result,str) else 0,'returned_chars':len(compact)})
                except Exception:pass
            return compact
        except Exception:
            # Never silently pass an unbounded search payload when compaction fails.
            return json.dumps({'success':False,'error':'Search evidence compaction failed; no findings verified. Try a narrower query or mark this fact unknown.'})
    def observe_request(self,session_id='',task_id='',request=None,**fields):
        try:
            key=session_id or task_id
            self.emit({'type':'native_event','event':'api_request','session_id':key,'api_calls':fields.get('api_call_count'),'request_chars':fields.get('request_char_count')})
            with self.lock:
                if key in self.audited:return
                self.audited.add(key)
            tools=[t.get('name') or (t.get('function') or {}).get('name') for t in (request or {}).get('tools',[])]
            self.emit({'type':'policy_audit','session_id':key,'tools':tools,'platform':fields.get('platform'),'api_calls':fields.get('api_call_count')})
        except Exception:pass
