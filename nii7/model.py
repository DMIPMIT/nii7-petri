"""Serializable creatures for the NII-7 world."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any
from .strategies import STRATEGIES, STANCES, DIETS
from .mutations import MUTATIONS


@dataclass
class Agent:
    id: int
    x: int
    y: int
    keys: tuple[int, int, int]
    energy: float
    age: int
    lineage: int
    generation: int
    mobility: float
    curiosity: float
    fertility: float
    state: str = "FORAGE"
    fitness: float = 0.0
    max_energy: float = 100.0
    strategy: str = 'RECIP'
    stance: str = 'GUARD'
    diet: str = 'GRAZER'
    strength: float = 0.5
    sociability: float = 0.6
    health: float = 100.0
    group_id: int = 0
    memory: dict = field(default_factory=dict)
    last_attack: int = -1000
    last_birth: int = -1000
    last_contact: int = 0
    fear_until: int = 0
    enemy_id: int = 0
    kills: int = 0
    children: int = 0
    state_until: int = 0
    mutation: str = 'NONE'
    stress: int = 0
    last_mutation: int = -1200
    thermal: float = 0.5

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["keys"] = list(self.keys)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Agent":
        agent = cls(
            id=int(data["id"]),
            x=int(data["x"]),
            y=int(data["y"]),
            keys=tuple(int(value) for value in data["keys"]),
            energy=float(data["energy"]),
            age=int(data["age"]),
            lineage=int(data["lineage"]),
            generation=int(data["generation"]),
            mobility=float(data["mobility"]),
            curiosity=float(data["curiosity"]),
            fertility=float(data["fertility"]),
            state=str(data["state"]),
            fitness=float(data["fitness"]),
            max_energy=float(data.get("max_energy", 100.0)),
        )
        # Add variation to legacy individuals without consuming the saved RNG.
        defaults = {
            'strategy': ('COOP', 'DEFECT', 'RECIP', 'PAVLOV')[(agent.id + agent.lineage) % 4],
            'stance': ('HAWK', 'DOVE', 'GUARD')[(agent.id // 4) % 3],
            'diet': ('GRAZER', 'GRAZER', 'GRAZER', 'OMNI', 'OMNI', 'HUNTER', 'HUNTER')[agent.id % 7],
            'strength': 0.25 + 0.6 * agent.mobility,
            'sociability': 0.25 + 0.6 * agent.curiosity,
        }
        for name in ('strategy', 'stance', 'diet', 'strength', 'sociability', 'health',
                     'group_id', 'memory', 'last_attack', 'last_birth', 'last_contact',
                     'fear_until', 'enemy_id', 'kills', 'children', 'state_until',
                     'mutation', 'stress', 'last_mutation', 'thermal'):
            setattr(agent, name, data.get(name, defaults.get(name, getattr(agent, name))))
        if (agent.strategy not in STRATEGIES or agent.stance not in STANCES or agent.diet not in DIETS
                or not isinstance(agent.memory,dict)):
            raise ValueError('invalid creature traits')
        for name in ('energy','max_energy','health','strength','sociability','mobility','curiosity','fertility','fitness','thermal'):
            if not isinstance(getattr(agent,name),(int,float)) or not math.isfinite(getattr(agent,name)):
                raise ValueError('non-finite creature value')
        if not (0<=agent.energy<=agent.max_energy and agent.max_energy>0 and 0<agent.health<=100
                and all(0<=getattr(agent,k)<=1 for k in ('strength','sociability','mobility','curiosity','fertility','thermal'))):
            raise ValueError('creature value outside bounds')
        if len(agent.keys)!=3 or any(not 0<=key<=255 for key in agent.keys):
            raise ValueError('invalid genome keys')
        for key,entry in agent.memory.items():
            if (not str(key).isdigit() or not isinstance(entry,(tuple,list)) or len(entry) not in (3,4)
                    or entry[0] not in ('C','D') or entry[1] not in ('C','D')
                    or type(entry[2]) is not int or entry[2]<0
                    or (len(entry)==4 and (type(entry[3]) is not int or entry[3]<0))):
                raise ValueError('invalid social memory')
        for name in ('group_id','last_attack','last_birth','last_contact','fear_until','enemy_id','kills','children','state_until'):
            if type(getattr(agent,name)) is not int:
                raise ValueError('invalid creature counter')
        if min(agent.group_id,agent.kills,agent.children,agent.age)<0 or agent.id<1:
            raise ValueError('negative creature counter')
        if (agent.mutation not in MUTATIONS or type(agent.stress) is not int
                or not 0<=agent.stress<=240 or type(agent.last_mutation) is not int):
            raise ValueError('invalid mutation state')
        agent.memory = {str(k): list(v) for k, v in sorted(
            agent.memory.items(), key=lambda item: item[1][2])[-8:]}
        return agent
