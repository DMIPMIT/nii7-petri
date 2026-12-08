"""Slow Life-like colonies on a drifting toroidal nutrient bed.

Wall time schedules generations. The cellular rules do not use randomness.
A separate, round-local RNG builds the substrate; observing or restarting a
round never consumes the animals' random stream.
"""

import base64
import binascii
import math
import re

import numpy as np


STEP_SECONDS = 12 * 60
ROUND_SECONDS = 14 * 86400
ROUND_STEPS = ROUND_SECONDS // STEP_SECONDS
MAX_CATCHUP = 24

ASSIMILATION = 'B345/S4567'
COAGULATION = 'B378/S235678'


def _rule(birth, survive):
    return np.array([n in birth for n in range(9)] +
                    [n in survive for n in range(9)], dtype=bool)


_RULES = {ASSIMILATION: _rule((3, 4, 5), (4, 5, 6, 7)),
          COAGULATION: _rule((3, 7, 8), (2, 3, 5, 6, 7, 8))}


def life_step(cells, rule=COAGULATION):
    """Apply one exact simultaneous Moore-neighbour generation on a torus."""
    current = np.asarray(cells, dtype=bool).astype(np.uint8)
    vertical = current + np.roll(current, 1, axis=0) + np.roll(current, -1, axis=0)
    neighbours = vertical + np.roll(vertical, 1, axis=1) + np.roll(vertical, -1, axis=1) - current
    return _RULES[rule][neighbours + 9 * current]


def _clock(now):
    if type(now) not in (int, float) or not math.isfinite(now):
        raise ValueError('invalid colony clock')
    return float(now)


def _nutrient_bed(rng, shape):
    """A few long, irregular islands; the harmonics meet at both torus seams."""
    h, w = shape
    yy, xx = np.ogrid[:h, :w]
    x = (2 * math.pi / w) * xx
    y = (2 * math.pi / h) * yy
    field = np.zeros(shape, dtype=float)
    for fx, fy, weight in ((2, 0, .6), (0, 2, .5), (3, 1, .6), (1, -2, .65),
                           (2, 2, .6), (4, -1, .45), (6, 3, .25), (11, -4, .1)):
        field += weight * np.cos(fx * x + fy * y + rng.uniform(0, 2 * math.pi))
    # Percentile ranks give different coasts comparable amounts of usable space.
    ranks = field.ravel().argsort(kind='mergesort')
    fertility = np.empty(h * w, dtype=np.uint8)
    fertility[ranks] = np.arange(h * w, dtype=np.int64) * 256 // (h * w)
    return fertility.reshape(shape)


