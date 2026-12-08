"""Compact field notes and local refuge decisions for a monochrome instrument."""
from collections import namedtuple
from datetime import datetime
from .disasters import in_region,MSK
from .habitats import distance

Point=namedtuple('Point','x y')


def validate_chronicle(value):
    if not isinstance(value,list) or len(value)>32:raise ValueError('invalid chronicle')
    result=[]
    for row in value:
        if (not isinstance(row,dict) or set(row)!={'tick','kind','text'} or
                type(row['tick']) is not int or row['tick']<0 or
                not isinstance(row['kind'],str) or not 1<=len(row['kind'])<=24 or
                not isinstance(row['text'],str) or not 1<=len(row['text'])<=78):
            raise ValueError('invalid chronicle entry')
        result.append(dict(row))
    return result


def refuge(world,agent):
    d=world.disaster
    if not d or d['phase']=='RECOVERY' or not in_region(world,agent.x,agent.y):
        return None,None
    sites=[s for s in world.shelters if s['strength']>=30 and
           not in_region(world,s['x'],s['y']) and distance(world,agent,s['x'],s['y'])<=18]
    if sites:
        s=min(sites,key=lambda item:distance(world,agent,item['x'],item['y']))
        return 'REFUGE',Point(s['x'],s['y'])
    return 'EVAC',Point(d['x'],d['y'])


def observe(world):
    if world.tick%900:return
    families=len({a.lineage for a in world.agents.values()})
    mutations=len({a.mutation for a in world.agents.values()})
    generation=max((a.generation for a in world.agents.values()),default=0)
    world.remember('ERA','{} LINES {} FORMS GEN {} HOMES {}'.format(
        families,mutations,generation,len(world.shelters)))


def weather_label(world):
    w=world.weather
    state={'LIVE':'LIVE','CACHE':'CACHE','OFFLINE':'OFF'}[w['status']]
    return 'MSK {:+.0f}C {}'.format(w['temperature'],state)


def world_label(world):
    if world.disaster:
        d=world.disaster
        return '{} {} / HOMES {}'.format(d['kind'],d['phase'],len(world.shelters))
    if world.chronicle and (world.tick//180)%2:
        c=world.chronicle[-1]
        return 'HISTORY T{} {}'.format(c['tick'],c['text'])[:94]
    due=world.calendar['next_at']
    next_text=datetime.fromtimestamp(due,MSK).strftime('%d.%m %H:%M') if due else '--'
    return 'NEXT DISASTER {} MSK / HOMES {}'.format(next_text,len(world.shelters))
