"""Real-week scheduling, tick-based regional hazards and ecological succession."""
import math
from datetime import datetime, timedelta, timezone
import numpy as np

MSK = timezone(timedelta(hours=3))
KINDS = ('FROST', 'FLOOD', 'FIRE', 'IMPACT')


def default_calendar():
    return {'next_at': 0., 'last_at': 0., 'count': 0}


def validate_calendar(value):
    if not isinstance(value, dict) or set(value) != {'next_at', 'last_at', 'count'}:
        raise ValueError('invalid catastrophe calendar')
    for k in ('next_at', 'last_at'):
        if type(value[k]) not in (float, int) or not math.isfinite(value[k]) or not 0 <= value[k] <= 4102444800:
            raise ValueError('invalid calendar time')
    if type(value['count']) is not int or not 0 <= value['count'] <= 1000000:
        raise ValueError('invalid catastrophe count')
    if value['next_at'] and value['next_at'] <= value['last_at']:
        raise ValueError('invalid calendar ordering')
    return dict(value)


def validate_disaster(value, width, height):
    if value is None:
        return None
    fields = {'kind', 'x', 'y', 'radius', 'start', 'end', 'recovery_end', 'phase'}
    if not isinstance(value, dict) or set(value) != fields or value['kind'] not in KINDS:
        raise ValueError('invalid disaster')
    if value['phase'] not in ('WARNING', 'ACTIVE', 'RECOVERY'):
        raise ValueError('invalid disaster phase')
    if any(type(value[k]) is not int for k in ('x', 'y', 'radius', 'start', 'end', 'recovery_end')):
        raise ValueError('invalid disaster integer')
    if not (0 <= value['x'] < width and 0 <= value['y'] < height and 3 <= value['radius'] <= 12
            and value['start'] >= 0 and value['end']-value['start'] == 900
            and value['recovery_end']-value['end'] == 1800):
        raise ValueError('invalid disaster bounds')
    return dict(value)


def _next_monday(now):
    day = datetime.fromtimestamp(now, MSK)
    target = day.replace(hour=18, minute=0, second=0, microsecond=0)
    target += timedelta(days=(0-day.weekday()) % 7)
    if target.timestamp() <= now:
        target += timedelta(days=7)
    return target.timestamp()


def advance_calendar(world, now):
    """Return True if changed; caller durably saves BEFORE simulation advances."""
    if type(now) not in (float, int) or not math.isfinite(now) or not 1577836800 <= now <= 4101840000:
        return False  # Pi clock has not synchronized yet.
    cal = world.calendar
    if not cal['next_at']:
        cal['next_at'] = _next_monday(now)
        return True
    if now < cal['next_at']:
        return False
    due = cal['next_at']
    cal['next_at'] = _next_monday(now)
    cal['last_at'] = due
    if world.disaster is None:
        weather = world.weather
        favored = ('FROST' if weather['temperature'] < 1 else
                   'FLOOD' if weather['rain'] >= .5 else
                   'FIRE' if weather['temperature'] >= 25 else 'IMPACT')
        kind = world.random.choice((favored, favored, favored) + KINDS)
        start_disaster(world, kind)
        cal['count'] += 1
    return True


def start_disaster(world, kind, x=None, y=None):
    if kind not in KINDS:
        raise ValueError('invalid disaster kind')
    if world.disaster is not None:
        return False
    x = world.random.randrange(world.width) if x is None else x
    y = world.random.randrange(world.height) if y is None else y
    value = dict(kind=kind, x=x, y=y, radius=min(12,max(3,min(world.width,world.height)//4)),
                 start=world.tick+180, end=world.tick+1080,
                 recovery_end=world.tick+2880, phase='WARNING')
    world.disaster = validate_disaster(value,world.width,world.height)
    world.active_event = None
    world.record('catastrophe')
    world.log('WARNING {} AT {},{}'.format(kind,x,y))
    if hasattr(world,'remember'):
        world.remember('DISASTER', '{} WARNING {},{}'.format(kind,x,y))
    return True


def in_region(world, x, y):
    d=world.disaster
    if not d:return False
    dx,dy=abs(x-d['x']),abs(y-d['y'])
    dx,dy=min(dx,world.width-dx),min(dy,world.height-dy)
    return dx*dx+dy*dy <= d['radius']**2


def update_disaster(world):
    d=world.disaster
    if d is None:return
    if world.tick >= d['recovery_end']:
        world.log(d['kind']+' RECOVERY COMPLETE')
        if hasattr(world,'remember'):world.remember('RECOVERY',d['kind']+' RECOVERY COMPLETE')
        world.disaster=None
        return
    phase='RECOVERY' if world.tick>=d['end'] else 'ACTIVE' if world.tick>=d['start'] else 'WARNING'
    if phase!=d['phase']:
        world.log(d['kind']+' '+phase)
        if hasattr(world,'remember'):world.remember('DISASTER',d['kind']+' '+phase)
    d['phase']=phase
    if phase=='WARNING':return
    yy,xx=np.ogrid[:world.height,:world.width]
    dx=np.minimum(abs(xx-d['x']),world.width-abs(xx-d['x']))
    dy=np.minimum(abs(yy-d['y']),world.height-abs(yy-d['y']))
    mask=dx*dx+dy*dy<=d['radius']**2
    if phase=='RECOVERY':
        world.resources[mask]=np.minimum(1.,world.resources[mask]+.0008)
        return
    loss={'FROST':.0008,'FLOOD':.0015,'FIRE':.002,'IMPACT':.001}[d['kind']]
    world.resources[mask]=np.maximum(0.,world.resources[mask]-loss)
    from .habitats import protection
    for a in world.agents.values():
        if not mask[a.y,a.x]:continue
        exposure=1.-protection(world,a)
        energy,health={'FROST':(.07,0.),'FLOOD':(.04,.035),
                       'FIRE':(.025,.12),'IMPACT':(.02,.08)}[d['kind']]
        if d['kind']=='FROST':exposure*=1.-.65*a.thermal
        a.energy=max(0.,a.energy-energy*exposure)
        a.health=max(0.,a.health-health*exposure)
