"""Original crab-microbe sprites; no external sprite assets are used."""

from __future__ import annotations

from .model import Agent


_BASE = (
    "...XX..XX...",
    "..XXX..XXX..",
    "..XXXXXXXX..",
    ".XXXXXXXXXX.",
    ".XXXXXXXXXX.",
    "XXOOXXXXOOXX",
    "XXXXXXXXXXXX",
    ".XXXXXXXXXX.",
    ".XXXXXXXXXX.",
    "..X.X..X.X..",
    "..X.X..X.X..",
    "............",
)

_CLAWS = (
    "...XX..XX...",
    "..XX....XX..",
    "...X....X...",
    "..X......X..",
)


def sprite_for(agent: Agent) -> tuple[str, ...]:
    rows = list(_BASE)
    variant = agent.lineage % len(_CLAWS)
    rows[0] = _CLAWS[variant]

    if agent.state == "REST":
        rows[0] = "............"
        rows[1] = "............"
        rows[5] = "XXOXXXXXXOXX"
        rows[9] = "...X....X..."
        rows[10] = "...X....X..."
    elif agent.state == "FEED":
        rows[0] = ".X........X."
        rows[1] = ".XX......XX."
        rows[6] = "XXOOOOOOOOXX"
    elif agent.state == "MIGRATE":
        if agent.id % 2:
            rows[9] = ".X..X..X..X."
            rows[10] = "..X......X.."
        else:
            rows[9] = "..X......X.."
            rows[10] = ".X..X..X..X."
    elif agent.state == "MITOSIS":
        rows[4] = ".XXOOXXOOXX."
        rows[5] = "XXOXOXXOXOXX"
        rows[6] = "XXOOOXXOOOXX"
    elif agent.state == "MUTATE":
        rows[0] = "X..XX..XX..X"
        rows[1] = "..XXX..XXX.."
        rows[4] = ".XXOXOOXOXX."
        rows[6] = "XXOOOOOOOOXX"
    elif agent.state in ('HUNT','ASSIST','DEFEND'):
        rows[0] = 'X..XX..XX..X'
        rows[1] = 'XX.XX..XX.XX'
        rows[6] = 'XXXOXXXXOXXX'
    elif agent.state in ('FLEE','FOLLOW'):
        rows[9] = '.X..X..X..X.'
        rows[10] = 'X..X..X..X..'
    elif agent.state == 'MATE':
        rows[4] = '.XXOOXXOOXX.'
    elif agent.state == 'SCAVENGE':
        rows[6] = 'XXXOOOOOOXXX'

    if agent.energy < 18.0 and agent.state != "REST":
        rows[5] = "XXOXXXXXXOXX"
    if agent.mutation=='SHELL':
        rows[2]='.XXXXXXXXXX.'
        rows[3]='XXOXXXXXXOXX'
        rows[7]='XXXXXXXXXXXX'
    elif agent.mutation=='FANGS':
        rows[6]='XXOOOOOOOOXX'
        rows[7]='.XXOXXXXOXX.'
        rows[8]='.XXOXXXXOXX.'
    elif agent.mutation=='CHLORO':
        rows[0]='XX..X..X..XX'
        rows[1]='.XXX....XXX.'
    elif agent.mutation=='REGEN':
        rows[2]='..XXXOXXXX..'
        rows[3]='.XXXOOOXXXX.'
        rows[4]='.XXXXOXXXXX.'
    return tuple(rows)
