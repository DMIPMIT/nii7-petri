import copy
import unittest
from nii7.simulation import World

class HabitatTests(unittest.TestCase):
    def pair(self):
        w=World(seed=9);w.agents={a.id:a for a in list(w.agents.values())[:2]}
        for i,a in enumerate(w.agents.values()):
            a.x=10+i;a.y=10;a.group_id=1;a.strategy='COOP';a.energy=60.;a.age=100
        w._reindex();return w,list(w.agents.values())

    def test_thermal_gene_exists(self):
        a=next(iter(World().agents.values()))
        self.assertTrue(hasattr(a,'thermal'))

    def test_insulation_has_cold_benefit_and_maintenance_cost(self):
        from nii7.habitats import thermal_cost
        cold=dict(temperature=-25.,wind=20.)
        warm=dict(temperature=30.,wind=0.)
        self.assertLess(thermal_cost(cold,1.,0.),thermal_cost(cold,0.,0.))
        self.assertGreater(thermal_cost(warm,1.,0.),thermal_cost(warm,0.,0.))
        self.assertLess(thermal_cost(cold,.5,.65),thermal_cost(cold,.5,0.))

    def test_shelter_is_funded_and_reduces_exposure(self):
        from nii7.habitats import upkeep,protection
        w,agents=self.pair();w.tick=120;before=sum(a.energy for a in agents)
        upkeep(w)
        self.assertEqual(len(w.shelters),1)
        self.assertAlmostEqual(before-sum(a.energy for a in agents),4.)
        self.assertGreater(protection(w,agents[0]),0.)
        self.assertEqual(w.metrics['shelter'],1)
        agents[0].x=30
        self.assertEqual(protection(w,agents[0]),0.)
        w.tick=121;strength=w.shelters[0]['strength'];upkeep(w)
        self.assertLess(w.shelters[0]['strength'],strength)

    def test_poor_or_solitary_or_defecting_creatures_do_not_build(self):
        from nii7.habitats import upkeep
        for mode in ('poor','alone','defect'):
            w,agents=self.pair();w.tick=120
            if mode=='poor':
                for a in agents:a.energy=10.
            elif mode=='alone':agents[1].group_id=0
            else:
                for a in agents:a.strategy='DEFECT'
            upkeep(w);self.assertEqual(w.shelters,[])

    def test_thermal_inheritance_archive_and_migration_roundtrip(self):
        w,agents=self.pair();a=agents[0];a.thermal=.9
        a.energy=95.;a.age=100;w.tick=400;a.last_birth=0
        child=w.reproduce(a)
        self.assertIsNotNone(child);self.assertTrue(.84<=child.thermal<=.96)
        w._archive_genome(a)
        self.assertEqual(w.archive[0]['traits']['thermal'],.9)
        clone=World.from_dict(w.to_dict());self.assertEqual(clone.agents[a.id].thermal,.9)
        data=w.to_dict();data.pop('shelters')
        for item in data['agents']:item.pop('thermal')
        old=World.from_dict(data)
        self.assertTrue(all(a.thermal==.5 for a in old.agents.values()))
        data['agents'][0]['thermal']=float('nan')
        with self.assertRaises(ValueError):World.from_dict(data)

    def test_shelter_validation_and_cap(self):
        from nii7.habitats import upkeep
        w,agents=self.pair();w.tick=120
        w.shelters=[dict(x=i*4,y=30,group=i+10,strength=30.) for i in range(12)]
        before=sum(a.energy for a in agents);upkeep(w)
        self.assertEqual(len(w.shelters),12);self.assertEqual(sum(a.energy for a in agents),before)
        w.shelters[0]['strength']=float('nan')
        with self.assertRaises(ValueError):World.from_dict(w.to_dict())
