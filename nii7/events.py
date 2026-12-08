"""Bounded environmental events; external suggestions are data, never code."""
import math
import numpy as np

EVENT_KINDS = ('RAIN', 'DROUGHT', 'COLD', 'PLAGUE')


def start_event(world, kind, source='LOCAL', x=None, y=None, radius=12, duration=360, intensity=.7):
    if kind == 'NONE':
        return False
    if kind not in EVENT_KINDS or source not in ('LOCAL','JEV'):
        raise ValueError('invalid event kind/source')
    if world.active_event is not None:
        return False
    if not isinstance(duration,int) or not 120<=duration<=600:
        raise ValueError('invalid event duration')
    if not isinstance(radius,int) or not 3<=radius<=14:
        raise ValueError('invalid event radius')
    if not isinstance(intensity,(int,float)) or not math.isfinite(intensity) or not .2<=intensity<=1:
        raise ValueError('invalid event intensity')
    if x is not None and (not isinstance(x,int) or not 0<=x<world.width):
        raise ValueError('invalid event x')
    if y is not None and (not isinstance(y,int) or not 0<=y<world.height):
        raise ValueError('invalid event y')
    event=dict(kind=kind,source=source,x=world.random.randrange(world.width) if x is None else x,
               y=world.random.randrange(world.height) if y is None else y,radius=radius,
               intensity=float(intensity),start=world.tick,end=world.tick+duration)
    world.active_event=event
    world.event_history=(world.event_history+[dict(event)])[-16:]
    world.log('{} {} REGION {},{}'.format(source,kind,event['x'],event['y']))
    world.metrics['event']=world.metrics.get('event',0)+1
    return True


def update_environment(world):
    if world.active_event and world.tick>=world.active_event['end']:
        world.log(world.active_event['kind']+' ENDS')
        world.active_event=None
    if world.active_event is None and world.disaster is None and world.tick%1200==0:
        start_event(world,world.random.choice(EVENT_KINDS))
    e=world.active_event
    if e is None:
        return
    yy,xx=np.ogrid[:world.height,:world.width]
    dx=np.minimum(abs(xx-e['x']),world.width-abs(xx-e['x']))
    dy=np.minimum(abs(yy-e['y']),world.height-abs(yy-e['y']))
    mask=dx*dx+dy*dy<=e['radius']**2
    amount=e['intensity']
    if e['kind']=='RAIN':
        world.resources[mask]=np.minimum(1.,world.resources[mask]+.004*amount)
    elif e['kind']=='DROUGHT':
        world.resources[mask]=np.maximum(0.,world.resources[mask]-.003*amount)
    else:
        for a in world.agents.values():
            if mask[a.y,a.x]:
                if e['kind']=='COLD':a.energy=max(0.,a.energy-.035*amount)
                else:a.health=max(0.,a.health-.18*amount)
