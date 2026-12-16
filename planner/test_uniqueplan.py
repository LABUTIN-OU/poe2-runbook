# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Уникальный предмет в плане (их заметка 2026-12-16: «умения уникальных предметов сами в план не приходят … читается
как недосмотр или баг»): цель слота называют уникальным («Хватка несмертия (Grasp of Undeath)»); класс периода — по его
базе; надетый засчитывается только уникальный с этим именем на любом языке клиента; его умения (карточки poe2db: каталог
uniques[имя].grants) приходят в план сами, с его шагами; умение, которое дают только уникальные, — умение от предмета;
крафт его не крафтит; список названий слота в редакторе показывает уникальные своей группой.
Запуск: python -m unittest planner.test_uniqueplan"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import granted  # noqa: E402
import slotwear  # noqa: E402

GRASP = 'Хватка несмертия (Grasp of Undeath)'
STEPS = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
         {'id': 'grim', 'zone': 'G1_3', 'name': 'Заросли'}, {'id': 'after', 'zone': 'G1_4', 'name': 'После'}]


class UniquePlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
        if not ((cls.cat or {}).get('uniques') or {}).get('Grasp of Undeath', {}).get('grants'):
            raise unittest.SkipTest('каталог данных игры без умений уникальных')

    def plan(self, weapon=GRASP, until=None):
        goals = [{'id': 'w0', 'slot': 'weapon', 'title': 'Увядший жезл (Withered Wand)', 'need': 'start'},
                 {'id': 'w1', 'slot': 'weapon', 'title': weapon, 'need': 'trial'}]
        if until:
            goals.append({'id': 'w2', 'slot': 'weapon', 'title': 'Увядший жезл (Withered Wand)', 'need': until})
        raw = {'title': 'проба', 'steps': STEPS, 'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Wand']}]}],
               'goals': goals}
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, granted.add(self.cat, raw)), self.cat)
        self.assertEqual(problems, [])
        return plan

    def goal(self, plan, gid):
        return next((g for g in plan['goals'] if g['id'] == gid), None)

    def test_named_unique(self):
        """Название цели — уникальный: английское имя, имена на языках клиента, своя картинка; базы — его база."""
        self.assertEqual(gamedata.unique_named(self.cat, GRASP)[0], 'Grasp of Undeath')
        self.assertEqual(gamedata.unique_named(self.cat, 'Хватка несмертия')[0], 'Grasp of Undeath')
        self.assertIsNone(gamedata.unique_named(self.cat, 'Увядший жезл (Withered Wand)'))
        exact, recs = gamedata.named_bases(self.cat, GRASP, ['Wand'])
        self.assertEqual((exact, [b['name'] for b in recs]), (False, ['Galvanic Wand']))
        g = self.goal(self.plan(), 'w1')
        self.assertEqual((g['unique'], g['icon']), ('Grasp of Undeath', 'uniq-rodofenervation'))
        self.assertIn('Хватка несмертия', g['uniqueNames'])
        self.assertNotIn('spec', g)

    def test_worn_only_this_unique(self):
        """Надетый засчитывается только уникальный с этим именем (на любом языке клиента), а не любая его база."""
        g = self.goal(self.plan(), 'w1')
        self.assertTrue(slotwear.fits(g, {'rarity': 'unique', 'name': 'Хватка несмертия', 'base_en': 'Galvanic Wand'}))
        self.assertTrue(slotwear.fits(g, {'rarity': 'unique', 'name': 'Grasp of Undeath', 'base_en': 'Galvanic Wand'}))
        self.assertFalse(slotwear.fits(g, {'rarity': 'rare', 'name': 'Хватка несмертия', 'base_en': 'Galvanic Wand'}))
        self.assertFalse(slotwear.fits(g, {'rarity': 'rare', 'name': 'Сумрачный напев', 'base_en': 'Galvanic Wand',
                                           'base': 'Электризующий жезл'}))

    def test_its_skills_come_by_themselves(self):
        """Умения уникального приходят в план сами, с его шагами: «Поднятие оболочки» (его дают только уникальные — тоже
        умение от предмета) и «Вытягивание маны»; сменили жезл на «Увядший» — «Снять» на этом шаге."""
        plan = self.plan(until='grim')
        by = {g['title'].split(' (')[-1].rstrip(')'): g for g in plan['goals'] if g.get('kind') == 'skill'}
        husk = by['Raise Husk']
        self.assertEqual((husk['given']['kind'], husk['given']['by'], husk.get('need'), husk.get('until')),
                         ('item', GRASP, 'trial', 'grim'))
        self.assertTrue(husk.get('fromItem'))
        self.assertIn('Grasp of Undeath', husk.get('grantUniques'))
        self.assertIn('Mana Drain', by)
        self.assertIn('Chaos Bolt', by)            # «Увядший жезл» до и после: его умение — своё
        self.assertEqual([f for f in buildcheck.item_skill_findings(self.cat, plan)], [])

    def test_craft_does_not_craft_it(self):
        """Крафт уникальный не крафтит: период слота с уникальным — как без названной базы."""
        import craftplan
        plan = self.plan()
        at = {'slots': [{'id': 'weapon', 'gear': 'Wand'}]}
        got = craftplan._period(self.cat, at, 'weapon', ['w1'], plan['goals'])
        self.assertTrue(got)
        self.assertNotIn(GRASP, [t for _, _, _, t in got])

    def test_editor_list(self):
        """Редактор: уникальные по классам — название, база и что даёт (своё умение — с уровнем)."""
        rows = buildplan.class_uniques(self.cat)['Wand']
        row = next(r for r in rows if r['name'] == GRASP)
        self.assertEqual(row['base'], 'Электризующий жезл (Galvanic Wand)')
        self.assertEqual([(x['name'], x['level']) for x in row['grants']],
                         [('Вытягивание маны (Mana Drain)', None), ('Поднятие оболочки (Raise Husk)', 7)])
        facts = buildplan.gem_facts(self.cat)
        self.assertIn(GRASP, facts['Raise Husk']['uniques'])


if __name__ == '__main__':
    unittest.main()
