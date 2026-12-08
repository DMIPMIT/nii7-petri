"""NII-7 mutation phenotypes: effect table, birth inheritance, somatic stress.

Isolated, deterministic module. All randomness comes from caller-supplied
rng objects (``random.Random``-compatible: ``random()`` and ``choice()``).
Only MUTATIONS (an immutable tuple) and the three functions are exported;
the effect table is module-private so callers cannot mutate it.
"""

import math

__all__ = ['MUTATIONS', 'effect', 'birth_mutation', 'stress_tick']

MUTATIONS = ('NONE', 'SHELL', 'FANGS', 'CHLORO', 'REGEN')

# Baselines returned by effect() when a phenotype has no override for a key.
_BASELINES = {
    'damage_in': 1.0,
    'damage_out': 1.0,
    'movement': 1.0,
    'metabolism': 1.0,
    'forage': 1.0,
    'heal': 0.10,
    'heal_cost': 0.035,
}

# Per-phenotype overrides (see design.txt: benefit paired with a cost).
_OVERRIDES = {
    'NONE': {},
    'SHELL': {'damage_in': 0.65, 'movement': 0.65},
    'FANGS': {'damage_out': 1.30, 'metabolism': 1.45},
    'CHLORO': {'forage': 1.25, 'damage_out': 0.70, 'movement': 0.80},
    'REGEN': {'heal': 0.35, 'heal_cost': 0.14, 'damage_in': 1.15},
}

_STRESS_MAX = 240
_HARMFUL_EVENTS = ('COLD', 'DROUGHT', 'PLAGUE')  # RAIN is not stressful


def effect(tag, key):
    """Numeric effect value for a phenotype/key pair.

    Returns the override when the phenotype defines one, otherwise the
    documented baseline. Raises ValueError for unknown tags or keys.
    """
    if tag not in _OVERRIDES:
        raise ValueError('unknown mutation tag: {!r}'.format(tag))
    if key not in _BASELINES:
        raise ValueError('unknown effect key: {!r}'.format(key))
    return _OVERRIDES[tag].get(key, _BASELINES[key])


def birth_mutation(rng, parent_tag, mate_tag=None, unstable=False):
    """Inherited phenotype for a newborn, using only the supplied rng.

    Donor is the parent, or a uniform pick between parent and mate when a
    mate is given. With probability .06 (.18 when unstable) the inherited
    tag is replaced by a uniform pick among all other tags, including NONE.
    """
    if parent_tag not in MUTATIONS:
        raise ValueError('unknown mutation tag: {!r}'.format(parent_tag))
    if mate_tag is not None and mate_tag not in MUTATIONS:
        raise ValueError('unknown mutation tag: {!r}'.format(mate_tag))
    if mate_tag is None:
        donor = parent_tag
    else:
        donor = rng.choice((parent_tag, mate_tag))
    chance = 0.18 if unstable else 0.06
    if rng.random() < chance:
        donor = rng.choice([t for t in MUTATIONS if t != donor])
    return donor


def _toroidal_distance(ax, ay, bx, by, width, height):
    dx = abs(ax - bx) % width
    dx = min(dx, width - dx)
    dy = abs(ay - by) % height
    dy = min(dy, height - dy)
    return math.sqrt(dx * dx + dy * dy)


def _event_field(event, name, default=None):
    if isinstance(event, dict):
        return event.get(name, default)
    return getattr(event, name, default)


def _harmful_exposure(world, agent):
    event = getattr(world, 'active_event', None)
    if not event:
        return False
    if _event_field(event, 'kind') not in _HARMFUL_EVENTS:
        return False
    radius = _event_field(event, 'radius', 0)
    dist = _toroidal_distance(agent.x, agent.y,
                              _event_field(event, 'x'), _event_field(event, 'y'),
                              world.width, world.height)
    return dist <= radius


def stress_tick(world, agent):
    """Advance bounded stress for one agent and maybe trigger a somatic mutation.

    Returns True only when a mutation actually happens. Dead agents
    (health <= 0) never recover stress, mutate, or spend energy. Only
    agent.stress is touched on non-mutating ticks; a successful mutation
    additionally changes mutation/energy/health/last_mutation and the
    world focus fields. The 4/4 energy/health cost is gated by >= 12
    minimums, so it can never kill.
    """
    if agent.health <= 0:
        return False

    pressured = (agent.energy < 25
                 or agent.health < 45
                 or getattr(world, 'epoch_name', None) == 'MUTATION'
                 or _harmful_exposure(world, agent))
    stress = agent.stress + 1 if pressured else agent.stress - 1
    agent.stress = min(_STRESS_MAX, max(0, stress))

    tick = world.tick
    if (tick % 180 != 0
            or agent.stress < 120
            or agent.age < 80
            or tick - agent.last_mutation < 1200
            or agent.energy < 12
            or agent.health < 12):
        return False

    chance = 0.08 if getattr(world, 'epoch_name', None) == 'MUTATION' else 0.04
    rng = world.random
    if rng.random() >= chance:
        return False

    old = agent.mutation
    new = rng.choice([t for t in MUTATIONS if t != 'NONE' and t != old])
    agent.mutation = new
    agent.energy -= 4
    agent.health -= 4
    agent.stress = 0
    agent.last_mutation = tick
    world.record('mutation', agent)
    world.log('MUTATION {} {}>{}'.format(agent.id, old, new))
    world.set_state(agent, 'MUTATE')
    world.focus_id = agent.id
    world.focus_until = tick + 180
    return True
