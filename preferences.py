"""Versioned, validated preferences with atomic replacement and safe fallback."""
from datetime import datetime
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import uuid

from chart_view import GPU_STYLES, normalize_color
from resource_preferences import validate_resources

HISTORY_NAMES={'30 seconds','1 minute','2 minutes','5 minutes','10 minutes','15 minutes','30 minutes','45 minutes','1 hour'}
METRIC_KEYS={'utilization','memory','temperature','power'}


def identity(value):
    return value if isinstance(value,str) and 0<len(value)<=160 else None


def view(value):
    if not isinstance(value,dict):
        return {}
    history=value.get('history')
    result={'gpu':identity(value.get('gpu')),'history':history if isinstance(history,str) and history in HISTORY_NAMES else '1 minute'}
    colors,styles={},{}
    raw=value.get('colors',{})
    if isinstance(raw,dict):
        for uid,color in list(raw.items())[:256]:
            if identity(uid) and isinstance(color,str) and len(color)<10:
                try:
                    colors[uid]=normalize_color(color)
                except ValueError:
                    pass
    raw=value.get('styles',{})
    if isinstance(raw,dict):
        styles={uid:style for uid,style in list(raw.items())[:256] if identity(uid) and isinstance(style,str) and style in GPU_STYLES}
    raw=value.get('opacity',{})
    opacity={uid:float(number) for uid,number in list(raw.items())[:256]
             if identity(uid) and type(number) in (int,float) and math.isfinite(number) and 0<=number<=1} if isinstance(raw,dict) else {}
    # Version 1 settings remain readable; a legacy single focus becomes one
    # highlighted GPU. Reject malformed entries and duplicate UUIDs.
    old_focus=identity(value.get('focus'))
    raw_focus=value.get('focus_uuids')
    focus_uuids=list(dict.fromkeys(uid for uid in raw_focus[:128] if identity(uid))) if isinstance(raw_focus,list) else (
        [old_focus] if old_focus else [])
    result.update(colors=colors,styles=styles,opacity=opacity,focus=old_focus,
                  focus_uuids=focus_uuids,
                  graph_mode='heatmap' if value.get('graph_mode')=='heatmap' else 'line',
                  time_mode='clock' if value.get('time_mode')=='clock' else 'relative')
    for key,maximum,default in (('zoom',1800,1),('lag',3600,0)):
        number=value.get(key,default)
        result[key]=float(number) if isinstance(number,(int,float)) and not isinstance(number,bool) and math.isfinite(number) and 0<=number<=maximum else default
    if result['zoom']<1:
        result['zoom']=1
    return result


def bounds(value):
    if not isinstance(value,(list,tuple)) or len(value)!=4 or any(type(n) is not int for n in value):
        return None
    x,y,width,height=value
    return [x,y,width,height] if -100000<=x<=100000 and -100000<=y<=100000 and 450<=width<=20000 and 300<=height<=20000 else None


def validate(value):
    if not isinstance(value,dict) or value.get('schema')!=1:
        raise ValueError('Unsupported preferences schema')
    raw=value.get('main',{})
    if not isinstance(raw,dict):
        raw={}
    main=view(raw)
    main.update(bounds=bounds(raw.get('bounds')),maximized=raw.get('maximized') is True,topmost=raw.get('topmost') is True)
    main['global_gpu_settings']=raw.get('global_gpu_settings') is not False
    main['screen_layout']='grid' if raw.get('screen_layout')=='grid' else 'vertical'
    charts=raw.get('charts',{})
    main['charts']={key:view(data) for key,data in charts.items() if key in METRIC_KEYS} if isinstance(charts,dict) else {}
    modes=raw.get('replay_modes',{})
    main['replay_modes']={key:'heatmap' for key,mode in modes.items() if key in METRIC_KEYS and mode=='heatmap'} if isinstance(modes,dict) else {}
    detached=[]
    raw=value.get('detached',[])
    if isinstance(raw,list):
        for data in raw[:12]:
            if not isinstance(data,dict) or not isinstance(data.get('metric'),str) or data.get('metric') not in METRIC_KEYS:
                continue
            item=view(data)
            item.update(metric=data['metric'],bounds=bounds(data.get('bounds')),maximized=data.get('maximized') is True)
            detached.append(item)
    return {'schema':1,'main':main,'detached':detached,'gpu_settings':view(value.get('gpu_settings',{})),
            'resources':validate_resources(value.get('resources'))}


class Preferences:
    def __init__(self,path):
        self.path=Path(path)
        self.error=None
        self.preserve_invalid=False
        self.read_only=False
        self.last_written=None

    def load(self):
        if not self.path.exists():
            return {}
        try:
            if self.path.stat().st_size>256000:
                raise ValueError('Preferences file is too large')
            raw=json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(raw,dict) and isinstance(raw.get('schema'),int) and raw['schema']>1:
                self.read_only=True
                raise ValueError('Preferences belong to a newer app; original file will be retained')
            result=validate(raw)
            self.last_written=json.dumps(result,sort_keys=True)
            return result
        except (OSError,ValueError,TypeError,RecursionError,OverflowError) as error:
            self.error=str(error)
            self.preserve_invalid=not self.read_only
            return {}

    def save(self,state):
        if self.read_only:
            return False
        state=validate(state)
        canonical=json.dumps(state,sort_keys=True)
        if canonical==self.last_written:
            return False
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=self.path.parent,prefix='preferences-',suffix='.tmp',delete=False) as output:
                temporary=Path(output.name)
                json.dump(state,output,indent=2,allow_nan=False)
                output.flush()
                os.fsync(output.fileno())
            if self.preserve_invalid and self.path.exists():
                backup=self.path.with_name('preferences-invalid-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
                shutil.copy2(self.path,backup)
            # os.replace is atomic for same-filesystem publication.
            # https://docs.python.org/3.11/library/os.html#os.replace
            temporary.replace(self.path)
            self.preserve_invalid=False
            self.last_written=canonical
            self.error=None
            return True
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
