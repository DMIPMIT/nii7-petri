"""Round lifecycle and two independent witness lists for the colony edition."""

EVENT_KINDS = ('birth', 'kill')
PER_KIND = 8


def reset_observations(world):
    world.colony_events = []
    world.colony_baseline = {kind: world.metrics.get(kind, 0) for kind in EVENT_KINDS}


def advance_round(world, now):
    from .colonies import ColonyMap
    if world.colonies is None:
        reset_observations(world)
        world.colonies = ColonyMap.create(world, now)
        return True
    if world.colonies.advance(world, now):
        reset_observations(world)
        return True
    return False


def witness(world, kind, actor, subject):
    if kind not in EVENT_KINDS or actor is None or subject is None:
        return
    events = world.colony_events
    same = [i for i, event in enumerate(events) if event['kind'] == kind]
    if len(same) >= PER_KIND:
        del events[same[0]]
    events.append(dict(tick=world.tick, kind=kind, x=subject.x, y=subject.y,
                       id=actor.id, other=subject.id))


def restore(world, data):
    from .colonies import ColonyMap
    world.colonies = ColonyMap.restore(world, data['colonies'])
    base = data['colony_baseline']
    if not isinstance(base, dict) or set(base) != set(EVENT_KINDS):
        raise ValueError('invalid round counters')
    for k in EVENT_KINDS:
        if type(base[k]) is not int or not 0 <= base[k] <= world.metrics.get(k, 0):
            raise ValueError('round counter outside bounds')
    events = data['colony_events']
    if not isinstance(events, list) or len(events) > PER_KIND * len(EVENT_KINDS):
        raise ValueError('invalid witness list')
    last = -1
    seen = {}
    for event in events:
        if (not isinstance(event, dict) or set(event) != {'kind','x','y','tick','id','other'}
                or event['kind'] not in EVENT_KINDS
                or any(type(event[k]) is not int for k in ('x','y','tick','id','other'))
                or not last <= event['tick'] <= world.tick or event['tick'] < 0
                or not 0 <= event['x'] < world.width or not 0 <= event['y'] < world.height
                or not 0 < event['id'] < world.next_agent_id
                or not 0 < event['other'] < world.next_agent_id):
            raise ValueError('invalid witness')
        last = event['tick']
        seen[event['kind']] = seen.get(event['kind'], 0) + 1
    if max(seen.values(), default=0) > PER_KIND:
        raise ValueError('too many witnesses')
    world.colony_baseline = dict(base)
    world.colony_events = [dict(event) for event in events]
