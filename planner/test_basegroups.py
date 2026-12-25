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
import basepick  # noqa: E402
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import core  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import slotstats  # noqa: E402
import slotwear  # noqa: E402

SCEPTRES = 'Скипетры (Sceptre)'
CREST = 'Гербовые щиты (Crest Shield)'     # игра 1.0: гербовые щиты — свой класс, у его баз один род (str_int_armour)
CREST_CODE = 'Гербовые щиты (CrestShield)'  # так группу писала программа до 1.0.1.3 — кодом игры; в файле плана она так и стоит
STEPS = [{'id': 'start', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'trial', 'zone': 'G1_2', 'name': 'Испытание'},
         {'id': 'after', 'zone': 'G1_4', 'name': 'После вознесения'}]


def item(base_en, ru, cls, tags):
    """Предмет, каким его делает itemcopy.identify: база на языке клиента и по-английски, класс и метки по данным игры."""
    return {'name': ru, 'base': ru, 'base_en': base_en, 'cls_id': cls, 'cls': cls, 'tags': list(tags), 'mods': [],
            'rarity': 'Magic', 'ilvl': 10}


def catalog():
    cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
    if not cat or not cat.get('bases') or not cat.get('stats'):
        raise unittest.SkipTest('каталог данных игры не собран')
    return cat


def found(cat, cls):
    """Базы класса, которые найдёт игрок, — по списку названий редактора: не сделанные рунами и не те, каких в игре не получить."""
    return {gamedata.english(r['name']) or r['name'] for r in buildplan.class_bases(cat)[cls] if not r.get('made') and not r.get('gone')}


class BaseGroupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = catalog()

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
        self.assertEqual(rows['Sceptre'], [{'name': SCEPTRES, 'spec': 'Sceptre', 'n': len(found(self.cat, 'Sceptre'))}])
        self.assertEqual([r['name'] for r in rows['Focus']], ['Фокусы (Focus)'])          # один род — группа рода не нужна
        # у доспехов — ещё по группе на род, в порядке баз защиты этапа
        self.assertEqual([r['spec'] for r in rows['Helmet']],
                         ['Helmet', 'Helmet str_armour', 'Helmet dex_armour', 'Helmet int_armour', 'Helmet str_dex_armour',
                          'Helmet str_int_armour', 'Helmet dex_int_armour'])
        self.assertEqual(len(rows['Body Armour']), 7)
        # щиты 1.0 — три класса, у баз каждого один род (таблицы игры 1.0.0.2: род базы — класс): только группа класса
        self.assertEqual([[r['name'] for r in rows[c]] for c in ('TowerShield', 'Targe', 'CrestShield')],
                         [['Ростовые щиты (Tower Shield)'], ['Тарджеты (Targe)'], [CREST]])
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
        self.assertEqual({b['name'] for b in recs}, found(self.cat, 'Sceptre'))
        # группа класса гербовых щитов — словом клиента или кодом игры — и общее название «Гербовый щит (Crest Shield)»: одни и те же базы
        crest = {b['name'] for b in gamedata.named_bases(self.cat, CREST, ['CrestShield'])[1]}
        self.assertTrue(crest and all('Crest Shield' in n for n in crest))
        for title in (CREST_CODE, 'Гербовый щит (Crest Shield)'):
            self.assertEqual(crest, {b['name'] for b in gamedata.named_bases(self.cat, title, ['CrestShield'])[1]}, title)
        # группа класса, которого слот не носит, — пусто; база осталась базой, общее название — общим
        self.assertEqual(gamedata.named_bases(self.cat, SCEPTRES, ['CrestShield']), (False, []))
        self.assertEqual(gamedata.named_bases(self.cat, 'Гремящий скипетр (Rattling Sceptre)')[0], True)
        self.assertEqual({t: gamedata.group_spec(self.cat, t) for t in (CREST, CREST_CODE, 'Гербовый щит (Crest Shield)')},
                         dict.fromkeys((CREST, CREST_CODE, 'Гербовый щит (Crest Shield)'), 'CrestShield'))
        self.assertIsNone(gamedata.group_spec(self.cat, 'любой'))
        # «Перчатки (Gloves)» — группа всех перчаток (класс игры — Gloves), а не только тех, в чьём названии есть слово
        # «перчатки»; варианты,
        # которые делают из базы (runeforged), — не находки
        gloves = {b['name'] for b in gamedata.named_bases(self.cat, 'Перчатки (Gloves)', ['Gloves'])[1]}
        self.assertEqual(gloves, found(self.cat, 'Gloves'))
        self.assertGreater(len(gloves), sum('перчатки' in self.cat['lang']['ru']['bases'].get(n, '').lower() for n in gloves))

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
        self.assertEqual(de.game('Crest Shield'), '%s (Crest Shield)' % herostats_word(self.cat, 'CrestShield', 'de'))
        self.assertEqual(de.game('Sceptre'), '%s (Sceptre)' % herostats_word(self.cat, 'Sceptre', 'de'))
        self.assertEqual(i18n.Names('en', self.cat).game('Sceptre'), 'Sceptre')
        # страница «Билд» получает группы вместе с базами по классам
        got = buildplan.describe_goals(self.cat, {'steps': STEPS}, {'goals': [], 'slots': []})
        self.assertEqual(got['classGroups']['Sceptre'][0]['name'], SCEPTRES)


