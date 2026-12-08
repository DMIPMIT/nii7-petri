"""Deterministic ecology with inherited tactics and local interactions."""

from __future__ import annotations

import copy
import math
import random
from typing import Any, Iterable

import numpy as np

from .climate import growth_factor
from . import colony_session
from .model import Agent
from .strategies import STRATEGIES, STANCES, DIETS, choose_action
from .mutations import effect, birth_mutation, stress_tick
from .weather import default_weather, validate_weather


EPOCHS = ("BLOOM", "STABLE", "DROUGHT", "MUTATION")
EPOCH_RESOURCE_CAP = {"BLOOM": 1.0, "STABLE": 0.82, "DROUGHT": 0.42, "MUTATION": 0.74}


def _as_lists(value: Any) -> Any:
    if isinstance(value, tuple):
        return [_as_lists(item) for item in value]
    if isinstance(value, list):
        return [_as_lists(item) for item in value]
    return value


def _as_tuples(value: Any) -> Any:
    if isinstance(value, list):
        return tuple(_as_tuples(item) for item in value)
    return value


class World:
    """A bounded two-dimensional world that always grows a new culture."""

    def __init__(
        self,
        width: int = 96,
        height: int = 54,
        seed: int = 7,
        max_agents: int = 160,
        _initialize: bool = True,
    ) -> None:
        self.width = int(width)
        self.height = int(height)
        self.seed = int(seed)
        self.max_agents = int(max_agents)
        self.random = random.Random(self.seed)
        self.tick = 0
        self.agents: dict[int, Agent] = {}
        self.archive: list[dict[str, Any]] = []
        self.events: list[str] = []
        self.total_births = 0
        self.next_agent_id = 1
        self.next_lineage_id = 1
        self.next_group_id = 1
        self.colonies = None
        self.metrics = {}
        self.jev_hints = 0
        self.shelters = []
        self.calendar = dict(next_at=0.,last_at=0.,count=0)
        self.disaster = None
        self.chronicle = []
        self.activity = []
        self.active_event = None
        self.event_history = []
        self.focus_id = 0
        self.focus_until = 0
        self.weather = default_weather()
        self._buckets = {}
        self._group_map = {}
        self.locks = np.zeros((self.height, self.width, 3), dtype=np.int16)
        self.resources = np.zeros((self.height, self.width), dtype=np.float32)
        self.carrion = np.zeros((self.height, self.width), dtype=np.float32)
        if _initialize:
            self._make_environment()
            self.reseed(28)
            self.log("CULTURE 001 INITIALIZED")
        self._reindex()

    def distance(self, a, b):
        dx, dy = abs(a.x-b.x), abs(a.y-b.y)
        return max(min(dx, self.width-dx), min(dy, self.height-dy))

    def groups(self):
        result = {}
        for a in self.agents.values():
            if a.group_id:
                result.setdefault(a.group_id, []).append(a)
        return result

    def _reindex(self):
        self._buckets = {}
        for a in self.agents.values():
            self._buckets.setdefault((a.x//6, a.y//6), []).append(a.id)
        self._group_map = self.groups()

    def nearby(self, agent, radius):
        nx, ny = (self.width+5)//6, (self.height+5)//6
        span = (radius+5)//6 + 1
        cells = {((agent.x//6+dx)%nx, (agent.y//6+dy)%ny)
                 for dx in range(-span,span+1) for dy in range(-span,span+1)}
        ids = set()
        for cell in cells:
            ids.update(self._buckets.get(cell, ()))
        return [self.agents[i] for i in sorted(ids) if i != agent.id and i in self.agents
                and self.distance(agent,self.agents[i]) <= radius]

    def set_state(self, agent, state, duration=45):
        agent.state = state
        agent.state_until = self.tick + duration

    def record(self, kind, a=None, b=None):
        self.metrics[kind] = self.metrics.get(kind, 0) + 1
        if self.colonies is not None:
            colony_session.witness(self, kind, a, b)
        self.activity.append([self.tick, kind, a.id if a else 0, b.id if b else 0])
        self.activity = self.activity[-1024:]
        labels = {'kill':'HUNT', 'birth':'BIRTH', 'group':'PACK FORMED',
                  'betray':'BETRAYAL', 'rescue':'SPORE REVIVAL'}
        if kind in labels:
            self.log('{} {}{}'.format(labels[kind], a.id if a else '',
                     ' / '+str(b.id) if b else ''))

    def remember(self, kind, text):
        self.chronicle.append(dict(tick=self.tick,kind=str(kind)[:24],text=str(text)[:78]))
        self.chronicle=self.chronicle[-32:]

    def recent_counts(self, ticks=180):
        counts = {}
        for tick, kind, _, _ in self.activity:
            if tick > self.tick-ticks:
                counts[kind] = counts.get(kind,0)+1
        return counts

    def kill_agent(self, agent, cause, killer=None):
        if agent.id not in self.agents:
            return False
        self._archive_genome(agent)
        self.carrion[agent.y,agent.x] = min(100., float(self.carrion[agent.y,agent.x]) + max(0.,agent.energy))
        del self.agents[agent.id]
        self.record('death', agent)
        if killer is not None and killer.id != agent.id:
            killer.kills += 1
            killer.fitness += 2
            self.record('kill',killer,agent)
        return True

    def _traits(self, parent=None, mate=None):
        if parent is None:
            return dict(strategy=self.random.choice(STRATEGIES), stance=self.random.choice(STANCES),
                        diet=self.random.choice(('GRAZER','GRAZER','GRAZER','OMNI','OMNI','HUNTER')),
                        strength=self.random.uniform(.25,.85), sociability=self.random.uniform(.25,.95), thermal=self.random.uniform(.15,.85))
        result = {}
        for key, options in [('strategy',STRATEGIES),('stance',STANCES),('diet',DIETS)]:
            result[key] = getattr(self.random.choice((parent,mate)) if mate else parent,key)
            if self.random.random()<.06:
                result[key] = self.random.choice(options)
        for key in ('strength','sociability','thermal'):
            value = (getattr(parent,key)+getattr(mate,key))/2 if mate else getattr(parent,key)
            result[key] = max(.1,min(.98,value+self.random.uniform(-.06,.06)))
        result['mutation'] = birth_mutation(self.random,parent.mutation,
            mate.mutation if mate else None,
            self.epoch_name=='MUTATION' or max(parent.stress,mate.stress if mate else 0)>=120)
        return result

    @property
    def epoch_name(self) -> str:
        return EPOCHS[(self.tick // 900) % len(EPOCHS)]

    def log(self, message: str) -> None:
        self.events.append(f"T{self.tick:06d} {message}")
        self.events = self.events[-12:]

    def _make_environment(self) -> None:
        yy, xx = np.mgrid[0 : self.height, 0 : self.width]
        phases = [self.random.uniform(0, math.tau) for _ in range(6)]
        for channel in range(3):
            field = (
                127.0
                + 66.0 * np.sin(xx * (0.055 + channel * 0.012) + phases[channel])
                + 43.0 * np.cos(yy * (0.11 + channel * 0.017) + phases[channel + 3])
            )
            self.locks[:, :, channel] = np.clip(field, 0, 255).astype(np.int16)
        self.resources = np.clip(
            0.64 + 0.22 * np.sin(xx * 0.08 + phases[0]) * np.cos(yy * 0.13 + phases[1]),
            0.12,
            1.0,
        ).astype(np.float32)

    def _change_region(self) -> None:
        cx = self.random.randrange(self.width)
        cy = self.random.randrange(self.height)
        radius = self.random.randint(9, 24)
        yy, xx = np.mgrid[0 : self.height, 0 : self.width]
        dx = np.minimum(np.abs(xx - cx), self.width - np.abs(xx - cx))
        dy = np.minimum(np.abs(yy - cy), self.height - np.abs(yy - cy))
        distance = np.sqrt(dx * dx + dy * dy)
        weight = np.clip(1.0 - distance / radius, 0.0, 1.0)
        for channel in range(3):
            shift = self.random.randint(-38, 38)
            updated = self.locks[:, :, channel].astype(np.float32) + weight * shift
            self.locks[:, :, channel] = np.clip(updated, 0, 255).astype(np.int16)
        self.resources = np.clip(
            self.resources + weight * self.random.uniform(-0.24, 0.28), 0.0, 1.0
        ).astype(np.float32)
        if self.epoch_name == "MUTATION":
            self.log("REGIONAL MUTATION BLOOM")
        elif self.epoch_name == "DROUGHT":
            self.log("RESOURCE FRONT COLLAPSES")
        else:
            self.log("HABITAT LOCKS SHIFT")

    def _empty_cell(self, near: tuple[int, int] | None = None) -> tuple[int, int] | None:
        occupied = {(agent.x, agent.y) for agent in self.agents.values()}
        candidates: Iterable[tuple[int, int]]
        if near is None:
            candidates = (
                (self.random.randrange(self.width), self.random.randrange(self.height))
                for _ in range(300)
            )
        else:
            x, y = near
            neighbours = [
                ((x + dx) % self.width, (y + dy) % self.height)
                for dy in (-1, 0, 1)
                for dx in (-1, 0, 1)
                if dx or dy
            ]
            self.random.shuffle(neighbours)
            candidates = neighbours
        for x, y in candidates:
            if (x, y) not in occupied:
                return x, y
        return None

    def _new_agent(
        self,
        x: int,
        y: int,
        keys: tuple[int, int, int],
        lineage: int | None = None,
        generation: int = 1,
        genes: tuple[float, float, float] | None = None,
        energy: float | None = None,
        mutated: bool = False,
        traits: dict | None = None,
    ) -> Agent:
        if lineage is None:
            lineage = self.next_lineage_id
            self.next_lineage_id += 1
        if genes is None:
            genes = (
                self.random.uniform(0.25, 0.85),
                self.random.uniform(0.2, 0.9),
                self.random.uniform(0.25, 0.85),
            )
        agent = Agent(
            id=self.next_agent_id,
            x=x,
            y=y,
            keys=keys,
            energy=self.random.uniform(46.0, 62.0) if energy is None else energy,
            age=0,
            lineage=lineage,
            generation=generation,
            mobility=genes[0],
            curiosity=genes[1],
            fertility=genes[2],
            state="MUTATE" if mutated else "FORAGE",
        )
        self.next_agent_id += 1
        for key,value in (traits if traits is not None else self._traits()).items():
            setattr(agent,key,value)
        agent.last_birth = self.tick
        agent.last_contact = self.tick
        agent.last_mutation = self.tick
        self.agents[agent.id] = agent
        self.total_births += 1
        return agent

    def reseed(self, count: int = 28) -> None:
        available = min(count, self.max_agents - len(self.agents))
        for _ in range(max(0, available)):
            cell = self._empty_cell()
            if cell is None:
                break
            keys = tuple(self.random.randrange(256) for _ in range(3))
            self._new_agent(cell[0], cell[1], keys)
            self.record('seed')

    def _archive_genome(self, agent: Agent) -> None:
        score = round(agent.fitness + agent.age * 0.012, 4)
        self.archive.append(
            {
                "keys": list(agent.keys),
                "lineage": agent.lineage,
                "generation": agent.generation,
                "genes": [agent.mobility, agent.curiosity, agent.fertility],
                "score": score,
                "traits": {key:getattr(agent,key) for key in ('strategy','stance','diet','strength','sociability','mutation','thermal')},
            }
        )
        self.archive.sort(key=lambda item: item["score"], reverse=True)
        self.archive = self.archive[:16]

    def spawn_from_archive(self) -> Agent | None:
        cell = self._empty_cell()
        if cell is None or len(self.agents) >= self.max_agents:
            return None
        if self.archive:
            donor = self.random.choice(self.archive[: min(8, len(self.archive))])
            keys = tuple(
                int(np.clip(key + self.random.randint(-6, 6), 0, 255)) for key in donor["keys"]
            )
            genes = tuple(float(value) for value in donor["genes"])
            agent = self._new_agent(
                cell[0],
                cell[1],
                keys,
                lineage=int(donor["lineage"]),
                generation=int(donor["generation"]) + 1,
                genes=genes,
                energy=44.0,
                mutated=True,
                traits=donor.get('traits'),
            )
            self.record('rescue',agent)
            return agent
        keys = tuple(self.random.randrange(256) for _ in range(3))
        agent = self._new_agent(cell[0], cell[1], keys, energy=48.0)
        self.record('rescue',agent)
        return agent

    def ensure_population(self) -> None:
        if not self.agents:
            for _ in range(min(28,self.max_agents)):
                if self.spawn_from_archive() is None:
                    break
            self.log("SPORES AWAKEN: NEW CULTURE")
            return
        if len(self.agents) < 8 and self.tick % 30 == 0:
            while len(self.agents) < 8:
                if self.spawn_from_archive() is None:
                    break
            self.log("ARCHIVE SPORES AWAKEN")

    def reproduce(self, parent: Agent, mate: Agent | None = None) -> Agent | None:
        if (parent.id not in self.agents or parent.age<80 or parent.health<55
                or self.tick-parent.last_birth<180 or parent.energy < 82.0
                or len(self.agents) >= self.max_agents):
            return None
        if mate is not None and (mate.id==parent.id or mate.id not in self.agents
                or mate.age<80 or mate.health<55 or mate.energy<65
                or self.tick-mate.last_birth<180 or self.distance(parent,mate)>2
                or mate.diet!=parent.diet):
            return None
        cell = self._empty_cell((parent.x, parent.y))
        if cell is None:
            return None
        mutation_scale = 1.5 if self.epoch_name == "MUTATION" else 1.0
        delta = max(1, round(6 * mutation_scale))
        keys = tuple(
            int(np.clip(key + self.random.randint(-delta, delta), 0, 255)) for key in parent.keys
        )
        genes = tuple(
            float(np.clip(gene + self.random.uniform(-0.04, 0.04) * mutation_scale, 0.08, 0.98))
            for gene in (parent.mobility, parent.curiosity, parent.fertility)
        )
        traits = self._traits(parent,mate)
        if mate is not None:
            contribution = parent.energy*.28+mate.energy*.28
            parent.energy *= .72
            mate.energy *= .72
            mate.last_birth = self.tick
            mate.children += 1
            self.set_state(mate,'MATE')
        else:
            contribution = parent.energy*.46
            parent.energy *= .54
        parent.last_birth = self.tick
        parent.children += 1
        child = self._new_agent(
            cell[0],
            cell[1],
            keys,
            lineage=parent.lineage,
            generation=parent.generation + 1,
            genes=genes,
            energy=max(1.,contribution-3),
            mutated=keys != parent.keys,
            traits=traits,
        )
        if parent.group_id and len(self.groups().get(parent.group_id,()))<8:
            child.group_id = parent.group_id
        self.set_state(parent,'MATE' if mate else 'MITOSIS')
        self.record('birth',parent,child)
        inherited={parent.mutation,mate.mutation if mate else parent.mutation}
        if child.mutation not in inherited:
            self.record('mutation',child)
            self.log('MUTATION {} BORN {}'.format(child.id,child.mutation))
            self.focus_id,self.focus_until=child.id,self.tick+180
        if mate is not None:
            self.record('mating',parent,mate)
        if child.generation % 10 == 0:
            self.log(f"LINE {parent.lineage:03d} REACHES GEN {child.generation}")
        return child

    def _compatibility(self, agent: Agent, x: int, y: int) -> float:
        locks = self.locks[y, x]
        difference = sum(abs(int(locks[index]) - agent.keys[index]) for index in range(3))
        return 1.0 - difference / 765.0

    def _move(self, agent: Agent, occupied: set[tuple[int, int]]) -> None:
        mode, target = self._purpose(agent)
        current_score = self._compatibility(agent, agent.x, agent.y) * float(
            self.resources[agent.y, agent.x]
        )
        # In a colony round grazers prefer the locally denser living substrate.
        # Score staying and moving on the same scale.
        graze_cover = self.colonies is not None and agent.diet == 'GRAZER' and mode is None
        if graze_cover:
            current_score += .12 * self.colonies.cover_at(agent.x, agent.y)
        options = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if not (dx or dy):
                    continue
                x, y = (agent.x + dx) % self.width, (agent.y + dy) % self.height
                if (x, y) in occupied:
                    continue
                score = self._compatibility(agent, x, y) * float(self.resources[y, x])
                if graze_cover:
                    score += .12 * self.colonies.cover_at(x, y)
                score += self.random.uniform(0.0, 0.08) * agent.curiosity
                if target is not None:
                    target_dx,target_dy=abs(x-target.x),abs(y-target.y)
                    distance=max(min(target_dx,self.width-target_dx),min(target_dy,self.height-target_dy))
                    delta=self.distance(agent,target)-distance
                    score += delta * (-.9 if mode in ('FLEE','EVAC') else .9 if mode=='REFUGE' else .65 if mode=='HUNT' else .25)
                elif mode=='PATROL':
                    heading=((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1))[(agent.id+self.tick//180)%8]
                    score += .35*(dx*heading[0]+dy*heading[1])
                options.append((score, x, y))
        if not options:
            if agent.state_until<=self.tick:agent.state = "REST"
            return
        score, x, y = max(options)
        if score > current_score + 0.015 or self.random.random() < agent.curiosity * 0.08:
            occupied.remove((agent.x, agent.y))
            agent.x, agent.y = x, y
            occupied.add((x, y))
            if mode:
                self.set_state(agent,mode)
            elif agent.state_until<=self.tick:
                agent.state = "MIGRATE"
            agent.energy -= 0.055 + agent.mobility * 0.035

    def _purpose(self, agent):
        enemy=self.agents.get(agent.enemy_id)
        if agent.fear_until>self.tick and enemy and self.distance(agent,enemy)<9:
            return 'FLEE',enemy
        from .observer import refuge
        mode,target=refuge(self,agent)
        if mode:return mode,target
        if self.colonies is not None:
            from .predation import pursuit
            intent = pursuit(self, agent)
            if intent is not None:
                return intent
        elif agent.age>=60 and ((agent.diet=='HUNTER' and agent.energy<92) or
                              (agent.diet=='OMNI' and agent.energy<38)):
            prey=[b for b in self.nearby(agent,6) if
                  not (agent.group_id and b.group_id==agent.group_id)]
            if prey:return 'HUNT',min(prey,key=lambda b:(self.distance(agent,b),b.health,b.id))
            return 'PATROL',None
        members=self._group_map.get(agent.group_id,())
        if members:
            leader=min(members,key=lambda a:a.id)
            if leader.id!=agent.id and self.distance(agent,leader)>2:
                return 'FOLLOW',leader
        return None,None

    def _live(self, agent: Agent, occupied: set[tuple[int, int]]) -> bool:
        if agent.health<=0:
            return False
        agent.age += 1
        from .habitats import thermal_cost,protection
        from .observer import refuge
        emergency=refuge(self,agent)[0] is not None
        stress_tick(self,agent)
        compatibility = self._compatibility(agent, agent.x, agent.y)
        resource = float(self.resources[agent.y, agent.x])
        gain = max(0.0, compatibility - 0.16) * resource * 1.28
        gain *= {'GRAZER':1.,'OMNI':.7,'HUNTER':.20}[agent.diet]
        gain *= effect(agent.mutation,'forage')
        self.resources[agent.y, agent.x] = max(0.0, resource - gain * 0.012)
        if agent.diet!='GRAZER' and agent.energy<85:
            eaten=min(1.6,float(self.carrion[agent.y,agent.x]),agent.max_energy-agent.energy-gain)
            eaten=max(0.,eaten)
            self.carrion[agent.y,agent.x]-=eaten
            gain+=eaten
            if eaten:self.set_state(agent,'SCAVENGE')
        agent.energy += gain
        if agent.health<100 and agent.energy>30:
            agent.health=min(100.,agent.health+effect(agent.mutation,'heal'))
            agent.energy-=effect(agent.mutation,'heal_cost')

        if agent.energy < 18.0:
            if agent.state_until<=self.tick:agent.state = "REST"
            agent.energy -= .09*effect(agent.mutation,'metabolism')
            if (agent.diet!='GRAZER' or emergency) and self.random.random()<.45*effect(agent.mutation,'movement'):
                self._move(agent,occupied)
        else:
            if agent.state_until<=self.tick:agent.state = "FEED" if gain > 0.3 else "FORAGE"
            agent.energy -= (.11 + agent.mobility*.025 + agent.strength*.015)*effect(agent.mutation,'metabolism')
            moving = .55+agent.mobility*.35 if agent.fear_until>self.tick else .65+agent.mobility*.3 if agent.diet=='HUNTER' and agent.energy<92 else .18+agent.mobility*.36
            if emergency:moving=.9
            if self.random.random() < moving*effect(agent.mutation,'movement'):
                self._move(agent, occupied)

        agent.energy -= thermal_cost(self.weather,agent.thermal,protection(self,agent))
        agent.energy = min(agent.max_energy, max(0.0, agent.energy))
        agent.fitness += max(0.0, gain - 0.08) + 0.001
        max_age = 2200 + int(agent.mobility * 700) + int(agent.curiosity * 300)
        if agent.energy <= 0.0 or agent.age >= max_age or agent.health<=0:
            return False
        if agent.energy >= 82.0 and self.random.random() < agent.fertility * 0.025:
            mates=[a for a in self.nearby(agent,2) if a.age>=80 and a.health>=55 and a.energy>=65
                   and a.diet==agent.diet and self.tick-a.last_birth>=180
                   and choose_action(a.strategy,a.memory.get(str(agent.id)))=='C']
            child = self.reproduce(agent,self.random.choice(mates) if mates else None)
            if child is not None:
                occupied.add((child.x, child.y))
        return True

    def step(self) -> None:
        self.tick += 1
        from .events import update_environment
        from .habitats import upkeep
        from .disasters import update_disaster
        upkeep(self)
        update_disaster(self)
        update_environment(self)
        cap = EPOCH_RESOURCE_CAP[self.epoch_name]
        regeneration = 0.0035 if self.epoch_name == "BLOOM" else 0.0022
        regeneration *= growth_factor(self.weather)
        self.resources = np.clip(
            self.resources + regeneration * (cap - self.resources), 0.0, 1.0
        ).astype(np.float32)
        decay=np.minimum(self.carrion,.035)
        self.carrion-=decay
        self.resources=np.minimum(1.,self.resources+decay*.012).astype(np.float32)
        if self.tick % 300 == 0:
            self._change_region()
        occupied = {(agent.x, agent.y) for agent in self.agents.values()}
        self._reindex()
        order=sorted(self.agents)
        self.random.shuffle(order)
        for agent_id in order:
            agent = self.agents.get(agent_id)
            if agent is not None and not self._live(agent, occupied):
                occupied.discard((agent.x, agent.y))
                self.kill_agent(agent,'natural')
        if self.tick%12==0:
            from .ecology import social_phase
            self._reindex()
            social_phase(self)
        self.ensure_population()
        from .observer import observe
        observe(self)
        if self.focus_id not in self.agents or self.tick>=self.focus_until:
            candidates=sorted(self.agents.values(),key=lambda a:(a.kills+a.children,a.fitness,a.id),reverse=True)[:8]
            self.focus_id=self.random.choice(candidates).id if candidates else 0
            self.focus_until=self.tick+900
        if self.tick % 1800 == 0:
            self.log(f"CENSUS {len(self.agents):03d} / {self.epoch_name}")

    def to_dict(self) -> dict[str, Any]:
        data = {
            "version": 2,
            "width": self.width,
            "height": self.height,
            "seed": self.seed,
            "max_agents": self.max_agents,
            "tick": self.tick,
            "agents": [self.agents[key].to_dict() for key in sorted(self.agents)],
            "archive": self.archive,
            "events": self.events,
            "total_births": self.total_births,
            "next_agent_id": self.next_agent_id,
            "next_lineage_id": self.next_lineage_id,
            "locks": self.locks.tolist(),
            "resources": self.resources.tolist(),
            "rng_state": _as_lists(self.random.getstate()),
            "carrion": self.carrion.tolist(),
            "next_group_id": self.next_group_id,
            "metrics": dict(self.metrics),
            "jev_hints": self.jev_hints,
            "shelters": [dict(s) for s in self.shelters],
            "calendar": dict(self.calendar),
            "disaster": dict(self.disaster) if self.disaster else None,
            "chronicle": [dict(c) for c in self.chronicle],
            "activity": [list(item) for item in self.activity],
            "active_event": dict(self.active_event) if self.active_event else None,
            "event_history": list(self.event_history),
            "focus_id": self.focus_id,
            "focus_until": self.focus_until,
            "weather": copy.deepcopy(self.weather),
        }

        if self.colonies is not None:
            data.update(version=3, colonies=self.colonies.to_dict(),
                        colony_events=[dict(e) for e in self.colony_events],
                        colony_baseline=dict(self.colony_baseline))
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "World":
        if data.get('version') not in (1,2,3):
            raise ValueError('unsupported world snapshot version')
        world = cls(
            width=int(data["width"]),
            height=int(data["height"]),
            seed=int(data["seed"]),
            max_agents=int(data["max_agents"]),
            _initialize=False,
        )
        world.tick = int(data["tick"])
        world.agents = {}
        for item in data["agents"]:
            agent = Agent.from_dict(item)
            if agent.id in world.agents:
                raise ValueError('duplicate creature id')
            world.agents[agent.id] = agent
        world.archive = list(data["archive"])
        world.events = list(data["events"])
        world.total_births = int(data["total_births"])
        world.next_agent_id = int(data["next_agent_id"])
        world.next_lineage_id = int(data["next_lineage_id"])
        world.locks = np.asarray(data["locks"], dtype=np.int16).reshape(
            world.height, world.width, 3
        )
        world.resources = np.asarray(data["resources"], dtype=np.float32).reshape(
            world.height, world.width
        )
        world.random.setstate(_as_tuples(data["rng_state"]))
        if 'carrion' in data:
            world.carrion=np.asarray(data['carrion'],dtype=np.float32).reshape(world.height,world.width)
        world.next_group_id=int(data.get('next_group_id',1))
        world.metrics=dict(data.get('metrics',{}))
        world.jev_hints=data.get('jev_hints',0)
        if type(world.jev_hints) is not int or not 0<=world.jev_hints<=10**12:
            raise ValueError('invalid Jev hint counter')
        world.activity=[list(item) for item in data.get('activity',[])[-1024:]]
        world.active_event=dict(data['active_event']) if data.get('active_event') else None
        world.event_history=list(data.get('event_history',[])[-16:])
        world.focus_id=int(data.get('focus_id',0))
        world.focus_until=int(data.get('focus_until',0))
        if 'weather' in data:
            validate_weather(data['weather'])
            world.weather = copy.deepcopy(data['weather'])
        if (len(world.agents)>world.max_agents or world.next_agent_id<=max(world.agents,default=0)
                or len({(a.x,a.y) for a in world.agents.values()})!=len(world.agents)
                or any(not (0<=a.x<world.width and 0<=a.y<world.height) for a in world.agents.values())):
            raise ValueError('invalid world population')
        for array,maximum in ((world.resources,1.),(world.carrion,100.),(world.locks,255)):
            if not np.isfinite(array).all() or (array<0).any() or (array>maximum).any():
                raise ValueError('invalid world resource field')
        from .habitats import validate_shelters
        from .disasters import validate_calendar,validate_disaster,default_calendar
        from .observer import validate_chronicle
        world.shelters=validate_shelters(data.get('shelters',[]),world.width,world.height)
        world.calendar=validate_calendar(data.get('calendar',default_calendar()))
        world.disaster=validate_disaster(data.get('disaster'),world.width,world.height)
        world.chronicle=validate_chronicle(data.get('chronicle',[]))
        if data["version"] == 3:
            colony_session.restore(world, data)
        world._reindex()
        return world
