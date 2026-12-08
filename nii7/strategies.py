"""Small, explicit strategies from repeated cooperation and animal conflict games."""
STRATEGIES = ('COOP', 'DEFECT', 'RECIP', 'PAVLOV')
STANCES = ('HAWK', 'DOVE', 'GUARD')
DIETS = ('GRAZER', 'OMNI', 'HUNTER')
PAYOFFS = {('C', 'C'): (3., 3.), ('C', 'D'): (0., 5.),
           ('D', 'C'): (5., 0.), ('D', 'D'): (1., 1.)}


def choose_action(strategy, previous=None):
    if strategy not in STRATEGIES:
        raise ValueError('unknown strategy')
    if strategy == 'COOP':
        return 'C'
    if strategy == 'DEFECT':
        return 'D'
    if previous is None:
        return 'C'
    own, other = previous[:2]
    if (own, other) not in PAYOFFS:
        raise ValueError('invalid remembered actions')
    if strategy == 'RECIP':
        return other
    return 'C' if own == other else 'D'


def escalates(stance, provoked=False):
    if stance not in STANCES:
        raise ValueError('unknown conflict stance')
    return stance == 'HAWK' or (stance == 'GUARD' and provoked)
