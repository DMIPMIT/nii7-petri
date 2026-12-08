"""Local hunting decisions for the colony experiment."""

SCENT_RANGE = 7
LEAN_PATCH = .36
HEALTHY_RIVAL_RISK = 3.5


def wants_prey(world, agent):
    if agent.age < 60:
        return False
    if agent.diet == 'HUNTER':
        return agent.energy < 92
    if agent.diet == 'OMNI':
        return (agent.energy < 38 or
                (agent.energy < 82 and world.resources[agent.y, agent.x] < LEAN_PATCH))
    return False


def quarry(world, hunter, radius):
    """Follow a wounded quarry while its trail is fresh and in sight."""
    def rank(target):
        following = target.enemy_id == hunter.id and target.fear_until > world.tick
        risk = HEALTHY_RIVAL_RISK if target.diet == 'HUNTER' and target.health >= 50 else 0
        defence = 0 if target.stance == 'DOVE' else 1
        cost = world.distance(hunter, target) + target.health / 32 + defence + risk
        return not following, cost, target.id

    candidates = (c for c in world.nearby(hunter, radius)
                  if not (hunter.group_id and c.group_id == hunter.group_id))
    return min(candidates, key=rank, default=None)


def pursuit(world, agent):
    if not wants_prey(world, agent):
        return None
    target = quarry(world, agent, SCENT_RANGE)
    if target is not None:
        return 'HUNT', target
    return 'PATROL', None
