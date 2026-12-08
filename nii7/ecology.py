"""Spatial ecology for NII-7: encounters, conflict, and group upkeep.

All randomness flows through ``world.random`` so behaviour stays
deterministic for a given world seed.  Energy is never created: game
payoffs are funded only by the plant resource stored in the two cells the
participants stand on, kills only redistribute existing energy into
carrion (and then into the feeder), and sharing moves existing energy
between allies.
"""

from nii7 import predation
from nii7.strategies import PAYOFFS, choose_action, escalates

__all__ = ['encounter', 'attack', 'maintain_groups', 'social_phase', 'GROUP_LIMIT']

GROUP_LIMIT = 8

MEMORY_LIMIT = 8
MEMORY_TTL = 1800
ENCOUNTER_RANGE = 2
ALLY_RADIUS = 6
SEPARATION_TICKS = 180

RESOURCE_PER_ENERGY = 0.012  # common conversion, same as forage
COOP_EFFORT = 0.2
SHARE_DONOR_MIN = 55.0
SHARE_RECIPIENT_MAX = 30.0
SHARE_AMOUNT = 2.0

ATTACK_RANGE = 1
ATTACK_COST = 2.0
ATTACK_MIN_ENERGY = 10.0
ATTACK_COOLDOWN = 20
HELPER_COST = 1.0
HELPER_RANGE = 2
MAX_HELPERS = 3
MAX_DEFENDERS = 2
FEAR_TICKS = 60
RETALIATION_COST = 1.0
CARRION_FEED = 22.0
COLONY_PORTIONS = {'GRAZER': CARRION_FEED, 'OMNI': 36.0, 'HUNTER': 70.0}
HUNTER_COOLDOWN = 12
HUNTER_DAMAGE = 1.30

HUNTER_HUNGER = 92.0
OMNI_HUNGER = 38.0
CONTEST_ENERGY = 30.0
CONTEST_RESOURCE = 0.3
CONTEST_CHANCE = 0.12


# ---------------------------------------------------------------------------
# small helpers

def _live(world, agent):
    """True when ``agent`` is still the object registered under its id."""
    return agent is not None and world.agents.get(agent.id) is agent


def _entry_tick(entry):
    try:
        return entry[2]
    except (IndexError, TypeError):
        return 0


def _prune_memory(world, agent):
    """Drop memories of dead or expired contacts (dict copied before edit)."""
    memory = agent.memory
    for key in list(memory.keys()):
        entry = memory[key]
        try:
            contact = int(key)
        except (TypeError, ValueError):
            del memory[key]
            continue
        if world.tick - _entry_tick(entry) > MEMORY_TTL or contact not in world.agents:
            del memory[key]


def _trim_memory(agent):
    """Deterministically evict oldest memories (by tick, then key) past the cap."""
    memory = agent.memory
    while len(memory) > MEMORY_LIMIT:
        oldest = min(memory, key=lambda key: (_entry_tick(memory[key]), str(key)))
        del memory[oldest]


def _fresh_memory(world, agent, other_id):
    """Return the remembered history for ``other_id`` only if unexpired."""
    entry = agent.memory.get(str(other_id))
    if entry is None or len(entry) < 2:
        return None
    if world.tick - _entry_tick(entry) > MEMORY_TTL:
        return None
    return entry


def _transfer(donor, recipient):
    """Move at most SHARE_AMOUNT energy; strictly conservative."""
    amount = min(SHARE_AMOUNT, donor.energy, recipient.max_energy - recipient.energy)
    if amount > 0:
        donor.energy -= amount
        recipient.energy += amount


def _cell(world, array, x, y):
    return array[y, x]


def _set_cell(world, array, x, y, value):
    array[y, x] = value


# ---------------------------------------------------------------------------
# encounters

