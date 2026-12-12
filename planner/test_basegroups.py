# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Группы баз из данных игры (gamedata.base_groups): цель-предмет называет не одну базу, а любую базу класса
(«Скипетры (Sceptre)») или любую базу класса одного рода («Шлемы · Энергощит (…)»). Группы даёт игра — ни
одной не заводит автор; по ним узнаётся надетый и скопированный предмет, берутся рисунок, образец для фильтра и база
для крафта, название показывается на языке страницы. Запуск: python -m unittest planner.test_basegroups"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildplan  # noqa: E402
import core  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import slotwear  # noqa: E402

SCEPTRES = 'Скипетры (Sceptre)'
CREST = 'Гербовые щиты (CrestShield)'      # игра 1.0: гербовые щиты — свой класс, у его баз один род (str_int_armour)
STEPS = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
         {'id': 'after', 'zone': 'G1_4', 'name': 'После вознесения'}]


def item(base_en, ru, cls, tags):
    """Предмет, каким его делает itemcopy.identify: база на языке клиента и по-английски, класс и метки по данным игры."""
    return {'name': ru, 'base': ru, 'base_en': base_en, 'cls_id': cls, 'cls': cls, 'tags': list(tags), 'mods': [],
            'rarity': 'Magic', 'ilvl': 10}


class BaseGroupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
        if not cls.cat or not cls.cat.get('bases') or not cls.cat.get('stats'):
            raise unittest.SkipTest('каталог данных игры не собран')

    def plan(self, title='Скипетры (Sceptre)'):
        raw = {'title': 'проба', 'steps': STEPS, 'slots': [
            {'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Wand']}]},
            {'id': 'offhand', 'name': 'Вторая рука', 'wear': [
                {'classes': ['Sceptre']}, {'from': 'after', 'classes': ['CrestShield'], 'kind': 'str_int_armour'}]}],
            'goals': [{'id': 'off-sc', 'slot': 'offhand', 'title': title, 'need': 'trial'},
                      {'id': 'off-sh', 'slot': 'offhand', 'title': CREST, 'use': 'after', 'need': 'after'},
                      {'id': 'w-any', 'slot': 'weapon', 'title': 'любое', 'any': True, 'need': 'start'}]}
        return raw

    def test_groups_come_from_the_game(self):
        g = gamedata.base_groups(self.cat)
        rows = g['rows']
        # любая база класса — у каждого класса, где есть базы; название — слово клиента и класс, как его пишут фильтры
        found = lambda cls: [r for r in buildplan.class_bases(self.cat)[cls] if not r.get('made')]     # noqa: E731
        self.assertEqual(rows['Sceptre'], [{'name': SCEPTRES, 'spec': 'Sceptre', 'n': len(found('Sceptre'))}])
        self.assertEqual([r['name'] for r in rows['Focus']], ['Фокусы (Focus)'])          # один род — группа рода не нужна
        # у доспехов — ещё по группе на род, в порядке баз защиты этапа
        self.assertEqual([r['spec'] for r in rows['Helmet']],
                         ['Helmet', 'Helmet str_armour', 'Helmet dex_armour', 'Helmet int_armour', 'Helmet str_dex_armour',
                          'Helmet str_int_armour', 'Helmet dex_int_armour'])
        self.assertEqual(len(rows['Body Armour']), 7)
        # щиты 1.0 — три класса, у баз каждого один род (таблицы игры 1.0.0.2: род базы — класс): только группа класса
        self.assertEqual([[r['name'] for r in rows[c]] for c in ('TowerShield', 'Targe', 'CrestShield')],
                         [['Ростовые щиты (TowerShield)'], ['Тарджеты (Targe)'], [CREST]])
        # названия не повторяются и читаются обратно в своё описание базы
        names = [r['name'] for rs in rows.values() for r in rs]
        self.assertEqual(len(names), len(set(names)))
        for rs in rows.values():
            for r in rs:
                self.assertEqual(gamedata.group_spec(self.cat, r['name']), r['spec'], r['name'])
                self.assertGreater(r['n'], 0)

    def test_which_bases_a_group_means(self):
        exact, recs = gamedata.named_bases(self.cat, SCEPTRES, ['Sceptre', 'CrestShield'])
        self.assertFalse(exact)
        self.assertEqual({b['name'] for b in recs}, {gamedata.english(r['name']) for r in buildplan.class_bases(self.cat)['Sceptre']})
        # группа класса гербовых щитов — те же базы, что называет общее название «Гербовый щит (Crest Shield)», но по
        # данным игры
        crest = {b['name'] for b in gamedata.named_bases(self.cat, CREST, ['CrestShield'])[1]}
        self.assertTrue(crest and all('Crest Shield' in n for n in crest))
        self.assertEqual(crest, {b['name'] for b in gamedata.named_bases(self.cat, 'Гербовый щит (Crest Shield)', ['CrestShield'])[1]})
        # группа класса, которого слот не носит, — пусто; база осталась базой, общее название — общим
        self.assertEqual(gamedata.named_bases(self.cat, SCEPTRES, ['CrestShield']), (False, []))
        self.assertEqual(gamedata.named_bases(self.cat, 'Гремящий скипетр (Rattling Sceptre)')[0], True)
        self.assertIsNone(gamedata.group_spec(self.cat, 'Гербовый щит (Crest Shield)'))
        self.assertIsNone(gamedata.group_spec(self.cat, 'любой'))
        # «Перчатки (Gloves)» — группа всех перчаток (класс игры — Gloves), а не только тех, в чьём названии есть слово
        # «перчатки»; варианты,
        # которые делают из базы (runeforged), — не находки
        gloves = {b['name'] for b in gamedata.named_bases(self.cat, 'Перчатки (Gloves)', ['Gloves'])[1]}
        self.assertEqual(gloves, {gamedata.english(r['name']) for r in buildplan.class_bases(self.cat)['Gloves'] if not r.get('made')})
        self.assertGreater(len(gloves), len(gamedata.named_bases(self.cat, 'Перчатки', ['Gloves'])[1]))

    def test_plan_reads_a_group_goal(self):
        raw = gamedata.with_facts(self.cat, self.plan())
        by = {g['id']: g for g in raw['goals']}
        self.assertEqual((by['off-sc'].get('spec'), by['off-sh'].get('spec')), ('Sceptre', 'CrestShield'))
        self.assertIsNone(by['w-any'].get('spec'))
        # рисунок — базы группы, что падает к шагу цели; уровня зоны «падает с» у группы нет
        icons = {b.get('icon') for b in gamedata.group_bases(self.cat, 'Sceptre')}
        self.assertIn(by['off-sc'].get('icon'), icons)
        self.assertNotIn('opens', by['off-sc'])
        # образец для проверки фильтра — база группы, что падает в зоне такого уровня (у самой первой зоны — своя)
        known, low = gamedata.ground_base(self.cat, by['off-sc'], ['Sceptre'], 1)
        known, mid = gamedata.ground_base(self.cat, by['off-sc'], ['Sceptre'], 30)
        self.assertTrue(known and low and mid and low['class'] == mid['class'] == 'Sceptre')
        self.assertLessEqual(low['level'], 1)
        self.assertGreater(mid['level'], low['level'])
        # переименовали в базу — поле группы уходит
        again = gamedata.with_facts(self.cat, self.plan('Гремящий скипетр (Rattling Sceptre)'))
        self.assertNotIn('spec', {g['id']: g for g in again['goals']}['off-sc'])
        plan, problems = core.norm_plan(raw, self.cat)
        self.assertEqual(problems, [])

    def test_worn_and_copied_items_answer_the_group(self):
        stoic = item('Stoic Sceptre', 'Скипетр стоика', 'Sceptre', ['sceptre', 'onehand'])
        goal = {'title': SCEPTRES, 'spec': 'Sceptre'}
        self.assertTrue(slotwear.fits(goal, stoic))
        self.assertTrue(slotwear.fits(goal, dict(stoic, base='Stoic Sceptre')))           # клиент на английском
        self.assertFalse(slotwear.fits(goal, item('Twig Focus', 'Фокус из прутьев', 'Focus', ['int_armour'])))
        # группа рода: класс и род — по данным игры; слово в названии ничего не решает
        es = {'title': 'Перчатки · Энергощит (Gloves · Energy Shield)', 'spec': 'Gloves int_armour'}
        self.assertTrue(slotwear.fits(es, item('Torn Gloves', 'Рваные перчатки', 'Gloves', ['int_armour', 'armour'])))
        self.assertFalse(slotwear.fits(es, item('Rope Cuffs', 'Перчатки из верёвки', 'Gloves', ['str_int_armour', 'armour'])))
        # надетый скипетр закрывает цель-группу на странице «Игра», копия называет её в строке слота
        plan, _ = core.norm_plan(gamedata.with_facts(self.cat, self.plan()), self.cat)
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100 + 60 * i, 'code': s['zone'], 'level': i + 1, 'name': s['zone'], 'seed': 1}
                      for i, s in enumerate(STEPS[:2])]
        off = lambda v: next(r for r in v['holders'] if r.get('slot') == 'offhand')      # noqa: E731
        v = core.derive(plan, run, 400)
        self.assertIsNone(off(v)['base'].get('have'))
        run.worn = {'offhand/': {'item': stoic, 'at': 300}}
        v = core.derive(plan, run, 400)
        self.assertEqual(off(v)['base']['have']['id'], 'off-sc')
        row = next(r for r in itemcopy.compare(plan, v, stoic)['rows'] if r['slot'] == 'offhand')
        self.assertTrue(row['base']['byName'])
        self.assertEqual(row['base']['to'], 'off-sc')

    def test_skill_of_a_base_comes_with_the_worn_item(self):
        # «Приспешник скелет-воин» даёт только «Гремящий скипетр»: цель второй руки — группа «Скипетры», и умение есть у
        # героя, пока надет скипетр такой базы, а не любой
        raw = self.plan()
        raw['goals'].append({'id': 'sk', 'kind': 'skill', 'title': 'Приспешник скелет-воин (Skeletal Warrior)', 'need': 'trial'})
        raw = gamedata.with_facts(self.cat, raw)
        sk = next(g for g in raw['goals'] if g['id'] == 'sk')
        self.assertIn('Rattling Sceptre', sk['grantBases'])
        self.assertNotIn('Stoic Sceptre', sk['grantBases'])
        plan, _ = core.norm_plan(raw, self.cat)
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100 + 60 * i, 'code': s['zone'], 'level': i + 1, 'name': s['zone'], 'seed': 1}
                      for i, s in enumerate(STEPS[:2])]
        wand = item('Withered Wand', 'Увядший жезл', 'Wand', ['wand', 'onehand'])

        def skill(off):
            run.worn = {'weapon/': {'item': wand, 'at': 200}, 'offhand/': {'item': off, 'at': 300}}
            v = core.derive(plan, run, 400)
            card = next(c for c in v['cards'] if any(g['id'] == 'sk' for g in c.get('goals') or ()))
            return next(g for g in card['goals'] if g['id'] == 'sk')['urgency']
        self.assertEqual(skill(item('Rattling Sceptre', 'Гремящий скипетр', 'Sceptre', ['sceptre', 'onehand'])), 'done')
        self.assertNotEqual(skill(item('Stoic Sceptre', 'Скипетр стоика', 'Sceptre', ['sceptre', 'onehand'])), 'done')

    def test_craft_names_any_base_of_the_group(self):
        at = {'slots': [{'id': 'offhand', 'specs': ['CrestShield str_int_armour']}]}
        goals = [{'id': 'off-sh', 'slot': 'offhand', 'title': CREST}]
        (cls, kind, bases, family), = craftplan._period(self.cat, at, 'offhand', ['off-sh'], goals)
        # группа класса рода не называет: у гербовых щитов 1.0 он один — у всех баз группы
        self.assertEqual((cls, kind, family), ('CrestShield', None, None))
        self.assertTrue(bases and all('str_int_armour' in b['tags'] for b in bases))

    def test_group_name_on_every_page_language(self):
        de = i18n.Names('de', self.cat)
        self.assertEqual(de.game('Body Armour · Armour / Energy Shield'),
                         '%s · %s / %s (Body Armour · Armour / Energy Shield)' % (
                             herostats_word(self.cat, 'Body Armour', 'de'), stat_word(self.cat, 'armour', 'de'),
                             stat_word(self.cat, 'es', 'de')))
        self.assertEqual(de.game('CrestShield'), '%s (CrestShield)' % herostats_word(self.cat, 'CrestShield', 'de'))
        self.assertEqual(de.game('Sceptre'), '%s (Sceptre)' % herostats_word(self.cat, 'Sceptre', 'de'))
        self.assertEqual(i18n.Names('en', self.cat).game('Sceptre'), 'Sceptre')
        # страница «Билд» получает группы вместе с базами по классам
        got = buildplan.describe_goals(self.cat, {'steps': STEPS}, {'goals': [], 'slots': []})
        self.assertEqual(got['classGroups']['Sceptre'][0]['name'], SCEPTRES)


def herostats_word(cat, cls, lang):
    import herostats
    return herostats.class_word(cat, cls, lang)


def stat_word(cat, sid, lang):
    return cat['lang'][lang]['statNames'][sid][1]


if __name__ == '__main__':
    unittest.main()
