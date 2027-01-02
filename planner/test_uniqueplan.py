# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Уникальный предмет в плане (их заметка 2026-12-16: «умения уникальных предметов сами в план не приходят … читается
как недосмотр или баг»): цель слота называют уникальным («Хватка несмертия (Grasp of Undeath)»); класс периода — по его
базе; надетый засчитывается только уникальный с этим именем на любом языке клиента; его умения (карточки poe2db: каталог
uniques[имя].grants) приходят в план сами, с его шагами; умение, которое дают только уникальные, — умение от предмета;
крафт его не крафтит; список названий слота в редакторе показывает уникальные своей группой. Умение уникального в плане
одно, что бы автор у него ни записал: камни поддержки, дух, место в списке (granted: add, join).
Запуск: python -m unittest planner.test_uniqueplan"""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import granted  # noqa: E402
import itemcopy  # noqa: E402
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

    def test_the_step_that_only_wishes(self):
        """Уникальный предмет — цель слота, а не база, нужная билду: такая ступень решает, пока итог героя не говорит обратного (wish).
        Ступень с базой или группой игры решает первой, как прежде, — и уникальный, чьё умение план развивает."""
        husk = [{'id': 'husk', 'kind': 'skill', 'title': 'Поднятие оболочки (Raise Husk)'},
                {'id': 'gem', 'kind': 'support', 'title': 'Живучесть I (Vitality I)', 'for': 'husk', 'need': 'trial'}]
        drain = [dict(husk[0], title='Вытягивание маны (Mana Drain)'), husk[1]]         # его даёт и база «Attuned Wand»
        rare = {'rarity': 'rare', 'name': 'Сумрачный напев', 'base_en': 'Galvanic Wand', 'base': 'Электризующий жезл', 'cls_id': 'Wand', 'tags': ['wand']}
        withered = dict(rare, base_en='Withered Wand', base='Увядший жезл')
        whole, group, one = 'любой', 'Жезлы (Wand)', 'Увядший жезл (Withered Wand)'
        for names, held, item, more, want in (
                ((whole, GRASP), 1, rare, (), (-1, True)),
                ((group, GRASP), 1, rare, (), (-1, True)),              # оба — жезлы: класс билд не теряет
                ((GRASP, whole), 0, rare, (), (1, True)),
                ((group, one, GRASP), 2, rare, (), (-1, False)),        # между ними — база, которую план зовёт по имени
                ((group, one, GRASP), 2, withered, (), (-1, True)),
                ((GRASP, one), 0, withered, (), (1, False)),
                ((whole, GRASP), 1, rare, husk, (-1, False)),           # без него умения нет
                ((whole, GRASP), 1, rare, drain, (-1, True)),
                ((whole, GRASP), 0, dict(rare, rarity='unique', name='Grasp of Undeath'), (), (1, True)),
                ((whole, GRASP), 0, dict(rare, rarity='unique', name='Grasp of Undeath'), husk, (1, False))):
            with self.subTest(names=names, held=held, more=bool(more)):
                goals = [dict({'id': 'w%d' % n, 'slot': 'weapon', 'title': x, 'need': STEPS[n]['id']}, **({'any': True} if x == whole else {}))
                         for n, x in enumerate(names)]
                raw = {'title': 'проба', 'steps': STEPS, 'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Wand']}]}], 'goals': goals + list(more)}
                plan, problems = core.norm_plan(gamedata.with_facts(self.cat, granted.add(self.cat, raw)), self.cat)
                self.assertEqual(problems, [])
                lad = {'chain': [g['id'] for g in goals], 'have': {'id': 'w%d' % held, 'title': names[held]}}
                row = itemcopy.base_row(lad, plan['goals'], item)
                self.assertEqual((row['delta'], row['wish']), want)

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


WAND = 'Увядший жезл (Withered Wand)'
GASP, BRUTE = 'Последний вздох (Last Gasp)', 'Жестокость I (Brutality I)'
CAST, CAST2 = 'Быстрое сотворение I (Rapid Casting I)', 'Быстрое сотворение II (Rapid Casting II)'
ATTACK, ATTACK2 = 'Быстрые атаки I (Rapid Attacks I)', 'Быстрые атаки II (Rapid Attacks II)'
PART = 'rapid-cast' * 4         # имя гнезда — самое длинное, какое бывает: 40 знаков


def catalog_with_uniques():
    cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
    if not ((cat or {}).get('uniques') or {}).get('Grasp of Undeath', {}).get('grants'):
        raise unittest.SkipTest('каталог данных игры без умений уникальных')
    return cat


def gem(gid, title, skill, **more):
    return dict({'id': gid, 'kind': 'support', 'title': title, 'for': skill}, **more)


class OneGoalTest(unittest.TestCase):
    """Умение уникального предмета в плане одно. До 23.12.2026 оно вставало дважды, как только автор вставлял в него камень
    поддержки: одно с камнем и без шагов, второе с шагами и без камня; камень во втором давал третье — и все оставались в файле.
    «Поднятие оболочки» дают только уникальные предметы, «Вытягивание маны» — и базы."""

    @classmethod
    def setUpClass(cls):
        cls.cat = catalog_with_uniques()
        cls.husk, cls.drain = (gamedata.skill_title(cls.cat, en) for en in ('Raise Husk', 'Mana Drain'))

    def plan(self, goals, item=GRASP):
        """План, собранный как на сервере: в оружии предмет item с шага «Испытание», с шага «Заросли» — «Увядший жезл»."""
        raw = {'title': 'проба', 'steps': STEPS, 'goals': [
            {'id': 'w1', 'slot': 'weapon', 'title': item, 'need': 'trial'},
            {'id': 'w2', 'slot': 'weapon', 'title': WAND, 'need': 'grim'}] + copy.deepcopy(goals)}
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, granted.add(self.cat, raw)), self.cat)
        self.assertEqual(problems, [])
        return plan

    def skills(self, plan, en='Raise Husk'):
        return [g for g in plan['goals'] if g.get('kind') == 'skill' and core.english_name(g.get('title')) == en]

    def gems(self, goals):
        return [(g['id'], g['for'], g.get('part')) for g in goals if g.get('kind') == 'support']

    def test_skill_with_the_authors_gem_is_one(self):
        """Автор вставил камень: цель одна — его, с шагами предмета; что он записал в шаги сам, не в счёт; замечания нет."""
        plan = self.plan([{'id': 'skill-raise-husk', 'kind': 'skill', 'title': self.husk, 'need': 'after', 'until': 'start'},
                          gem('s1', GASP, 'skill-raise-husk')])
        self.assertEqual([(g['id'], g.get('need'), g.get('until'), g['given']) for g in self.skills(plan)],
                         [('skill-raise-husk', 'trial', 'grim', {'kind': 'item', 'by': GRASP})])
        self.assertEqual(self.gems(plan['goals']), [('s1', 'skill-raise-husk', None)])
        self.assertEqual(buildcheck.item_skill_findings(self.cat, plan), [])
        self.assertEqual([k for k, r in granted.view(plan).items() if r['title'] == self.husk], ['skill-raise-husk'])

    def test_every_skill_of_the_game_is_known_the_same_way(self):
        """Умение от предмета: план (granted) и справка игры (with_facts) узнают одни и те же умения — на всех умениях игры."""
        names = sorted(gamedata.fact_index(self.cat)['gems'])
        raw = {'title': 'проба', 'steps': STEPS, 'goals': [
            {'id': 'sk-%d' % n, 'kind': 'skill', 'title': gamedata.skill_title(self.cat, en)} for n, en in enumerate(names)]}
        plan = gamedata.with_facts(self.cat, granted.add(self.cat, raw))
        items = {en for n, en in enumerate(names) if plan['goals'][n].get('fromItem')}
        known = {en for n, en in enumerate(names) if (plan['goals'][n].get('given') or {}).get('kind') == 'item'}
        self.assertEqual(sorted(items ^ known), [])
        self.assertTrue({'Raise Husk', 'Mana Drain'} <= known)
        self.assertGreater(len(known), 100)

    def test_skill_whose_item_is_gone(self):
        """Умение записано, а предмета в плане уже нет: у уникальных — как у баз. Цель остаётся с камнями и без шагов, о ней
        говорит проверка билда."""
        for title, en in ((self.husk, 'Raise Husk'), (self.drain, 'Mana Drain')):
            with self.subTest(en):
                plan = self.plan([{'id': 'sk', 'kind': 'skill', 'title': title, 'need': 'trial', 'until': 'grim'}, gem('s1', GASP, 'sk')],
                                 item=WAND)
                self.assertEqual([(g['id'], g.get('need'), g.get('until'), g['given']) for g in self.skills(plan, en)],
                                 [('sk', None, None, {'kind': 'item', 'by': None})])
                self.assertEqual(self.gems(plan['goals']), [('s1', 'sk', None)])
                self.assertEqual([(f['goal'], f['level'], f['text']) for f in buildcheck.item_skill_findings(self.cat, plan)],
                                 [('sk', 'bad', 'Умение даёт только предмет — в плане нет ни одного такого предмета')])

    def test_goal_without_id_does_not_count(self):
        """Цели без id в плане нет (core.norm_plan) — и умение предмета она не заменяет: оно стоит в плане само."""
        for item, title, en in ((GRASP, self.husk, 'Raise Husk'), ('Гремящий скипетр (Rattling Sceptre)', None, 'Skeletal Warrior')):
            for gid in ({}, {'id': ''}):
                with self.subTest(en, **gid):
                    plan = self.plan([dict(gid, kind='skill', title=title or gamedata.skill_title(self.cat, en))], item=item)
                    self.assertEqual([(g['need'], g['given']['by'], g['given'].get('auto')) for g in self.skills(plan, en)],
                                     [('trial', item, True)])

    def old(self):
        """Цели, какими их оставила прежняя программа: пустая (записалась вместе с соседней), с камнями и ещё одна."""
        return [{'id': 'husk', 'kind': 'skill', 'title': self.husk, 'group': 'Навыки'},
                {'id': 'husk-2', 'kind': 'skill', 'title': self.husk, 'group': 'Навыки'},
                gem('a1', GASP, 'husk-2', group='Навыки'), gem('a2', CAST, 'husk-2', group='Навыки', part=PART),
                gem('a3', ATTACK, 'husk-2', group='Навыки'),
                {'id': 'gem9-husk-2', 'kind': 'gem', 'part': 'level', 'title': '9', 'for': 'husk-2', 'group': 'Навыки'},
                {'id': 'spark', 'kind': 'skill', 'title': 'Искра (Spark)', 'group': 'Навыки'}, gem('b1', GASP, 'spark', group='Навыки'),
                {'id': 'husk-3', 'kind': 'skill', 'title': core.english_name(self.husk), 'group': 'Ауры', 'spiritCost': 30},
                gem('c1', core.english_name(GASP), 'husk-3', group='Ауры'), gem('c2', ATTACK2, 'husk-3', group='Ауры', part=PART),
                gem('c3', CAST2, 'husk-3', group='Ауры', part=PART, need='grim'), gem('c4', BRUTE, 'husk-3', group='Ауры'),
                gem('c5', BRUTE, 'husk-3', group='Ауры'), gem('c6', GASP, 'husk-3', group='Ауры', until='grim'),
                gem('c7', ATTACK, 'husk-3', group='Ауры', part='attack'), gem('c8', ATTACK2, 'husk-3', group='Ауры', part='attack', need='grim'),
                {'id': 'gem9-husk-3', 'kind': 'gem', 'part': 'level', 'title': '9', 'for': 'husk-3', 'group': 'Ауры'},
                {'id': 'gem12-husk-3', 'kind': 'gem', 'part': 'level', 'title': '12', 'for': 'husk-3', 'group': 'Ауры'}]

    def test_old_copies_are_read_as_one_goal(self):
        """Несколько целей одного умения из файла прежней программы: остаётся первая, при которой есть камни, и все камни — при
        ней, со своими id и шагами. Гнездо, все камни которого стоят в одном гнезде другой цели, не повторяется: из короткого и
        длинного остаётся длинное; камень с другим шагом остаётся, и два одинаковых внутри одной цели — тоже: это решил автор. Гнёзда с одним
        именем не сливаются; дух, записанный у другой цели, не теряется. Чужие цели не тронуты."""
        goals = self.old()
        was = copy.deepcopy(goals)
        out = granted.join(self.cat, goals)
        self.assertEqual(goals, was)
        self.assertEqual([(g['id'], g['title'], g['group'], g.get('spiritCost')) for g in out if g['kind'] == 'skill'],
                         [('husk-2', self.husk, 'Навыки', 30), ('spark', 'Искра (Spark)', 'Навыки', None)])
        other = PART[:36] + '-2'            # имя гнезда — до 40 знаков
        self.assertEqual(self.gems(out), [('a1', 'husk-2', None), ('a2', 'husk-2', PART), ('b1', 'spark', None),
                                          ('c2', 'husk-2', other), ('c3', 'husk-2', other), ('c4', 'husk-2', None), ('c5', 'husk-2', None),
                                          ('c6', 'husk-2', None), ('c7', 'husk-2', 'attack'), ('c8', 'husk-2', 'attack')])
        self.assertEqual([(g['id'], g['for'], g['part']) for g in out if g['kind'] == 'gem'],
                         [('gem9-husk-2', 'husk-2', 'level'), ('gem12-husk-3', 'husk-2', 'level')])
        self.assertEqual({g['group'] for g in out}, {'Навыки'})
        self.assertEqual({g['id']: (g.get('need'), g.get('until')) for g in out if g['id'] in ('c3', 'c6', 'c7')},
                         {'c3': ('grim', None), 'c6': (None, 'grim'), 'c7': (None, None)})
        self.assertIs(granted.join(self.cat, out), out)                # второй раз соединять нечего
        plan = self.plan(out)
        self.assertEqual([(g['id'], g['need'], g['until'], g['given']['by']) for g in self.skills(plan)], [('husk-2', 'trial', 'grim', GRASP)])
        self.assertEqual(self.gems(plan['goals']), self.gems(out))
        # такие цели редактор записывает без замечаний
        found = []
        buildplan.check_goals(out, {'goals': out}, plan, self.cat, found)
        self.assertEqual(found, [])
        # в файле, правленном руками, гнездо бывает названо и числом: программа такое читает — не сливаются и они
        one, two = ([{'id': i, 'kind': 'skill', 'title': self.husk}, gem('s-' + i, name, i, part=3)] for i, name in (('a', GASP), ('b', CAST)))
        self.assertEqual(self.gems(granted.join(self.cat, one + two)), [('s-a', 'a', 3), ('s-b', 'a', '3-2')])

    def test_order_of_copies_does_not_matter(self):
        """Какая из целей записана раньше — от этого зависит только то, чья остаётся: камни при умении те же. Из двух одинаковых
        гнёзд остаётся гнездо оставшейся цели, где бы в списке она ни стояла. У одной цели камень I сменяется на II, а у другой оба
        стоят рядом — остаётся смена. Разные смены (другие камни или другой порядок) остаются обе. К чему другая цель ничего не
        добавляет, то не меняется."""
        one = [{'id': 'husk', 'kind': 'skill', 'title': self.husk}, gem('s1', ATTACK, 'husk')]
        two = [{'id': 'husk-2', 'kind': 'skill', 'title': self.husk}, gem('s2', ATTACK, 'husk-2', part='a'), gem('s3', ATTACK2, 'husk-2', part='a')]
        self.assertEqual(self.gems(granted.join(self.cat, one + two)), [('s2', 'husk', 'a'), ('s3', 'husk', 'a')])
        self.assertEqual(self.gems(granted.join(self.cat, two + one)), [('s2', 'husk-2', 'a'), ('s3', 'husk-2', 'a')])
        near = one + [gem('s9', ATTACK2, 'husk')]
        self.assertEqual(self.gems(granted.join(self.cat, near + two)), [('s2', 'husk', 'a'), ('s3', 'husk', 'a')])
        self.assertEqual(self.gems(granted.join(self.cat, two + near)), [('s2', 'husk-2', 'a'), ('s3', 'husk-2', 'a')])
        cross = [gem('x1', ATTACK, 'husk', part='a'), gem('x2', CAST, 'husk', part='a'), gem('x3', ATTACK2, 'husk', part='b'), gem('x4', CAST2, 'husk', part='b')]
        self.assertEqual(self.gems(granted.join(self.cat, two + one[:1] + cross)), [('s2', 'husk-2', 'a'), ('s3', 'husk-2', 'a'), ('x1', 'husk-2', 'a-2'),
                                                                                    ('x2', 'husk-2', 'a-2'), ('x3', 'husk-2', 'b'), ('x4', 'husk-2', 'b')])
        back = one[:1] + [gem('b1', ATTACK2, 'husk', part='a'), gem('b2', ATTACK, 'husk', part='a')]
        self.assertEqual(self.gems(granted.join(self.cat, two + back)), [('s2', 'husk-2', 'a'), ('s3', 'husk-2', 'a'), ('b1', 'husk-2', 'a-2'), ('b2', 'husk-2', 'a-2')])
        full = one + [gem('f1', ATTACK, 'husk', part='a'), gem('f2', ATTACK2, 'husk', part='a'), gem('f3', CAST, 'husk', part='a')]
        self.assertEqual(granted.join(self.cat, full + two), full)
        same = [{'id': 'husk-3', 'kind': 'skill', 'title': self.husk}, gem('s4', ATTACK, 'husk-3')]
        boss = {'id': 'boss-x', 'kind': 'boss', 'title': 'Босс', 'need': 'trial', 'grantedBy': 'husk-3'}
        self.assertEqual(self.gems(granted.join(self.cat, one + same)), [('s1', 'husk', None)])
        lament = {'kind': 'skill', 'title': gamedata.skill_title(self.cat, 'Requiem')}      # у другого умения такой же камень — не повтор
        more = [dict(lament, id='req'), gem('q1', ATTACK, 'req'), dict(lament, id='req-2'), gem('q2', CAST, 'req-2')]
        self.assertEqual(self.gems(granted.join(self.cat, one + same + more)), [('s1', 'husk', None), ('q1', 'req', None), ('q2', 'req', None)])
        third = [{'id': 'husk-4', 'kind': 'skill', 'title': self.husk}, gem('s5', CAST, 'husk-4'), {'id': 'husk-5', 'kind': 'skill', 'title': self.husk},
                 gem('s6', CAST, 'husk-5')]
        self.assertEqual(self.gems(granted.join(self.cat, one + third)), [('s1', 'husk', None), ('s5', 'husk', None)])
        self.assertEqual(self.gems(granted.join(self.cat, one + same, [boss])), [('s4', 'husk-3', None)])

    def test_the_goal_others_refer_to_stays(self):
        """На умение ссылаются: цель шага им отмечается (grantedBy), камень записан в файле маршрута (for). Такая цель остаётся,
        где бы ссылка ни лежала, и камни собираются при ней; ссылаются на две — остаются обе. Камень, на который ссылаются, не
        уходит как повтор. Ни одна ссылка не повисает."""
        boss = {'id': 'boss-x', 'kind': 'boss', 'title': 'Босс', 'need': 'trial', 'grantedBy': 'husk-3'}
        for goals, route in ((self.old() + [boss], ()), (self.old(), [boss]), (self.old(), [gem('r1', CAST2, 'husk-3')])):
            out = granted.join(self.cat, goals, route)
            self.assertEqual([g['id'] for g in out if g['kind'] == 'skill'], ['spark', 'husk-3'])
            self.assertEqual({g['for'] for g in out if g['kind'] == 'support'}, {'spark', 'husk-3'})
        out = granted.join(self.cat, self.old(), [boss, dict(boss, id='boss-y', grantedBy='husk')])
        self.assertEqual([g['id'] for g in out if g['kind'] == 'skill'], ['husk', 'spark', 'husk-3'])
        self.assertEqual([g for g in out if g.get('for') == 'husk-3'], [g for g in self.old() if g.get('for') == 'husk-3'])
        self.assertEqual([g['id'] for g in out if g.get('for') == 'husk'], ['a1', 'a2', 'a3', 'gem9-husk-2'])
        out = granted.join(self.cat, self.old(), [dict(boss, grantedBy='c1')])
        self.assertEqual([g['id'] for g in out if core.english_name(g['title']) == 'Last Gasp'], ['b1', 'c1', 'c6'])

    def test_only_gems_are_repeats(self):
        """Другие цели при умении (умение в его гнезде, свой ресурс) переходят к оставшейся со всем своим: они не гнёзда камней
        поддержки, группа у них своя, а при умении из гнезда стоят его камни."""
        inner = {'kind': 'skill', 'title': 'Искра (Spark)', 'group': 'Ауры'}
        goals = [{'id': 'a', 'kind': 'skill', 'title': self.husk, 'group': 'Навыки'}, dict(inner, id='c1', **{'for': 'a'}),
                 {'id': 'b', 'kind': 'skill', 'title': self.husk, 'group': 'Навыки'}, dict(inner, id='c2', **{'for': 'b'}), gem('s1', GASP, 'c2')]
        self.assertEqual(granted.join(self.cat, goals), goals[:2] + [dict(goals[3], **{'for': 'a'}), goals[4]])

    def test_other_skills_are_not_joined(self):
        """Соединяется только умение, которое дают одни уникальные: умение базы и камень умения, записанные дважды, — решение
        автора, список целей тот же самый. Цели с одним id и поля не того вида — испорченный план: их видит проверка плана."""
        for title in (self.drain, 'Искра (Spark)', 'Своё умение'):
            goals = [{'id': 'a', 'kind': 'skill', 'title': title}, gem('s1', GASP, 'a'), {'id': 'b', 'kind': 'skill', 'title': title}]
            self.assertIs(granted.join(self.cat, goals), goals)
        self.assertEqual([g['id'] for g in self.skills(self.plan([{'id': i, 'kind': 'skill', 'title': self.drain} for i in 'ab']), 'Mana Drain')],
                         ['a', 'b'])
        husk = {'kind': 'skill', 'title': self.husk}
        for goals in ([dict(husk, id='a'), dict(husk, id='a')], [husk, dict(husk, id='a')], [dict(husk, id=''), dict(husk, id='a')],
                      [dict(husk, id='a'), dict(husk, id='b'), {'id': 'b', 'kind': 'skill', 'title': self.drain}], 'цели', None):
            self.assertIs(granted.join(self.cat, goals), goals)
        two = [dict(husk, id='a'), gem('s1', GASP, 'a', part=['x']), dict(husk, id='b'), gem('s2', CAST, 'b', part={'x': 1})]
        for route in (None, 7, {'a': 1}, [None, 'a', {'grantedBy': ['b'], 'for': {}}]):
            self.assertEqual([(g['id'], g.get('for')) for g in granted.join(self.cat, two, route)], [('a', None), ('s1', 'a'), ('s2', 'a')])
        for build in (None, [], {'goals': 'цели'}, {'title': 'x'}):
            self.assertIs(granted.upgrade(self.cat, build, None), build)


class OneGoalServerTest(unittest.TestCase):
    """Тот же путь на сервере: план читается из файлов, редактор получает цели, записывает их, план читается снова."""

    def setUp(self):
        import server
        import test_treeplan
        self.cat = catalog_with_uniques()
        self.husk = gamedata.skill_title(self.cat, 'Raise Husk')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'Client.txt').write_text(test_treeplan.LOG, encoding='utf-8')
        (self.root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        self.server = server

    def start(self, goals, route=()):
        """Программа с планом из этих целей (в оружии — «Хватка несмертия»); goals — None: те же файлы, новый запуск."""
        if goals is not None:
            build = {'version': 3, 'title': 'Проба', 'stages': [{'id': 'all', 'name': 'Общий', 'attrs': [], 'stats': {'order': [], 'sum': ['life'], 'tie': []}}],
                     'goals': [{'id': 'w1', 'slot': 'weapon', 'title': GRASP, 'need': 'trial'}] + goals}
            (self.root / 'route.json').write_text(json.dumps({'id': 'r', 'steps': STEPS, 'goals': list(route)}, ensure_ascii=False), encoding='utf-8')
            (self.root / 'build.json').write_text(json.dumps(build, ensure_ascii=False, indent=2), encoding='utf-8')
        app = self.server.App(self.root / 'Client.txt', self.root / 'plan.json', self.root / 'runs', backup_dir=self.root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        self.assertEqual((app.plan_error, app.plan_problems), (None, []))
        return app

    def file(self):
        return [g for g in json.loads((self.root / 'build.json').read_text(encoding='utf-8'))['goals'] if g.get('kind')]

    def of(self, goals):
        """Цели «Поднятия оболочки» и её камней: [(id, при чём)]."""
        ids = {g['id'] for g in goals if g.get('kind') == 'skill' and g['title'] == self.husk}
        return [(g['id'], g.get('for')) for g in goals if g['id'] in ids or g.get('for') in ids]

    def rows(self, app):
        """Карточки умения на «Игре»: в ходу и «позже»."""
        v = app.view()
        ids = {'skill:' + g['id'] for g in app.plan['goals'] if g.get('kind') == 'skill' and g['title'] == self.husk}
        return [r['id'] for r in v['holders'] + [r for st in v['stash'] for r in st['rows']] if r['id'] in ids]

    def test_gem_added_in_the_editor(self):
        """Камень к умению, которого в файле нет: редактор пишет цель без шагов и пометок программы, и после проверки, записи и
        нового запуска она одна — в плане, в редакторе и на «Игре»."""
        app = self.start([])
        view = app.build_view()
        gid = next(k for k, r in view['granted'].items() if r['title'] == self.husk)
        self.assertTrue(view['granted'][gid]['auto'])
        self.assertEqual(self.of(view['goals']), [])
        goals = view['goals'] + [{'id': gid, 'kind': 'skill', 'title': self.husk}, gem('s1', GASP, gid)]
        got = {k: (r['auto'], r['by'], r['need']) for k, r in app.check_page({'goals': goals})['granted'].items() if r['title'] == self.husk}
        self.assertEqual(got, {gid: (False, GRASP, 'trial')})
        self.assertEqual(app.save_build({'goals': goals}), (True, []))
        self.assertEqual(self.file(), [{'id': gid, 'kind': 'skill', 'title': self.husk}, {'id': 's1', 'kind': 'support', 'title': GASP, 'for': gid}])
        for app in (app, self.start(None)):
            self.assertEqual(self.of(app.plan['goals']), [(gid, None), ('s1', gid)])
            self.assertEqual(self.of(app.build_view()['goals']), [(gid, None), ('s1', gid)])
            self.assertEqual(self.rows(app), ['skill:' + gid])

    def test_plan_with_old_copies(self):
        """План, в котором прежняя программа оставила две цели: в плане, в редакторе и на «Игре» она одна, со всеми камнями. Файл
        сам не переписывается; записал автор цели — и в файле она одна, и ссылка из маршрута цела. Маршрут ссылается на обе —
        остаются обе, и план записывается: и цели, и одно название."""
        old = [{'id': 'husk', 'kind': 'skill', 'title': self.husk}, gem('s1', GASP, 'husk'),
               {'id': 'husk-2', 'kind': 'skill', 'title': self.husk}, gem('s2', GASP, 'husk-2'), gem('s3', BRUTE, 'husk-2')]
        boss = {'id': 'boss-x', 'kind': 'boss', 'title': 'Босс', 'need': 'trial', 'grantedBy': 'husk-2'}
        both = [('husk', None), ('s1', 'husk'), ('husk-2', None), ('s2', 'husk-2'), ('s3', 'husk-2')]
        for route, want in (((), [('husk', None), ('s1', 'husk'), ('s3', 'husk')]),
                            ([boss], [('husk-2', None), ('s2', 'husk-2'), ('s3', 'husk-2')]),
                            ([boss, dict(boss, id='boss-y', grantedBy='husk')], both)):
            with self.subTest(route=len(route)):
                app = self.start(old, route)
                before = (self.root / 'build.json').read_bytes()
                view = app.build_view()
                self.assertEqual((self.of(app.plan['goals']), self.of(view['goals'])), (want, want))
                self.assertEqual(self.rows(app), ['skill:' + i for i, of in want if of is None])
                self.assertEqual((self.root / 'build.json').read_bytes(), before)
                self.assertEqual(app.save_build({'title': 'Проба 2'}), (True, []))
                self.assertEqual(self.of(self.file()), self.of(old))
                self.assertEqual(app.save_build({'goals': view['goals']}), (True, []))
                self.assertEqual(self.of(self.file()), want)
                self.assertEqual(self.of(self.start(None).plan['goals']), want)


if __name__ == '__main__':
    unittest.main()
