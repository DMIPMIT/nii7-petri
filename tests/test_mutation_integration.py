import unittest
from unittest.mock import patch
from nii7.simulation import World
from nii7.ecology import attack
from nii7.sprites import sprite_for
from nii7.render import render_frame


class MutationIntegrationTests(unittest.TestCase):
    def lone(self, mutation='NONE'):
        w=World(seed=9,_initialize=False)
        a=w._new_agent(10,10,(128,128,128),energy=50)
        a.mutation=mutation;a.age=100;a.health=100;a.mobility=.5;a.strength=.5;a.diet='GRAZER'
        w.resources.fill(0);w._reindex()
        return w,a

    def damage(self, attacker='NONE', victim='NONE'):
        w,a=self.lone(attacker)
        b=w._new_agent(11,10,(128,128,128),energy=50)
        b.mutation=victim;b.stance='DOVE';b.health=100;w._reindex()
        self.assertTrue(attack(w,a,b))
        return 100-b.health

    def test_damage_uses_benefits_and_vulnerabilities(self):
        base=self.damage()
        self.assertAlmostEqual(self.damage(victim='SHELL'),base*.65)
        self.assertAlmostEqual(self.damage(attacker='FANGS'),base*1.30)
        self.assertAlmostEqual(self.damage(attacker='CHLORO'),base*.70)
        self.assertAlmostEqual(self.damage(victim='REGEN'),base*1.15)

    def test_fangs_cost_more_every_tick_even_without_attack(self):
        costs=[]
        for tag in ('NONE','FANGS'):
            w,a=self.lone(tag)
            a.thermal=0.  # Isolate fang metabolism from the independent insulation cost.
            with patch.object(w.random,'random',return_value=1):w._live(a,{(10,10)})
            costs.append(50-a.energy)
        self.assertAlmostEqual(costs[1],costs[0]*1.45)

    def test_shell_slows_real_movement_attempts(self):
        calls=[]
        for tag in ('NONE','SHELL'):
            w,a=self.lone(tag);a.diet='HUNTER'
            with patch.object(w.random,'random',return_value=.6),patch.object(w,'_move') as move:
                w._live(a,{(10,10)})
                calls.append(move.call_count)
        self.assertEqual(calls,[1,0])

    def test_regeneration_recovers_more_and_spends_more(self):
        healths=[];energies=[]
        for tag in ('NONE','REGEN'):
            w,a=self.lone(tag);a.health=70
            with patch.object(w.random,'random',return_value=1):w._live(a,{(10,10)})
            healths.append(a.health);energies.append(a.energy)
        self.assertAlmostEqual(healths[0],70.10);self.assertAlmostEqual(healths[1],70.35)
        self.assertLess(energies[1],energies[0])

    def test_chloro_extra_food_is_paid_from_resource(self):
        gains=[];spent=[]
        for tag in ('NONE','CHLORO'):
            w,a=self.lone(tag);w.resources.fill(.5)
            with patch.object(w.random,'random',return_value=1):w._live(a,{(10,10)})
            gains.append(a.energy-50);spent.append((.5-float(w.resources[10,10]))/.012)
        self.assertGreater(gains[1],gains[0])
        self.assertAlmostEqual(spent[1],spent[0]*1.25,places=4)
        self.assertLess(gains[1],spent[1])

    def test_birth_and_archive_preserve_phenotype(self):
        w,a=self.lone('SHELL');a.energy=100;a.last_birth=-1000
        with patch('nii7.simulation.birth_mutation',return_value='SHELL'):
            child=w.reproduce(a)
        self.assertEqual(child.mutation,'SHELL');self.assertEqual(child.last_mutation,w.tick)
        w.kill_agent(a,'test');w.archive=w.archive[:1]
        revived=w.spawn_from_archive()
        self.assertEqual(revived.mutation,'SHELL')

    def test_old_snapshot_defaults_and_new_snapshot_continues_exactly(self):
        w,a=self.lone('SHELL');a.stress=77;a.last_mutation=-200
        data=w.to_dict();restored=World.from_dict(data)
        self.assertEqual(restored.agents[a.id].mutation,'SHELL')
        self.assertEqual(restored.agents[a.id].stress,77)
        for _ in range(200):w.step();restored.step()
        self.assertEqual(w.to_dict(),restored.to_dict())
        for old in data['agents']:
            for key in ('mutation','stress','last_mutation'):old.pop(key,None)
        migrated=World.from_dict(data)
        self.assertEqual(migrated.agents[a.id].mutation,'NONE')
        self.assertEqual(migrated.random.getstate(),World.from_dict(data).random.getstate())
        data['agents'][0]['mutation']='GODMODE'
        with self.assertRaises(ValueError):World.from_dict(data)

    def test_phenotype_is_visible_without_changing_simulation(self):
        w,a=self.lone();w.focus_id=a.id
        normal=sprite_for(a)
        for tag in ('SHELL','FANGS','CHLORO','REGEN'):
            a.mutation=tag;before=w.to_dict()
            self.assertNotEqual(sprite_for(a),normal)
            picture=render_frame(w,{},800,480)
            self.assertEqual(picture.size,(800,480))
            self.assertEqual(w.to_dict(),before)