def encounter(world, a, b):
    """Play one simultaneous two-player game between nearby live agents.

    Returns the ``(action_a, action_b)`` pair, or ``None`` when the
    encounter is not allowed (same agent, dead/stale agent, too far apart).
    """
    if a is None or b is None or a.id == b.id:
        return None
    if not _live(world, a) or not _live(world, b):
        return None
    if world.distance(a, b) > ENCOUNTER_RANGE:
        return None

    tick = world.tick
    _prune_memory(world, a)
    _prune_memory(world, b)
    prev_a = _fresh_memory(world, a, b.id)
    prev_b = _fresh_memory(world, b, a.id)
    act_a = choose_action(a.strategy, prev_a)
    act_b = choose_action(b.strategy, prev_b)

    # Cooperating costs effort, capped by the energy actually available.
    if act_a == 'C':
        a.energy = max(0.0, a.energy - COOP_EFFORT)
    if act_b == 'C':
        b.energy = max(0.0, b.energy - COOP_EFFORT)

    # Payoffs are funded only by the plant energy on the two cells used.
    pay_a, pay_b = PAYOFFS[(act_a, act_b)]
    same_cell = a.x == b.x and a.y == b.y
    res_a = max(0.0, float(_cell(world, world.resources, a.x, a.y)))
    res_b = res_a if same_cell else max(
        0.0, float(_cell(world, world.resources, b.x, b.y)))
    pool = res_a if same_cell else res_a + res_b
    needed = (pay_a + pay_b) * RESOURCE_PER_ENERGY
    scale = 1.0 if needed <= 0.0 else min(1.0, pool / needed)
    funded = min(pool, needed)
    if same_cell:
        _set_cell(world, world.resources, a.x, a.y, res_a - funded)
    else:
        take_a = min(res_a, funded)
        _set_cell(world, world.resources, a.x, a.y, res_a - take_a)
        _set_cell(world, world.resources, b.x, b.y, res_b - (funded - take_a))
    digestion = {'GRAZER': 1., 'OMNI': .7, 'HUNTER': .2}
    a.energy = min(a.max_energy, a.energy + pay_a * scale * digestion[a.diet])
    b.energy = min(b.max_energy, b.energy + pay_b * scale * digestion[b.diet])

    if act_a == 'C' and act_b == 'C':
        world.record('cooperate', a, b)
    else:
        world.record('defect', a, b)

    # Symmetric memory with the running mutual-cooperation streak.
    streak = 0
    if act_a == 'C' and act_b == 'C':
        old = 0
        if prev_a is not None and len(prev_a) > 3:
            try:
                old = int(prev_a[3])
            except (TypeError, ValueError):
                old = 0
        streak = old + 1
    a.memory[str(b.id)] = [act_a, act_b, tick, streak]
    b.memory[str(a.id)] = [act_b, act_a, tick, streak]
    _trim_memory(a)
    _trim_memory(b)

    same_group = a.group_id > 0 and a.group_id == b.group_id

    # A defector exploiting a cooperator inside its own group is expelled;
    # mutual defection expels nobody.
    if same_group and act_a != act_b:
        if act_a == 'D':
            a.group_id = 0
            world.record('betray', a, b)
        else:
            b.group_id = 0
            world.record('betray', b, a)
        same_group = False

    # Sustained mutual cooperation may create or extend a group; two
    # existing groups are never merged.
    if act_a == 'C' and act_b == 'C' and streak >= 2:
        _maybe_group(world, a, b)
        same_group = a.group_id > 0 and a.group_id == b.group_id

    _refresh_contacts(world, a, b)

    # Food sharing is performed once by maintain_groups, not again here.
    return act_a, act_b


def _maybe_group(world, a, b):
    ga, gb = a.group_id, b.group_id
    if ga > 0 and gb > 0:
        return  # never merge two existing groups
    threshold = (a.sociability + b.sociability) * 0.5 * 0.5
    if ga == 0 and gb == 0:
        if world.random.random() < threshold:
            gid = world.next_group_id
            world.next_group_id = gid + 1
            a.group_id = gid
            b.group_id = gid
            world.record('group', a, b)
    elif ga > 0:
        if len(world.groups().get(ga, [])) < GROUP_LIMIT \
                and world.random.random() < threshold:
            b.group_id = ga
    else:
        if len(world.groups().get(gb, [])) < GROUP_LIMIT \
                and world.random.random() < threshold:
            a.group_id = gb


def _refresh_contacts(world, a, b):
    """Refresh last_contact for the participants and their nearby allies."""
    tick = world.tick
    for agent in (a, b):
        if agent.group_id <= 0:
            continue
        for other in world.nearby(agent, ALLY_RADIUS):
            if other.group_id == agent.group_id:
                agent.last_contact = tick
                other.last_contact = tick


# ---------------------------------------------------------------------------
# conflict

