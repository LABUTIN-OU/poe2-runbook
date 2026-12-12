# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Умение, которое даёт только предмет («Приспешник скелет-воин» у восьми скипетров): в плане его ставят как любое
умение, а на «Игре» оно есть, пока надет предмет, который его даёт, — отметок рукой нет, уровень от предмета, камни
поддержки в нём при снятом предмете снова не вставлены; умение надетого предмета, которого нет в плане, всё равно
видно; проверка плана говорит, где умения по плану не будет. Запуск: python -m unittest planner.test_itemskills"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildcheck  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import itemcopy  # noqa: E402

SW = 'Приспешник скелет-воин (Skeletal Warrior)'
STEPS = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
         {'id': 'grim', 'zone': 'G1_3', 'name': 'Заросли'}, {'id': 'after', 'zone': 'G1_4', 'name': 'После вознесения'}]
RATTLING = ('Класс предмета: Скипетры\nРедкость: Обычный\nГремящий скипетр\n--------\nДух: 100\n--------\n'
            'Требуется: Уровень 1\n--------\nУровень предмета: 14\n--------\nДарует умение: Приспешник скелет-воин 9 уровня\n')
STOIC = ('Класс предмета: Скипетры\nРедкость: Обычный\nСкипетр стоика\n--------\nДух: 100\n--------\n'
         'Требуется: Уровень 6\n--------\nУровень предмета: 14\n')
WAND = 'Класс предмета: Жезлы\nРедкость: Обычный\nУвядший жезл\n--------\nТребуется: Уровень 1\n--------\nУровень предмета: 3\n'


class ItemSkillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
        if not cls.cat or not cls.cat.get('bases') or not cls.cat.get('gems'):
            raise unittest.SkipTest('каталог данных игры не собран')

    def item(self, text):
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def plan(self, offhand='Гремящий скипетр (Rattling Sceptre)', extra=()):
        raw = {'title': 'проба', 'steps': STEPS, 'slots': [
            {'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Wand']}]},
            {'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': ['Sceptre']}]}],
            'goals': [{'id': 'w', 'slot': 'weapon', 'title': 'Увядший жезл (Withered Wand)', 'need': 'start'},
                      {'id': 'off', 'slot': 'offhand', 'title': offhand, 'need': 'trial'},
                      {'id': 'sk', 'kind': 'skill', 'title': SW, 'gemFrom': 1, 'need': 'trial'},
                      {'id': 'sup', 'kind': 'support', 'title': 'Последний вздох (Last Gasp)', 'for': 'sk', 'need': 'trial'}]
            + list(extra)}
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, raw), self.cat)
        self.assertEqual(problems, [])
        return plan

    def view(self, plan, zones=2, worn=None, marks=()):
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100 + 100 * i, 'code': s['zone'], 'level': i + 1, 'name': s['zone'], 'seed': 1}
                      for i, s in enumerate(STEPS[:zones])]
        run.worn = worn or {}
        run.marks = [{'goal': g, 'status': st, 'ts': ts} for g, st, ts in marks]
        return core.derive(plan, run, 1000)

    def goal(self, v, gid):
        for c in v['cards']:
            for g in c.get('goals') or ():
                if g['id'] == gid:
                    return g
        for r in v['holders']:
            for lad in [r.get('base') or {}] + (r.get('parts') or []):
                for k in ('have', 'next', 'later', 'bag'):
                    if (lad.get(k) or {}).get('id') == gid:
                        return lad[k]
        return None

    def test_item_text_names_its_skill_and_level(self):
        self.assertEqual(self.item(RATTLING)['grants'], [{'skill': 'Skeletal Warrior', 'title': SW, 'level': 9}])
        en = RATTLING.replace('Класс предмета: Скипетры', 'Item Class: Sceptres').replace('Редкость: Обычный', 'Rarity: Normal') \
            .replace('Гремящий скипетр', 'Rattling Sceptre').replace('Дух: 100', 'Spirit: 100').replace('Требуется: Уровень 1', 'Requires: Level 1') \
            .replace('Уровень предмета: 14', 'Item Level: 14').replace('Дарует умение: Приспешник скелет-воин 9 уровня', 'Grants Skill: Level 9 Skeletal Warrior')
        self.assertEqual(self.item(en)['grants'], [{'skill': 'Skeletal Warrior', 'title': SW, 'level': 9}])
        # строки нет — что даёт сама база, без уровня
        self.assertEqual([g['skill'] for g in self.item(WAND)['grants']], ['Chaos Bolt'])

    def test_plan_marks_a_skill_only_an_item_gives(self):
        plan = self.plan()
        sk = next(g for g in plan['goals'] if g['id'] == 'sk')
        self.assertTrue(sk['fromItem'])
        self.assertNotIn('gemFrom', sk)                     # уровень — от предмета: стартового уровня камня нет
        # скипетров, что дают умение сами: в 1.0 — 7 (было 8: Pious Sceptre стал Chronal Sceptre с Transience — таблицы
        # игры 1.0.0.2, work/dat/reports/items-1.0.md)
        self.assertEqual(len(sk['grantTitles']), 7)
        self.assertEqual(sk['grantTitles'][0], 'Гремящий скипетр (Rattling Sceptre)')
        # умение с камнем — не такое
        raw = gamedata.with_facts(self.cat, {'steps': STEPS, 'goals': [{'id': 'x', 'kind': 'skill', 'title': 'Искра (Spark)'}]})
        self.assertNotIn('fromItem', raw['goals'][0])

    def test_skill_comes_and_goes_with_the_item(self):
        plan = self.plan()
        rat, stoic = self.item(RATTLING), self.item(STOIC)
        # предмета нет — умения нет, срок горит; отметка рукой ничего не значит
        g = self.goal(self.view(plan, zones=3, marks=[('sk', 2, 150)]), 'sk')
        self.assertEqual((g['urgency'], g['locked']), ('overdue', True))
        self.assertIn('Гремящий скипетр', g['fact'])
        # надели — умение есть, уровень от предмета, слот назван
        g = self.goal(self.view(plan, zones=3, worn={'offhand/': {'item': rat, 'at': 200}}), 'sk')
        self.assertEqual((g['urgency'], g['locked'], g['itemLevel'], g['itemSlot']), ('done', True, 9, 'Вторая рука'))
        # надели скипетр, который его не даёт, — снова опаздываю
        g = self.goal(self.view(plan, zones=3, worn={'offhand/': {'item': stoic, 'at': 300}}), 'sk')
        self.assertEqual(g['urgency'], 'overdue')

    def test_supports_fall_out_with_the_item(self):
        plan = self.plan()
        rat = self.item(RATTLING)
        # вставлен, когда скипетр уже был надет, — стоит
        g = self.goal(self.view(plan, worn={'offhand/': {'item': rat, 'at': 200}}, marks=[('sup', 2, 250)]), 'sup')
        self.assertEqual(g['urgency'], 'done')
        # скипетр надели заново после того — камень снова не вставлен, как любой камень, которого нет (без «рюкзака»)
        g = self.goal(self.view(plan, worn={'offhand/': {'item': rat, 'at': 300}}, marks=[('sup', 2, 250)]), 'sup')
        self.assertNotEqual(g['urgency'], 'done')
        self.assertNotIn('dropped', g)
        self.assertFalse(g['noSkill'])
        # скипетра нет — вставить некуда
        g = self.goal(self.view(plan, marks=[('sup', 2, 250)]), 'sup')
        self.assertTrue(g['noSkill'] and g['locked'])
        self.assertIn('нет умения', g['fact'] or '')

    def test_level_of_the_skill_is_the_items(self):
        rung = {'id': 'gem10-sk', 'kind': 'gem', 'part': 'level', 'title': '10', 'for': 'sk', 'need': 'trial'}
        plan = self.plan(extra=[rung])
        rat = self.item(RATTLING)
        self.assertNotEqual(self.goal(self.view(plan, worn={'offhand/': {'item': rat, 'at': 200}}, marks=[('gem10-sk', 2, 250)]),
                                      'gem10-sk')['urgency'], 'done')
        high = dict(rat, grants=[dict(rat['grants'][0], level=12)])
        g = self.goal(self.view(plan, worn={'offhand/': {'item': high, 'at': 200}}), 'gem10-sk')
        self.assertEqual((g['urgency'], g['locked']), ('done', True))

    def test_skill_of_a_worn_item_not_in_the_plan_is_shown(self):
        plan = self.plan()
        wand = dict(self.item(WAND), grants=[{'skill': 'Chaos Bolt', 'title': 'Снаряд хаоса (Chaos Bolt)', 'level': 3}])
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100, 'code': 'G1_1', 'level': 1, 'name': 'G1_1', 'seed': 1}]
        run.worn = {'weapon/': {'item': wand, 'at': 200}}
        run.sockets = [{'ts': 150, 'skill': 'Chaos Bolt', 'support': 'Стремительность I (Swiftness I)'},
                       {'ts': 250, 'skill': 'Chaos Bolt', 'support': 'Последний вздох (Last Gasp)'}]
        v = core.derive(plan, run, 1000)
        self.assertEqual(v['itemSkills'], [{'skill': 'Chaos Bolt', 'title': 'Снаряд хаоса (Chaos Bolt)', 'level': 3, 'slot': 'weapon',
                                            'slotName': 'Оружие', 'supports': ['Последний вздох (Last Gasp)']}])
        # умение плана сюда не идёт
        run.worn['offhand/'] = {'item': self.item(RATTLING), 'at': 200}
        self.assertEqual([x['skill'] for x in core.derive(plan, run, 1000)['itemSkills']], ['Chaos Bolt'])

    def test_plan_check_says_where_the_item_is_missing(self):
        find = lambda plan: [(f['level'], f['text']) for f in buildcheck.item_skill_findings(self.cat, plan)]   # noqa: E731
        self.assertEqual(find(self.plan()), [])
        # любой скипетр к сроку умения — может дать, может нет: план неточен — надо править, с базами, которые дают
        got = buildcheck.item_skill_findings(self.cat, self.plan('Скипетры (Sceptre)'))
        self.assertEqual([f['level'] for f in got], ['bad'])
        self.assertIn('Гремящий скипетр', got[0]['detail'])
        self.assertIn('«Испытание»', got[0]['text'])
        # скипетр, который умения не даёт, — надо править
        self.assertEqual([lv for lv, _ in find(self.plan('Скипетр стоика (Stoic Sceptre)'))], ['bad'])


if __name__ == '__main__':
    unittest.main()
