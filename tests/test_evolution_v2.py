import copy
import tempfile
import unittest
from pathlib import Path
from nii7.simulation import World
from nii7.persistence import load_world, save_world


class EvolutionV2Tests(unittest.TestCase):
    def test_legacy_migration_preserves_existing_life(self):
        w=World(seed=14); old=w.to_dict(); old['version']=1
        for a in old['agents']:
            for name in ('strategy','stance','diet','strength','sociability','health','memory','group_id'):
                a.pop(name,None)
        loaded=World.from_dict(old)
        self.assertEqual(loaded.tick,w.tick)
        self.assertEqual(loaded.total_births,w.total_births)
        self.assertEqual(loaded.random.getstate(),w.random.getstate())
        for before,after in zip(old['agents'],loaded.to_dict()['agents']):
            for key in ('id','energy','age','lineage','generation','keys','x','y'):
                self.assertEqual(before[key],after[key])
        self.assertEqual(loaded.to_dict()['version'],2)

    def test_roundtrip_includes_ecology_and_next_moves(self):
        w=World(seed=22)
        for _ in range(240):w.step()
        other=World.from_dict(w.to_dict())
        for _ in range(100):w.step();other.step()
        self.assertEqual(w.to_dict(),other.to_dict())

    def test_mating_preserves_energy_and_inherits_traits(self):
        w=World(seed=30); a,b=list(w.agents.values())[:2]
        w.agents={a.id:a,b.id:b}; a.x=a.y=10;b.x=11;b.y=10
        for p in (a,b):p.energy=100;p.age=150;p.health=100;p.strategy='RECIP';p.diet='GRAZER';p.last_birth=-1000
        total=a.energy+b.energy
        child=w.reproduce(a,b)
        self.assertIsNotNone(child)
        self.assertLessEqual(a.energy+b.energy+child.energy,total)
        self.assertEqual(child.lineage,a.lineage)
        self.assertEqual(child.age,0)
        self.assertIsNone(w.reproduce(a,b))
        self.assertEqual(w.metrics['birth'],1)

    def test_young_and_wounded_cannot_breed(self):
        w=World(seed=8);a=next(iter(w.agents.values()));a.energy=100
        self.assertIsNone(w.reproduce(a))
        a.age=200;a.health=10
        self.assertIsNone(w.reproduce(a))

    def test_strict_load_never_replaces_bad_or_future_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'world.json';text='{"version":999}'
            p.write_text(text)
            with self.assertRaises(ValueError):load_world(p,strict=True)
            self.assertEqual(p.read_text(),text)

    def test_dead_body_energy_is_transferred_only_once(self):
        w=World(seed=8);a=next(iter(w.agents.values()));a.energy=30
        self.assertTrue(w.kill_agent(a,'test'))
        self.assertFalse(w.kill_agent(a,'test'))
        self.assertAlmostEqual(float(w.carrion.sum()),30)

    def test_malformed_traits_or_overlapping_cells_rejected(self):
        w=World(seed=8);data=w.to_dict()
        data['agents'][0]['strategy']='arbitrary'
        with self.assertRaises(ValueError):World.from_dict(data)
        data=w.to_dict();data['agents'][0]['health']=float('nan')
        with self.assertRaises(ValueError):World.from_dict(data)
        data=w.to_dict();data['agents'][1]['x']=data['agents'][0]['x'];data['agents'][1]['y']=data['agents'][0]['y']
        with self.assertRaises(ValueError):World.from_dict(data)

    def test_hungry_hunter_searches_beyond_its_food_patch(self):
        w=World(seed=11);a=next(iter(w.agents.values()))
        w.agents={a.id:a};a.x=a.y=10;a.energy=50;a.diet='HUNTER';a.age=200;a.curiosity=0
        w.resources.fill(.5);w._reindex()
        w._move(a,{(10,10)})
        self.assertNotEqual((a.x,a.y),(10,10))
        self.assertEqual(a.state,'PATROL')

    def test_hunt_flee_and_follow_never_teleport(self):
        for mode in ('HUNT','FLEE','FOLLOW'):
            with self.subTest(mode=mode):
                w=World(seed=7);b,a=list(w.agents.values())[:2]
                w.agents={a.id:a,b.id:b};a.x=a.y=10;b.x,b.y=5,16
                a.age=100;a.energy=50;a.group_id=b.group_id=0
                a.diet='HUNTER';b.diet='GRAZER'
                if mode=='FLEE':a.enemy_id=b.id;a.fear_until=60
                if mode=='FOLLOW':a.diet='GRAZER';a.group_id=b.group_id=1
                w._reindex();before=(a.x,a.y)
                w._move(a,{(a.x,a.y),(b.x,b.y)})
                self.assertLessEqual(max(abs(a.x-before[0]),abs(a.y-before[1])),1)

if __name__=='__main__':unittest.main()
