"""Heritable insulation and energy-funded, slowly decaying communal shelters."""
import math
from .climate import cold_load


def thermal_cost(weather, thermal, cover=0.):
    # Insulation costs energy everywhere; hot weather makes its tradeoff stronger.
    heat=min(.02,max(0.,weather['temperature']-24)*.002)*thermal
    return .01*thermal+heat+cold_load(weather)*(1.-.8*thermal)*(1.-cover)


def validate_shelters(value, width, height):
    if not isinstance(value,list) or len(value)>12:raise ValueError('invalid shelters')
    result=[]
    for item in value:
        if not isinstance(item,dict) or set(item)!={'x','y','group','strength'}:
            raise ValueError('invalid shelter')
        if (any(type(item[k]) is not int for k in ('x','y','group')) or
                not 0<=item['x']<width or not 0<=item['y']<height or item['group']<1 or
                type(item['strength']) not in (float,int) or not math.isfinite(item['strength']) or
                not 0<item['strength']<=100):raise ValueError('invalid shelter bounds')
        result.append(dict(item))
    if len({(s['x'],s['y']) for s in result})!=len(result):raise ValueError('duplicate shelter')
    return result


def distance(world,a,x,y):
    dx,dy=abs(a.x-x),abs(a.y-y)
    return max(min(dx,world.width-dx),min(dy,world.height-dy))


def protection(world,agent):
    return max((.65*s['strength']/100 for s in world.shelters
                if distance(world,agent,s['x'],s['y'])<=2),default=0.)


def upkeep(world):
    for s in world.shelters:s['strength']-=.01
    world.shelters=[s for s in world.shelters if s['strength']>0]
    if world.tick%120:return
    for gid,members in sorted(world.groups().items()):
        eligible=[a for a in members if a.age>=80 and a.health>55 and a.energy>=55
                  and a.strategy!='DEFECT']
        if len(eligible)<2:continue
        anchor=min(eligible,key=lambda a:a.id)
        site=next((s for s in world.shelters if s['group']==gid
                   and distance(world,anchor,s['x'],s['y'])<=2),None)
        x,y=(site['x'],site['y']) if site else (anchor.x,anchor.y)
        builders=[a for a in eligible if distance(world,a,x,y)<=2]
        if len(builders)<2:continue
        if site is None:
            if len(world.shelters)>=12 or any(distance(world,anchor,s['x'],s['y'])<=4 for s in world.shelters):
                continue
            site=dict(x=x,y=y,group=gid,strength=0.)
            world.shelters.append(site)
            world.record('shelter',anchor)
            world.log('PACK {} BUILDS HOME {},{}'.format(gid,x,y))
            if hasattr(world,'remember'):world.remember('HOME','PACK {} HOME {},{}'.format(gid,x,y))
        # Buy only required maintenance; never charge for discarded excess work.
        remaining=100.-site['strength']
        for a in builders:
            contribution=min(2.,remaining/6.)
            if contribution<=0:break
            a.energy-=contribution
            site['strength']+=contribution*6.
            remaining-=contribution*6.
            world.set_state(a,'BUILD',30)