def attack(world, a, b):
    """Attempt an attack of ``a`` on ``b``; return True only if executed."""
    if a is None or b is None or a.id == b.id:
        return False
    if not _live(world, a) or not _live(world, b):
        return False
    if a.group_id > 0 and a.group_id == b.group_id:
        return False
    if world.distance(a, b) > ATTACK_RANGE:
        return False
    if a.energy < ATTACK_MIN_ENERGY or a.health <= 0:
        return False
    tick = world.tick
    colony_rules = getattr(world, 'colonies', None) is not None
    specialist = colony_rules and a.diet == 'HUNTER'
    cooldown = HUNTER_COOLDOWN if specialist else ATTACK_COOLDOWN
    if tick - a.last_attack < cooldown:
        return False

    # Up to MAX_HELPERS local group allies may join; the victim can never
    # qualify because same-group attacks were rejected above.
    helpers = []
    if a.group_id > 0:
        for cand in world.nearby(a, HELPER_RANGE):
            if len(helpers) >= MAX_HELPERS:
                break
            if (cand.group_id == a.group_id and cand.energy >= HELPER_COST
                    and cand.health > 0
                    and tick - cand.last_attack >= ATTACK_COOLDOWN):
                helpers.append(cand)

    # Costs and cooldowns: supporters cannot attack again this phase.
    a.energy = max(0.0, a.energy - ATTACK_COST)
    a.last_attack = tick
    for helper in helpers:
        helper.energy = max(0.0, helper.energy - HELPER_COST)
        helper.last_attack = tick
    world.record('attack', a, b)
    world.set_state(a, 'HUNT')
    for helper in helpers:
        world.set_state(helper, 'ASSIST')

    defenders = 0
    if b.group_id > 0:
        for cand in world.nearby(b, HELPER_RANGE):
            if cand.group_id == b.group_id:
                defenders += 1
                if defenders >= MAX_DEFENDERS:
                    break

    damage = (24.0 + 18.0 * a.strength) * (1.0 + 0.25 * len(helpers)) \
        / (1.0 + 0.2 * defenders)
    from .mutations import effect
    if specialist:
        damage *= HUNTER_DAMAGE
    damage *= effect(a.mutation,'damage_out')*effect(b.mutation,'damage_in')
    b.health = max(0.0, b.health - damage)
    b.enemy_id = a.id
    b.fear_until = tick + FEAR_TICKS
    world.set_state(b, 'FLEE')

    if b.health > 0:
        # The victim survived; a retaliating stance strikes back.
        if escalates(b.stance, True):
            b.energy = max(0.0, b.energy - RETALIATION_COST)
            retaliation=(7.0+9.0*b.strength)*effect(b.mutation,'damage_out')*effect(a.mutation,'damage_in')
            a.health = max(0.0, a.health - retaliation)
            world.set_state(b, 'DEFEND')
        if a.health <= 0:
            world.kill_agent(a, 'retaliation', killer=b)
    else:
        # Kill exactly once via the world, then feed from the resulting
        # carrion only (no free loot).
        world.kill_agent(b, 'predation', killer=a)
        _feed_from_carrion(world, a, b.x, b.y)
    return True


def _feed_from_carrion(world, agent, x, y):
    available = max(0.0, float(_cell(world, world.carrion, x, y)))
    room = max(0.0, agent.max_energy - agent.energy)
    portion = CARRION_FEED
    if getattr(world, 'colonies', None) is not None:
        portion = COLONY_PORTIONS[agent.diet]
    feed = min(portion, available, room)
    if feed > 0.0:
        agent.energy += feed
        _set_cell(world, world.carrion, x, y, available - feed)


# ---------------------------------------------------------------------------
# group upkeep

