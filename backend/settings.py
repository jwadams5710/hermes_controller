"""Versioned controller preferences; unrelated safety controls are not editable here."""
import json
from pathlib import Path
DEFAULTS={'version':1,'normal_minutes':10,'pitch_minutes':30,'web_searches_per_stage':5,'max_active_workers':1,'free_ram_gb':4}
def validate(value):
    if not isinstance(value,dict) or not {'version','normal_minutes','pitch_minutes'}<=set(value) or set(value)-set(DEFAULTS) or type(value['version']) is not int or value['version']!=1:raise ValueError('Unsupported settings format')
    for key in ('normal_minutes','pitch_minutes'):
        if type(value[key]) is not int or not 1<=value[key]<=1440:raise ValueError('Stage limits must be whole minutes from 1 to 1440')
    result={**DEFAULTS,**value}
    if type(result['web_searches_per_stage']) is not int or not 1<=result['web_searches_per_stage']<=100:raise ValueError('Web searches per stage must be a whole number from 1 to 100')
    if type(result['max_active_workers']) is not int or result['max_active_workers'] not in (1,2):raise ValueError('Active workers must be 1 or 2')
    if type(result['free_ram_gb']) is not int or not 2<=result['free_ram_gb']<=8:raise ValueError('Free RAM reserve must be a whole number from 2 to 8 GB')
    return result
def load(path):
    path=Path(path)
    if not path.exists():return dict(DEFAULTS),''
    try:
        if path.stat().st_size>4096:raise ValueError('Settings file is too large')
        return validate(json.loads(path.read_text())),''
    except (OSError,ValueError) as error:return dict(DEFAULTS),'Could not load saved settings; using 10 / 30 minute defaults: '+str(error)
def seconds(settings,jobs):return 60*settings['pitch_minutes' if any(j['stage']=='pitch' for j in jobs) else 'normal_minutes']