class ColonyMap:
    @classmethod
    def create(cls, world, now):
        result = cls()
        result.last_result = None
        result._start(world, 1, _clock(now))
        return result

    def _start(self, world, round_number, started_at):
        self.round = round_number
        self.started_at = started_at
        self.generation = 0
        seed = (world.seed + round_number * 2654435761) & 0xffffffff
        rng = np.random.RandomState(seed)
        shape = (2 * world.height, 2 * world.width)
        self._fertility = _nutrient_bed(rng, shape)
        self._dx = 1 if rng.randint(2) else -1
        self._dy = 1 if rng.randint(2) else -1
        # Several dense inocula form in the richest pockets, with empty channels.
        self.cells = (self._fertility >= 211) & (rng.random_sample(shape) < .64)

    @property
    def day(self):
        return min(14, 1 + self.generation * STEP_SECONDS // 86400)

    def cover_at(self, x, y):
        """Fraction of the four terrain cells that cover this world tile."""
        h, w = self.cells.shape
        x, y = (2 * x) % w, (2 * y) % h
        return .25 * int(self.cells[y:y + 2, x:x + 2].sum())

    def _offset(self, generation):
        return self._dy * (generation // 37), self._dx * (generation // 13)

    def _drift_to(self, target):
        """Move existing material with the current, including elapsed offline time."""
        old_y, old_x = self._offset(self.generation)
        new_y, new_x = self._offset(target)
        if (new_y, new_x) != (old_y, old_x):
            self.cells = np.roll(self.cells, (new_y - old_y, new_x - old_x), axis=(0, 1))
        self.generation = target

    def _disperse(self, world):
        """A passing animal carries a small spore cluster out of a productive tile."""
        if not world.agents:
            return
        ids = sorted(world.agents)
        animal = world.agents[ids[(self.round + self.generation // 8) % len(ids)]]
        if world.resources[animal.y, animal.x] < .35:
            return
        h, w = self.cells.shape
        x, y = 2 * animal.x + self._dx, 2 * animal.y + self._dy
        for dy, dx in ((0, 0), (0, 1), (1, -1), (1, 0), (2, 0)):
            self.cells[(y + dy) % h, (x + dx) % w] = True

    def _step(self, world):
        generation = self.generation + 1
        # Four pulses of Assimilation per 32 generations soften the aggregating front.
        rule = ASSIMILATION if generation % 32 >= 28 else COAGULATION
        self.cells = life_step(self.cells, rule)
        self._drift_to(generation)
        if generation % 8 == 0:
            self._disperse(world)
        # The hospitable shelf widens over the round, then recedes in the last days.
        phase = generation / ROUND_STEPS
        shore = 171 - int(31 * math.sin(math.pi * phase) + 14 * phase)
        bed = np.roll(self._fertility, self._offset(generation), axis=(0, 1))
        self.cells &= bed >= shore

    def _run_until(self, world, target, budget):
        count = min(budget, target - self.generation)
        self._drift_to(target - count)
        for _ in range(count):
            self._step(world)
        return count

    def _result(self, observed_only):
        coverage = int(100 * float(self.cells.mean()) + .5)
        if observed_only:
            status = 'SEEN'
        elif coverage >= 25:
            status = 'BLOOM'
        elif coverage >= 10:
            status = 'HOLDS'
        else:
            status = 'FADED'
        return 'R{} {} {}%'.format(self.round, status, coverage)

    def advance(self, world, now):
        """Advance to wall time and return True exactly once per observed rollover.

        A long absence advances the calendar arithmetically. We replay at most
        MAX_CATCHUP generations across both sides of a rollover. A missed ending
        reports the last observed coverage; intermediate unseen rounds are skipped.
        """
        elapsed = _clock(now) - self.started_at
        if elapsed < 0:
            return False
        rounds, remainder = divmod(elapsed, ROUND_SECONDS)
        target = int(remainder // STEP_SECONDS)
        budget = MAX_CATCHUP
        if rounds:
            missing = ROUND_STEPS - self.generation
            observed_only = missing > budget
            if not observed_only:
                budget -= self._run_until(world, ROUND_STEPS, budget)
            self.last_result = self._result(observed_only)
            self._start(world, self.round + int(rounds), self.started_at + rounds * ROUND_SECONDS)
        if target > self.generation:
            self._run_until(world, target, budget)
        return bool(rounds)

    def to_dict(self):
        packed = np.packbits(self.cells.ravel()).tobytes()
        return dict(round=self.round, started_at=self.started_at, generation=self.generation,
                    shape=list(self.cells.shape), cells=base64.b64encode(packed).decode('ascii'),
                    last_result=self.last_result)

    @classmethod
    def restore(cls, world, data):
        h, w = 2 * world.height, 2 * world.width
        if not isinstance(data, dict):
            raise ValueError('invalid colony snapshot')
        round_number, generation = data.get('round'), data.get('generation')
        result = data.get('last_result')
        if (type(round_number) is not int or round_number < 1 or type(generation) is not int or
                not 0 <= generation < ROUND_STEPS or data.get('shape') != [h, w] or
                (result is not None and (not isinstance(result, str) or
                 not re.fullmatch(r'R[1-9][0-9]* (BLOOM|HOLDS|FADED|SEEN) (100|[1-9]?[0-9])%', result)))):
            raise ValueError('invalid colony metadata')
        length = (h * w + 7) // 8
        encoded = data.get('cells')
        if not isinstance(encoded, str) or len(encoded) != 4 * ((length + 2) // 3):
            raise ValueError('invalid colony terrain length')
        try:
            packed = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError('invalid colony terrain encoding') from exc
        if len(packed) != length:
            raise ValueError('invalid colony terrain length')
        bits = np.unpackbits(np.frombuffer(packed, dtype=np.uint8))
        if bits[h * w:].any():
            raise ValueError('invalid colony terrain padding')
        saved = cls()
        saved._start(world, round_number, _clock(data.get('started_at')))
        saved.cells = bits[:h * w].reshape((h, w)).astype(bool)
        saved.generation = generation
        saved.last_result = result
        return saved