def maintain_groups(world):
    """Prune stale memories, refresh/dissolve groups, and share energy."""
    tick = world.tick
    agents = list(world.agents.values())

    for agent in agents:
        _prune_memory(world, agent)
        _trim_memory(agent)

    # Allies within ALLY_RADIUS keep each other's contact timestamp fresh.
    for agent in agents:
        if agent.group_id <= 0:
            continue
        for other in world.nearby(agent, ALLY_RADIUS):
            if other.group_id == agent.group_id:
                agent.last_contact = tick
                other.last_contact = tick

    # Members separated from their group for too long leave it.
    for agent in agents:
        if agent.group_id > 0 and tick - agent.last_contact > SEPARATION_TICKS:
            agent.group_id = 0

    # Enforce the size cap deterministically (highest ids leave first),
    # then dissolve degenerate groups.  Members are never teleported.
    for gid, members in list(world.groups().items()):
        if len(members) > GROUP_LIMIT:
            for member in sorted(members, key=lambda m: m.id)[GROUP_LIMIT:]:
                member.group_id = 0
    for gid, members in list(world.groups().items()):
        if len(members) < 2:
            for member in members:
                member.group_id = 0

    # Energy sharing, once per social phase: each needy member receives at
    # most one conservative transfer from a distinct wealthy ally.
    for gid, members in sorted(world.groups().items()):
        members = sorted((m for m in members if _live(world, m)),
                         key=lambda m: m.id)
        if len(members) < 2:
            continue
        spent = set()
        for recipient in members:
            if recipient.energy >= SHARE_RECIPIENT_MAX:
                continue
            donors = [m for m in members
                      if m.id != recipient.id and m.id not in spent
                      and m.energy > SHARE_DONOR_MIN and world.distance(m,recipient)<=2]
            if not donors:
                continue
            donors.sort(key=lambda m: (-m.energy, m.id))
            donor = donors[0]
            _transfer(donor, recipient)
            spent.add(donor.id)


# ---------------------------------------------------------------------------
# social phase

def social_phase(world):
    """Run one social phase: upkeep, then hunts, contests, and encounters.

    The caller invokes this every 12 ticks after movement/lifecycle with a
    fresh spatial index.  Each living agent acts at most once.
    """
    maintain_groups(world)
    ids = list(world.agents.keys())
    world.random.shuffle(ids)
    if getattr(world, 'colonies', None) is not None:
        # A creature already stalking keeps its turn before social encounters.
        ids.sort(key=lambda aid: not predation.wants_prey(world, world.agents[aid]))
    engaged = set()
    for aid in ids:
        if aid in engaged:
            continue
        agent = world.agents.get(aid)  # re-checked: may have died this phase
        if agent is None or agent.last_attack==world.tick:
            continue
        if _try_hunt(world, agent, engaged):
            continue
        if _try_contest(world, agent, engaged):
            continue
        neighbours = [c for c in world.nearby(agent, ENCOUNTER_RANGE)
                      if c.id not in engaged and c.last_attack!=world.tick]
        if not neighbours:
            continue
        neighbours.sort(key=lambda c: (world.distance(agent, c), c.id))
        if encounter(world, agent, neighbours[0]) is not None:
            engaged.add(agent.id)
            engaged.add(neighbours[0].id)


def _try_hunt(world, agent, engaged):
    if getattr(world, 'colonies', None) is not None:
        if not predation.wants_prey(world, agent):
            return False
        target = predation.quarry(world, agent, ATTACK_RANGE)
    else:
        if agent.diet == 'HUNTER':
            hungry = agent.energy < HUNTER_HUNGER
        elif agent.diet == 'OMNI':
            hungry = agent.energy < OMNI_HUNGER
        else:
            return False
        if not hungry:
            return False
        prey = [c for c in world.nearby(agent, ATTACK_RANGE)
                if not (agent.group_id > 0 and c.group_id == agent.group_id)]
        target = min(prey, key=lambda c: (c.health, world.distance(agent, c), c.id),
                     default=None)
    if target is None or not attack(world, agent, target):
        return False
    engaged.update((agent.id, target.id))
    return True


def _try_contest(world, agent, engaged):
    if agent.stance != 'HAWK' or agent.energy <= CONTEST_ENERGY:
        return False
    if float(_cell(world, world.resources, agent.x, agent.y)) >= CONTEST_RESOURCE:
        return False
    rivals = [c for c in world.nearby(agent, ATTACK_RANGE)
              if not (agent.group_id > 0 and c.group_id == agent.group_id)]
    if not rivals:
        return False
    if world.random.random() >= CONTEST_CHANCE:
        return False
    rivals.sort(key=lambda c: (c.health, world.distance(agent, c), c.id))
    target = rivals[0]
    if attack(world, agent, target):
        engaged.add(agent.id)
        engaged.add(target.id)
        return True
    return False