class OutOfTheGameTest(unittest.TestCase):
    """База, которой в игре не получить (признак d каталога: убрана к 1.0, не вышла, только у уникального предмета). Программа её
    узнаёт — в плане и в руках, — но не предлагает и по ней не судит. Было не так: список названий редактора предлагал такие
    наравне с падающими («падает с уровня зоны …»), а проверка фильтра брала их образцом: цель «Сапоги (Boots)» в зоне 53 —
    «скрыт», хотя сапоги, что там падают, фильтр показывает."""
    TEXT = 'Не получить: эта база не падает ни на одном шаге маршрута'

    @classmethod
    def setUpClass(cls):
        cls.cat = catalog()
        cls.gone = [b for b in cls.cat['bases'].values() if not basepick.real(b)]
        if not cls.gone:
            raise unittest.SkipTest('каталог без признаков «падает»')
        cls.rows = [r for rs in gamedata.base_groups(cls.cat)['rows'].values() for r in rs]

    def without(self):
        """Тот же каталог, где таких баз нет вовсе: всё, что программа предлагает и считает, с ним должно быть тем же."""
        cat = {k: v for k, v in self.cat.items() if not k.startswith('_')}
        return dict(cat, bases={k: b for k, b in cat['bases'].items() if basepick.real(b)})

    def goal(self, title, cls, **more):
        """Цель-предмет с этим названием, какой её отдаёт справка игры, и замечания проверки плана о ней."""
        raw = gamedata.with_facts(self.cat, {
            'title': 'проба', 'steps': STEPS, 'slots': [{'id': 's', 'name': 'Место', 'classes': [cls]}],
            'goals': [dict({'id': 'g', 'slot': 's', 'title': title}, **more)]})
        return next(g for g in raw['goals'] if g['id'] == 'g'), [
            (f['level'], f['tab'], f['what'], f['where']) for f in buildcheck.game_findings(self.cat, raw) if f['text'] == self.TEXT]

    def test_the_list_marks_them(self):
        names = {b['name'] for b in self.gone}
        rows = [r for rs in buildplan.class_bases(self.cat).values() for r in rs]
        gone = {gamedata.english(r['name']) or r['name'] for r in rows if r.get('gone')}
        self.assertGreater(len(gone), 100)
        self.assertLessEqual(gone, names)
        # остальные строки — те же, что у каталога, где таких баз нет
        self.assertEqual([r for r in rows if not r.get('gone')],
                         [r for rs in buildplan.class_bases(self.without()).values() for r in rs])

    def test_a_class_that_is_not_out_yet(self):
        """Класс, у которого не получить ни одной базы, — группа с пометкой gone: из плана её узнают, но не предлагают."""
        real = {(b['class'], kind) for b in self.cat['bases'].values() if basepick.real(b) and not basepick.made(b)
                for kind in (None, *(b.get('tags') or ()))}
        self.assertEqual({r['spec'] for r in self.rows if r.get('gone')},
                         {r['spec'] for r in self.rows if gamedata.spec_parts(r['spec']) not in real})
        self.assertGreater(sum(not r.get('gone') for r in self.rows), 40)
        for r in self.rows:
            if r.get('gone'):
                self.assertEqual(gamedata.group_spec(self.cat, r['name']), r['spec'])
                title, cls = r['name'], gamedata.spec_parts(r['spec'])[0]
                self.assertEqual(self.goal(title, cls, need='after')[1], [('bad', 'items', title, 'не позже «После вознесения»')])

    def test_the_sample_for_the_filter_is_a_base_a_player_finds(self):
        """Образец для проверки фильтра — у каждой группы и у общих названий, на каждом уровне зон: из баз, которые здесь уже есть,
        — та, что падает просто так, а не та, какую дают только особым путём («Амулет предвестия»), хоть та и старше."""
        some = [{'name': 'a', 'level': 5, 'drop': 'n'}, {'name': 'b', 'level': 9, 'drop': 'r'}, {'name': 'c', 'level': 3}, {'name': 'd', 'level': 7, 'drop': 'n'}]
        self.assertEqual([(gamedata.base_at(some, n) or {}).get('name') for n in (2, 4, 6, 9, None)], [None, 'c', 'a', 'd', 'a'])
        easy = lambda b, recs: self.assertEqual(basepick.rank(b), min(map(basepick.rank, recs)), (b['name'], b.get('drop')))  # noqa: E731
        lots = [(r['name'], gamedata.spec_parts(r['spec'])[0]) for r in self.rows if not r.get('gone')]
        lots += [('Ростовой щит (Tower Shield)', 'TowerShield'), ('Гербовый щит (Crest Shield)', 'CrestShield'), ('скипетр', 'Sceptre')]
        seen = 0
        for title, cls in lots:
            recs = gamedata.named_bases(self.cat, title, [cls])[1]
            easy(gamedata.base_at(recs), recs)
            for level in range(1, 86):
                known, b = gamedata.ground_base(self.cat, {'id': 'g', 'slot': 's', 'title': title}, [cls], level)
                self.assertTrue(known, title)
                if b is not None:
                    self.assertTrue(basepick.real(b) and not basepick.made(b), (title, level, b['name'], b.get('drop')))
                    easy(b, [x for x in recs if (x.get('level') or 1) <= level])
                    seen += 1
        self.assertGreater(seen, 3000)

    def test_a_goal_that_names_one(self):
        """Такая база уже стоит в плане: предмет цель узнаёт, но уровня зоны ей не обещают, фильтр по ней не судят, а проверка
        плана говорит, что её не получить, — и тогда, когда шага у цели нет."""
        b = next(b for b in self.gone if b['class'] == 'Boots' and (b.get('level') or 1) > 30 and not basepick.made(b)
                 and b['name'] in self.cat['lang']['ru']['bases'] and len(basepick.rows(self.cat, b['name'])) == 1)
        title = gamedata.base_title(self.cat, b['name'])
        g, said = self.goal(title, 'Boots', need='after', opens=40)
        self.assertEqual((g.get('gone'), 'opens' in g), (True, False))
        self.assertEqual(said, [('bad', 'items', title, 'не позже «После вознесения»')])
        self.assertEqual(self.goal(title, 'Boots')[1], [('bad', 'items', title, None)])
        self.assertTrue(slotwear.fits(g, item(b['name'], b['name'], 'Boots', b['tags'])))
        self.assertEqual(gamedata.ground_base(self.cat, g, ['Boots'], 80), (True, None))
        # база, что падает, группа и общее название, где такие есть, и название не из игры — без пометки
        for title, cls in (('Гремящий скипетр (Rattling Sceptre)', 'Sceptre'), (SCEPTRES, 'Sceptre'), ('Сапоги (Boots)', 'Boots'), ('любые', 'Boots')):
            g, said = self.goal(title, cls, need='after')
            self.assertEqual(('gone' in g, said), (False, []), title)

    def test_a_unique_is_not_judged_by_its_base(self):
        """Уникальный предмет падает и тогда, когда его база только у него: замечания нет, а образец для фильтра — эта база."""
        recs = lambda u: [b for n in u.get('bases') or () for _i, b in basepick.rows(self.cat, n)]             # noqa: E731
        en, u = next((en, u) for en, u in self.cat['uniques'].items() if recs(u) and u['class'] == recs(u)[0]['class']
                     and not any(basepick.real(b) for b in recs(u)))
        g, said = self.goal(gamedata.unique_title(self.cat, en), u['class'], need='after')
        self.assertEqual((g.get('unique'), 'gone' in g, said), (en, False, []))
        self.assertIn(gamedata.ground_base(self.cat, g, [u['class']], 85)[1], recs(u))

    def test_the_source_of_a_skill(self):
        """Умение, которое даёт предмет: базу, которой в игре нет, источником не называют — ни «Игра», ни редактор."""
        skills = [en for en, r in gamedata.fact_index(self.cat)['gems'].items() if r['level'] < 1 and not r.get('ascendancy')]
        plan = {'steps': STEPS, 'slots': [], 'goals': [
            {'id': 'k%d' % n, 'kind': 'skill', 'title': gamedata.skill_title(self.cat, en), 'need': 'after'} for n, en in enumerate(skills)]}
        out = {gamedata.english(r['name']) or r['name'] for rs in buildplan.class_bases(self.cat).values() for r in rs if r.get('gone')}
        page, cut = buildplan.gem_facts(self.cat), 0
        for g in gamedata.with_facts(self.cat, plan)['goals']:
            said = {gamedata.english(t) or t for t in g.get('grantTitles') or ()}
            facts = page.get(gamedata.english(g['title'])) or {}
            shown = {gamedata.english(t) or t for t in facts.get('bases') or () if t not in (facts.get('gone') or ())}
            self.assertEqual(shown, said - set(g.get('grantUniques') or ()), g['title'])
            if said - out:                                              # иного источника у умения нет — назван тот, что есть
                self.assertFalse(said & out, g['title'])
                cut += bool(set(g.get('grantBases') or ()) & out)       # предмет в руках узнают по любой
        self.assertGreater(cut, 5)
        # ни одной базы с этим умением не получить: назван уникальный предмет, а нет и его — база, какая есть
        lost = next(b['name'] for b in self.gone if len(basepick.rows(self.cat, b['name'])) == 1)
        self.assertEqual([gamedata.giver_names(self.cat, [lost], others) for others in ((), ['The Dark Defiler'])], [[lost], []])

    def test_nothing_else_leans_on_them(self):
        """Роды защиты, наборы меток, какой стат где бывает, базы для крафта: с такими базами и без них — один ответ."""
        cats = self.cat, self.without()
        same = lambda ask, about: self.assertEqual(*map(ask, cats), about)                                    # noqa: E731
        same(buildplan.kinds, 'роды защиты')
        rows = [r for r in self.rows if not r.get('gone')]
        for r in rows:
            at = {'slots': [{'id': 's', 'gear': r['spec']}]}
            same(lambda cat: sorted(sorted(tags) for tags in gamedata.tag_sets(cat, r['spec'])), r['spec'])
            same(lambda cat: [(c, k, bases) for c, k, bases, _t in craftplan._period(cat, at, 's')], r['spec'])
        same(lambda cat: slotstats.carriers(cat, [(r['spec'], '', r['spec']) for r in rows], 80), 'какой стат где бывает')


def herostats_word(cat, cls, lang):
    import herostats
    return herostats.class_word(cat, cls, lang)


def stat_word(cat, sid, lang):
    return cat['lang'][lang]['statNames'][sid][1]


if __name__ == '__main__':
    unittest.main()
