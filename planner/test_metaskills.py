# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Мета-умение («Богохульство»): в его гнёзда вставляют и камни умений, которые игра туда пускает (каталог: accepts), —
«Путы времени» в первом гнезде (их тема 2026-12-15: «у нас богохульство там первый камень путы времени, но я просто знаю об
этом, но игрок знать не будет этого»; макет одобрен 2026-12-16). Камень такого гнезда — камень умения: уровень огранки
(skillGem) и зона, с которой он падает (opens); он занимает гнездо — номера гнёзд за ним сдвигаются; «Богохульство»
занимает дух за каждое проклятие в гнёздах; проклятие требует атрибутов как камень умения; проверка плана не зовёт его
«камнем поддержки, которого нет», а камень умения, которого мета-умение не примет, — замечание.
Запуск: python -m unittest planner.test_metaskills"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import granted  # noqa: E402
import limits  # noqa: E402

BL = 'Богохульство (Blasphemy)'
TC = 'Путы времени (Temporal Chains)'
# уровни зон шагов по данным игры: 1, 16, 33, 34 — неогранённый камень умения 7 уровня падает с 23-й зоны,
# «Богохульство» (камень духа 8 уровня) — с 27-й: проклятие встанет на шаге s2
STEPS = [{'id': 's%d' % i, 'zone': z, 'name': 'Шаг %d' % i} for i, z in enumerate(('G1_1', 'G2_1', 'G3_1', 'G3_3'))]


class MetaSkillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
        gems = (cls.cat or {}).get('gems') or {}
        if not gems or not (gems.get('SkillGemBlasphemy') or {}).get('accepts'):
            raise unittest.SkipTest('каталог данных игры без гнёзд мета-умений')

    def plan(self, sockets=(TC, 'Ритуальное проклятие (Ritualistic Curse)', 'Сила замедления (Slow Potency)'), extra=()):
        """План, собранный как на сервере (granted.add, справка игры, norm_plan): «Богохульство» и его гнёзда по порядку."""
        goals = [{'id': 'bl', 'kind': 'skill', 'title': BL}]
        goals += [{'id': 'x%d' % i, 'kind': 'support', 'title': t, 'for': 'bl'} for i, t in enumerate(sockets)]
        raw = {'title': 'проба', 'steps': STEPS, 'slots': [], 'goals': goals + list(extra)}
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, granted.add(self.cat, raw)), self.cat)
        self.assertEqual(problems, [])
        return plan

    def goal(self, plan, gid):
        return next(g for g in plan['goals'] if g['id'] == gid)

    def test_game_names_what_its_sockets_take(self):
        """Что принимают гнёзда «Богохульства», знает игра: пять проклятий, по уровню огранки; редактор получает это
        английскими именами (gem_facts)."""
        facts = buildplan.gem_facts(self.cat)
        self.assertEqual(facts['Blasphemy']['accepts'],
                         ['Enfeeble', 'Elemental Weakness', 'Temporal Chains', 'Vulnerability', 'Despair'])
        self.assertNotIn('accepts', facts['Temporal Chains'])

    def test_skill_gem_in_a_socket(self):
        """Камень умения в гнезде мета-умения: уровень огранки и зона, с которой он падает (не раньше самого
        «Богохульства»); уровня поддержки у него нет; гнездо он занимает — «Сила замедления» стоит в третьем, его делает
        Малая сфера."""
        plan = self.plan()
        tc = self.goal(plan, 'x0')
        self.assertEqual((tc.get('skillGem'), tc.get('supLevel'), tc.get('opens')), (7, None, 27))
        self.assertEqual(self.goal(plan, 'x1').get('supLevel'), 3)
        self.assertEqual(self.goal(plan, 'x2')['socket']['n'], 3)
        self.assertIn('Lesser', self.goal(plan, 'x2')['socket']['orb'])
        # без срока его ставят, как только можно: с шага, где неогранённый камень умения 7 уровня уже падает
        self.assertEqual(attrneed.support_soonest(self.cat, plan)['x0'], 2)
        # у обычного умения такого гнезда нет: камень умения там — не камень умения гнезда
        other = self.plan(extra=[{'id': 'c', 'kind': 'skill', 'title': 'Инфекция (Contagion)'},
                                 {'id': 'y', 'kind': 'support', 'title': TC, 'for': 'c'}])
        self.assertIsNone(self.goal(other, 'y').get('skillGem'))

    def test_spirit_per_curse(self):
        """«Богохульство» занимает 60 духа за каждое проклятие в гнёздах: пока проклятие не вставлено — ничего; цена —
        данные игры, поля «Дух» нет. Без проклятия в плане — дух не занимает вовсе."""
        plan = self.plan()
        p = limits.Prep(self.cat, plan)
        before = [x for x in p.reserve(1, [])['parts'] if x['goal'] == 'bl']
        after = [x for x in p.reserve(2, [])['parts'] if x['goal'] == 'bl']
        self.assertEqual(before, [])
        self.assertEqual([(x['by'], x['spirit'], x['paid']) for x in after], [('game', 60, 1)])
        self.assertEqual(limits.skills(self.cat, plan)['bl'], {'game': 60, 'perCurse': 60, 'curses': 1, 'at': 60})
        bare = self.plan(sockets=('Ритуальное проклятие (Ritualistic Curse)',))
        self.assertEqual([x for x in limits.Prep(self.cat, bare).reserve(3, [])['parts'] if x['goal'] == 'bl'], [])
        self.assertEqual(limits.skills(self.cat, bare)['bl'], {'game': 60, 'perCurse': 60, 'curses': 0})
        # два проклятия в двух гнёздах — вдвое
        two = self.plan(sockets=(TC, 'Слабость (Enfeeble)'))
        self.assertEqual([x['spirit'] for x in limits.Prep(self.cat, two).reserve(3, [])['parts'] if x['goal'] == 'bl'], [120])
        # проклятие, которое в том же гнезде сменил камень поддержки, вынуто: духа за него нет
        swap = self.plan(sockets=(TC,), extra=[{'id': 'z', 'kind': 'support', 'title': 'Ритуальное проклятие (Ritualistic Curse)',
                                                 'for': 'bl', 'part': '#x0', 'need': 's3'}])
        self.assertEqual([x['spirit'] for x in limits.Prep(self.cat, swap).reserve(2, [])['parts'] if x['goal'] == 'bl'], [60])
        self.assertEqual([x for x in limits.Prep(self.cat, swap).reserve(3, [])['parts'] if x['goal'] == 'bl'], [])

    def test_curse_requires_like_a_skill_gem(self):
        """Проклятие в гнезде требует атрибутов как камень умения, на уровне «как можно выше» — с шага, где его можно
        вставить; во вместимость камней поддержки оно не идёт."""
        plan = self.plan()
        p = limits.Prep(self.cat, plan)
        self.assertEqual([x for x in p.require(1, [])['int']['parts'] if x.get('goal') == 'x0'], [])
        here = [x for x in p.require(2, [])['int']['parts'] if x.get('goal') == 'x0']
        self.assertEqual(len(here), 1)
        self.assertEqual(here[0]['by'], 'gem')
        self.assertGreaterEqual(here[0]['level'], 7)
        self.assertNotIn('x0', [g['id'] for g, _, _, _ in attrneed.supports_in_use(self.cat, plan)])

    def test_plan_check(self):
        """Проверка плана: камень умения, который мета-умение принимает, — не замечание; камень умения, которого оно не
        примет, — замечание словами игры; в обычном умении камень умения — «камня поддержки нет», как раньше. Проклятие
        со сроком раньше, чем падает его неогранённый камень, — «так рано не получить»."""
        plan = self.plan(sockets=(TC, 'Огненный шар (Fireball)'),
                         extra=[{'id': 'c', 'kind': 'skill', 'title': 'Инфекция (Contagion)'},
                                {'id': 'y', 'kind': 'support', 'title': TC, 'for': 'c'}])
        found = {f['goal']: f['text'] for f in buildcheck.name_findings(self.cat, plan)}
        self.assertNotIn('x0', found)
        self.assertEqual(found['x1'], 'Это мета-умение такой камень умения в гнездо не примет')
        self.assertEqual(found['y'], 'Камня поддержки с таким названием в данных игры нет')
        early = self.plan(sockets=(TC,))
        self.goal(early, 'x0')['need'] = 's1'
        late = [f for f in buildcheck.game_findings(self.cat, early) if f['goal'] == 'x0']
        self.assertEqual(len(late), 1)
        self.assertIn('неогранённый камень умения 7 уровня', late[0]['text'])

    def test_play_column(self):
        """«Игра»: в столбце гнезда проклятие — камень умения «с 7 ур.» (skillGem), не уровень поддержки; точек плитки —
        по всем гнёздам плана, с ним."""
        plan = self.plan()
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100 + 100 * i, 'code': s['zone'], 'level': i + 1, 'name': s['zone'], 'seed': 1}
                      for i, s in enumerate(STEPS[:3])]
        v = core.derive(plan, run, 1000)
        row = next(r for r in v['holders'] if r['id'] == 'skill:bl')
        rungs = [x for p in row['parts'] for x in p.get('rungs') or () if x['id'] in ('x0', 'x1', 'x2')]
        self.assertEqual([(x['id'], x['skillGem'], x['level']) for x in rungs], [('x0', 7, None), ('x1', None, 3), ('x2', None, 1)])
        self.assertEqual(len(row['socks']['cols']), 5)


if __name__ == '__main__':
    unittest.main()
