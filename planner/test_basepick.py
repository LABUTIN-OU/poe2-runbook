# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Базы с одним названием (basepick): игра зовёт одним словом разные базы, а программа брала первую. Каждая база каталога на
каждом языке клиента читается собой — по классу, требованиям, собственному свойству, умению, защите и урону в тексте предмета;
где текст двух баз один и тот же — той, что падает.
Запуск: python -m unittest planner.test_basepick"""
import copy
import os
import re
import sys
import types
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import basepick  # noqa: E402
import buildplan  # noqa: E402
import core  # noqa: E402
import craftcore  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import slotwear  # noqa: E402
import weapondmg  # noqa: E402

LIFE, RES, ATTRS = 'base_maximum_life', 'base_fire_damage_resistance_%', 'local_attribute_requirements_+%'
RAISE = {'armour': 'local_physical_damage_reduction_rating_+%', 'evasion': 'local_evasion_rating_+%',
         'energy_shield': 'local_energy_shield_+%'}


def catalogue():
    return gamedata.load(Path(HERE).parent / 'catalog' / 'data')


def urgencies(view):
    """Цели вида «Игры» с их срочностью: {(цель, срочность)}."""
    if isinstance(view, dict):
        own = {(view['id'], view['urgency'])} if view.get('id') and view.get('urgency') else set()
        return own.union(*(urgencies(x) for x in view.values()))
    return set().union(*(urgencies(x) for x in view)) if isinstance(view, (list, tuple)) else set()


class Client:
    """Копия предмета, какой её пишет клиент языка lang, — по записи базы: слова и фразы — слой языка каталога."""

    def __init__(self, cat, lang):
        self.cat, self.lang, self.pack = cat, lang, cat['lang'][lang]
        self.say, self.words = self.pack['copy'], self.pack['words']
        self.classes = {cid: w for w, cid in self.pack['classes'].items()}
        self.rarities = {k: w for w, k in self.say['rarities'].items()}
        self.props = {k: w for w, k in self.pack['props'].items()}

    def line(self, key, *vals):
        """Фразы свойства строками игры: [строка, …]."""
        show = lambda lo, hi: '%g(%g-%g)' % (min(lo, hi, key=abs), lo, hi) if lo != hi else '%g' % lo        # noqa: E731
        return itemstats.write_line(self.cat, key, list(vals), self.lang, own=True, say=show)[0].split('\n')

    def needs(self, base, level, less):
        need = base.get('req') or {}
        out = ['%s %d' % (self.words['level'][0], level)] if level > 1 else []
        for a in ('str', 'dex', 'int'):
            n = (need.get(a) or 0) * (100 - less) // 100
            out += ['%d %s' % (n, self.words[a][0])] if n >= basepick.LEAST_ATTR else []
        return ['%s: %s' % (self.words['requires'], ', '.join(out))] if out else []

    def numbers(self, base, more):
        out = ['%s: %d' % (self.props[p], v * (100 + more) // 100) for p, v in (base.get('props') or {}).items() if v and p in self.props]
        if weapondmg.white_of(base):
            out += weapondmg.lines(self.pack['props'], weapondmg.count(weapondmg.white_of(base), dict(weapondmg.nothing(), pct=more)))
        return out

    def skills(self, base):
        gems = gamedata.fact_index(self.cat)['gems']
        names = [en for t in base.get('grants') or () for en, g in gems.items() if t in g['keys']][:1]
        head = 'Grants Skill' if self.lang == 'en' else gamedata.names_pack(self.cat, self.lang)['names']['Grants Skill']
        return ['%s: %s 11' % (head, (self.pack.get('gems') or {}).get(en) or en) for en in names]

    def own(self, base):
        out = []
        for mid in base.get('implicits') or ():
            rec = self.cat['implicits'].get(mid) or {}
            vals = dict(zip(rec.get('stats') or (), rec.get('vals') or ()))
            for key in rec.get('lines') or ():
                spans = [vals.get(s) or (0, 0) for s in key.split()]
                if any(tuple(x) != (0, 0) for x in spans):          # свойство, чьё число — ноль, клиент не пишет
                    out += ['{ %s }' % self.say['implicit']] + self.line(key, *spans)
        return out

    def copy(self, base, rarity='normal', name=None, level=0, less=0, more=0, mods=()):
        """less — «снижение требований к характеристикам», more — «увеличение» защиты и урона, mods — [(ключ, число)] суффиксов."""
        local, need = self.pack['bases'][base['name']], (base.get('req') or {}).get('level') or 1
        mods = list(mods) + ([(ATTRS, less)] if less else [])       # уменьшение — своим размером (gamedata.way)
        if more:
            mods += [(RAISE[p], more) for p in base.get('props') or () if p in RAISE] + (
                [('local_physical_damage_+%', more)] if weapondmg.white_of(base) else [])
        rows = [['%s: %s' % (self.say['class'], self.classes[base['class']]), '%s: %s' % (self.say['rarity'], self.rarities[rarity])]
                + ([name or 'Zzyzx', local] if rarity in ('rare', 'unique') else [name or local]),
                self.numbers(base, more), self.needs(base, max(need, level), less),
                ['%s: %d' % (self.say['ilvl'], max(base.get('level') or 1, 75))], self.skills(base), self.own(base),
                [x for key, v in mods for x in ['{ %s }' % self.say['suffix'].replace('{0}', 'Zz')] + self.line(key, v)]]
        return '\n--------\n'.join('\n'.join(r) for r in rows if r) + '\n'


class NamesakesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = catalogue()
        if not cls.cat or not cls.cat.get('lang') or not cls.cat.get('bases'):
            raise unittest.SkipTest('каталог данных игры не собран')
        itemcopy.use_catalog(cls.cat)

    @classmethod
    def tearDownClass(cls):
        itemcopy.use_catalog(cls.cat)

    def read(self, text):
        return itemcopy.identify(self.cat, itemcopy.parse(text))

    def rec(self, tail):
        """Запись базы по концу её номера; нет в каталоге — пропуск."""
        found = next((b for rid, b in self.cat['bases'].items() if rid.endswith('/' + tail)), None)
        if found is None:
            self.skipTest('в каталоге нет базы %s' % tail)
        return found

    def check(self, client, base, text, write):
        """Предмет прочитан своей базой — или той, у которой write пишет точь-в-точь такой же текст: различить их нечем."""
        item = self.read(text)
        got = basepick.of_item(self.cat, item)
        if got is not base:
            self.assertEqual((client.lang, base['name'], write(got)), (client.lang, base['name'], text))
            self.assertLessEqual(basepick.FALLS.get(got.get('drop'), 3), basepick.FALLS.get(base.get('drop'), 3), (client.lang, base['name']))
        self.assertEqual((item['cls_id'], item['base_en'], item['tags']), (got['class'], got['name'], got['tags']))
        self.assertEqual(item['cls_id'], base['class'], (client.lang, base['name']))
        return item

    def test_every_base_is_read_as_itself(self):
        """Белый предмет каждой базы на каждом языке клиента: база та самая. И второй раз — то же."""
        for lang, pack in self.cat['lang'].items():
            client, n = Client(self.cat, lang), 0
            for base in self.cat['bases'].values():
                if pack['bases'].get(base['name']) and base['class'] in client.classes:
                    item, n = self.check(client, base, client.copy(base), client.copy), n + 1
                    if n % 16 == 0:
                        again = copy.deepcopy(item)
                        self.assertEqual(itemcopy.identify(self.cat, again), item)
            self.assertGreater(n, 1000, lang)

    def shared(self, lang):
        """Базы, чьё название на языке lang — не их одних: [[записи с одним названием], …]."""
        by = {}
        for b in self.cat['bases'].values():
            local = self.cat['lang'][lang]['bases'].get(b['name'])
            if local:
                by.setdefault(local.lower(), []).append(b)
        return [bs for bs in by.values() if len(bs) > 1]

    def test_shared_names_on_any_item(self):
        """Общее название — на волшебном предмете (база внутри имени; у турецкого клиента — притяжательной формой), на редком с
        уровнем выше базового (и ровно соседним), со сниженными требованиями, с поднятыми защитой и уроном, в простой копии."""
        seen = 0
        for lang, pack in self.cat['lang'].items():
            client, forms = Client(self.cat, lang), pack.get('basesPossessive') or {}
            suffix = '{ ' + re.split('["\u201c\u300c\u00ab{]', client.say['suffix'])[0].strip()
            for bases in self.shared(lang):
                top = max((b.get('req') or {}).get('level') or 1 for b in bases)
                for base in bases:
                    need, form = (base.get('req') or {}).get('level') or 1, forms.get(base['name'])
                    both = [(LIFE, 40), (RES, 21)]
                    ways = [lambda b: client.copy(b, 'magic', name='Qq %s zz' % pack['bases'][b['name']], mods=both[:1]),
                            lambda b: client.copy(b, 'rare', level=top, mods=both),
                            lambda b: client.copy(b, 'rare', level=need + 20, mods=both),
                            lambda b: client.copy(b, 'rare', level=need + 5, less=35),
                            lambda b: client.copy(b, 'rare', level=need + 5, more=80, mods=both[1:]),
                            lambda b: '\n'.join(x for x in client.copy(b, 'rare', mods=both).split('\n') if not x.startswith(suffix))]
                    if form:
                        ways.append(lambda b: client.copy(b, 'magic', name='Qq %s' % forms.get(b['name']), mods=both[:1]))
                    for write in ways:
                        self.check(client, base, write(base), write)
                        seen += 1
        self.assertGreater(seen, 2000)

    def test_what_tells_them_apart(self):
        """По одной паре на каждую строку, по которой их видно: класс, требования, собственное свойство, умение, защита."""
        cases = (('de', 'FourTwoHandMace3Cruel', 'FourOneHandMace2', 'class'), ('ru', 'FourQuarterstaffUnique1', 'FourQuarterstaff8', 'req'),
                 ('pt', 'FourAmuletDelirium2', 'FourAmuletDelirium1', 'implicits'), ('en', 'FourSceptre6b', 'FourSceptre6a', 'grants'),
                 ('en', 'FourShieldDex3Endgame', 'FourShieldDex11', 'props'))
        for lang, tail, other, field in cases:
            with self.subTest(lang=lang, base=tail):
                client, pair = Client(self.cat, lang), (self.rec(tail), self.rec(other))
                if len({client.pack['bases'][b['name']].lower() for b in pair}) > 1:
                    self.skipTest('патч дал им разные названия')
                self.assertNotEqual(pair[0].get(field), pair[1].get(field))
                for b in pair:
                    text = client.copy(b)
                    item = self.read(text)
                    self.assertIs(basepick.of_item(self.cat, item), b)
                    self.assertEqual('base_id' in item, pair[0]['name'] == pair[1]['name'])
                    if field == 'class':        # и когда ни чисел, ни требований в тексте нет
                        self.assertIs(basepick.of_item(self.cat, self.read('\n'.join(text.split('\n')[:3]) + '\n')), b)

    def test_number_of_the_record(self):
        """base_id — только у предмета, чьим английским названием зовут разные базы; записанный прежней сборкой (без номера) узнаёт
        его, когда забег читается; база без общего названия и монета (две записи разнятся рисунком) номера не несут."""
        bases, client = self.cat['bases'], Client(self.cat, 'en')
        lot = [b for b in bases.values() if len(basepick.rows(self.cat, b['name'])) > 1]
        self.assertTrue(lot)
        for b in lot:
            rid = basepick.tag(self.cat, b).get('base_id')
            if rid is None:
                self.assertTrue(all(basepick.alike(b, x) for _i, x in basepick.rows(self.cat, b['name'])), b['name'])
                continue
            self.assertIs(bases[rid], b)
            self.assertIs(basepick.named(self.cat, b['name'], rid), b)
            self.assertIs(basepick.of_item(self.cat, {'base_en': b['name'], 'base_id': rid, 'cls_id': b['class'], 'tags': b['tags']}), b)
        base = next(b for b in lot if b['drop'] == 'n' and basepick.named(self.cat, b['name']) is not b)
        item = self.read(client.copy(base))
        saved = {k: v for k, v in item.items() if k != 'base_id'}
        self.assertIsNot(basepick.of_item(self.cat, saved), base)
        self.assertEqual(itemcopy.identify(self.cat, copy.deepcopy(saved)), item)
        self.assertFalse(basepick.same(saved, item))
        # предмет в виде для помощника крафта — на той же записи
        thing = craftplan.copied_item(self.cat, item)
        self.assertIs(craftplan.Game(self.cat, 'ru').base_of(thing), base)
        self.assertFalse(itemcopy.improved(dict(saved, rarity='magic'), dict(item, rarity='magic')))
        ring = self.read(client.copy(self.rec('FourRing1')))
        self.assertNotIn('base_id', ring)
        self.assertNotIn('base_id', itemcopy.identify(self.cat, dict(ring, base_id='прежний')))

    def test_named_is_the_one_that_falls(self):
        """Одно название без предмета — база, что с ним падает; картинка, требования, уровень и строка редактора — её же."""
        idx, rows = gamedata.fact_index(self.cat), buildplan.class_bases(self.cat, 'ru')
        seen = 0
        for en in {b['name'] for b in self.cat['bases'].values()}:
            recs = [b for _i, b in basepick.rows(self.cat, en)]
            good = [b for b in recs if b.get('drop') == 'n']
            if len(recs) < 2 or not good:
                continue
            seen += 1
            self.assertEqual(basepick.falling(recs), good)
            self.assertIs(craftplan.base_named(self.cat, en), good[0])
            self.assertEqual(gamedata.base_level(idx, en), min(b['level'] for b in good))
            exact, named = gamedata.named_bases(self.cat, 'Имя (%s)' % en)
            self.assertEqual((exact, named), (True, good))
            most = {a: max((b['req'].get(a) or 0) for b in good) for a in ('str', 'dex', 'int')}
            self.assertEqual(attrneed.base_need(self.cat, 'Имя (%s)' % en, [good[0]['class']]), {a: n for a, n in most.items() if n})
            row = next(r for r in rows[good[0]['class']] if gamedata.english(r['name']) == en)
            self.assertEqual((row['level'], row['icon']), (good[0]['level'], good[0]['icon']))
            goal = gamedata.with_facts(self.cat, {'steps': [{'id': 'a'}], 'slots': [{'id': 's', 'name': 'Место', 'wear': [{'classes': [good[0]['class']]}]}],
                                                  'goals': [{'id': 'g', 'slot': 's', 'title': 'Имя (%s)' % en}]})['goals'][0]
            least = min(b['level'] for b in good)
            self.assertEqual(goal.get('opens'), least if least > 1 else None, en)
        self.assertGreater(seen, 0)

    def test_skill_of_a_record_that_does_not_fall(self):
        """Умение, которое даёт только непадающая из баз с одним названием (Impurity — Shrine Sceptre уникальных предметов),
        названию не приписано: ни цели-умению, ни списку умений редактора."""
        idx, facts = gamedata.fact_index(self.cat), buildplan.gem_facts(self.cat, 'ru')
        gives = lambda recs: {k for b in recs for k in b.get('grants') or ()}                                    # noqa: E731
        for en, recs in idx['bases'].items():
            extra = gives(recs) - gives(basepick.falling(recs))
            for skill in (n for n, g in idx['gems'].items() if extra & set(g['keys'])):
                goal = gamedata.with_facts(self.cat, {'steps': [{'id': 'a'}], 'goals': [
                    {'id': 's', 'kind': 'skill', 'title': 'Имя (%s)' % skill}]})['goals'][0]
                self.assertNotIn(en, goal.get('grantBases') or (), skill)
                self.assertFalse([t for t in facts[skill].get('bases') or () if gamedata.english(t) == en], skill)

    def test_a_word_of_a_property_does_not_make_another_name(self):
        """Имя волшебного предмета — «свойство + база + свойство», и слово свойства вместе с базой складывается в чужое название:
        «Sanguine Iron Ring» — кольцо Iron Ring, а не валюта Sanguine Iron, «Heavy Crown Mace» — булава, а не шлем Heavy Crown.
        Имена свойств в каталоге английские — и копия английского клиента."""
        client, seen = Client(self.cat, 'en'), 0
        words = {m['name'].lower() for f in self.cat['mods'].values() if f.get('gen') == 'prefix'
                 for m in f.get('mods') or () if m.get('name')}
        mine = {}
        for b in self.cat['bases'].values():
            if b.get('drop') == 'n' and client.pack['bases'].get(b['name']) and b['class'] in client.classes:
                mine.setdefault(b['name'], b)
        for en, name in client.pack['bases'].items():
            parts, recs = name.split(), basepick.rows(self.cat, en)
            for i in range(1, len(parts)):
                word, rest = ' '.join(parts[:i]), ' '.join(parts[i:]) + ' '
                for b in mine.values() if word.lower() in words else ():
                    if b['name'].startswith(rest) and not any(x['class'] == b['class'] for _i, x in recs):
                        seen += 1
                        got = self.read(client.copy(b, 'magic', name='%s %s' % (word, b['name'])))
                        self.assertEqual(got.get('base_en'), b['name'], '%s %s' % (word, b['name']))
            if not recs:        # сама валюта — не база
                self.assertEqual(basepick.called(self.cat, 'en', name), [], name)
        for b in list(mine.values())[:40]:      # баз такого класса в имени нет — самое длинное название, чьё бы ни было
            self.assertIn(b['name'], {x['name'] for x in basepick.called(self.cat, 'en', client.pack['bases'][b['name']], 'Zz')})
        if not seen:
            self.skipTest('таких имён в каталоге нет')

    def test_white_item_of_any_base(self):
        """Белый предмет, который «Крафт» пишет сам: база известна — она и остаётся, как бы её ни звали (раньше Warding
        Quarterstaff читалась Barrier Quarterstaff, и белого предмета у неё не было)."""
        desk = types.SimpleNamespace(cat=self.cat, game=craftplan.Game(self.cat, 'ru'), rule=craftplan.rules(self.cat))
        n = 0
        for base in self.cat['bases'].values():
            if self.cat['lang']['ru']['bases'].get(base['name']):
                white = craftcore.Core.white(desk, base, 70)
                if white is not None:
                    n += 1
                    self.assertTrue(basepick.alike(basepick.of_item(self.cat, white), base), base['name'])
                    self.assertEqual((white['rarity'], white['ilvl'], white['loose'] > 0), ('normal', 70, bool(white['plain'])))
        self.assertGreater(n, 1000)
        for en in ('Warding Quarterstaff', 'Golden Bracers'):
            if basepick.rows(self.cat, en):
                self.assertEqual(craftcore.Core.white(desk, en, 70)['base_en'], en)

    def test_skill_of_the_worn_record(self):
        """Одним названием зовут базы с разными умениями (Shrine Sceptre — три ауры): умение плана есть, пока надета та, что его
        даёт, — и когда цель умения связана с целью-предметом (grantedBy)."""
        lot = {}
        for b in self.cat['bases'].values():
            if b.get('drop') == 'n' and b.get('grants'):
                lot.setdefault(b['name'], []).append(b)
        bases = next((bs for bs in lot.values() if len({tuple(b['grants']) for b in bs}) == len(bs) > 1), None)
        if bases is None:
            self.skipTest('таких баз в каталоге нет')
        client = Client(self.cat, 'ru')
        worn = [self.read(client.copy(b)) for b in bases]
        titles = [it['grants'][0]['title'] for it in worn]
        self.assertEqual(len(set(titles)), len(bases))
        for by, gem in (({}, False), ({'grantedBy': 'off'}, False), ({}, True), ({'grantedBy': 'off'}, True)):
            plan, problems = core.norm_plan(gamedata.with_facts(self.cat, {
                'title': 'проба', 'steps': [{'id': 'a', 'zone': 'G1_1', 'name': 'Берег'}],
                'slots': [{'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': [bases[0]['class']]}]}],
                'goals': [{'id': 'off', 'slot': 'offhand', 'need': 'a', 'title': '%s (%s)' % (client.pack['bases'][bases[0]['name']], bases[0]['name'])}]
                + [dict({'id': 's%d' % i, 'kind': 'skill', 'title': t, 'need': 'a'}, **by) for i, t in enumerate(titles)]}), self.cat)
            self.assertEqual(problems, [])
            for g in plan['goals'] if gem else ():
                g.pop('fromItem', None)         # у умения есть и свой камень
            for i, item in enumerate(worn):
                run = core.Run('r', 100)
                run.events = [{'type': 'zone', 'ts': 100, 'code': 'G1_1', 'level': 1, 'name': 'Берег', 'seed': 1}]
                run.worn = {'offhand/': {'item': item, 'at': 150}}
                self.assertEqual({gid for gid, u in urgencies(core.derive(plan, run, 1000)) if u == 'done' and gid != 'off'}, {'s%d' % i})

    def test_a_goal_names_one_of_them(self):
        """План называет базу словом, которым клиент зовёт и другую: предмет другой базы цели не отвечает. Копия на языке, где
        название плана не встретится, узнаётся по базе — и у «надето», и у лесенки баз в окне сравнения."""
        pair = next(((b, x) for bases in self.shared('ru') for b in bases for x in bases if b['name'] < x['name']
                     and b['class'] == x['class'] and 'runeforged' not in b['tags'] and 'demigods' not in b['tags']), None)
        if pair is None:
            self.skipTest('по-русски общих названий в каталоге нет')
        mine, other = pair
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, {
            'title': 'проба', 'steps': [{'id': 'a', 'zone': 'G1_1', 'name': 'Берег'}],
            'slots': [{'id': 'weapon', 'name': 'Место', 'wear': [{'classes': [mine['class']]}]}],
            'goals': [{'id': 'g', 'slot': 'weapon', 'need': 'a',
                       'title': '%s (%s)' % (self.cat['lang']['ru']['bases'][mine['name']], mine['name'])}]}), self.cat)
        self.assertEqual(problems, [])
        goal = next(g for g in plan['goals'] if g['id'] == 'g')
        self.assertIn(other['name'], goal['namesakes'])
        view = {'holders': [{'id': 'weapon', 'slot': 'weapon', 'base': {'chain': ['g']}}]}
        for lang in ('ru', 'en', 'ja'):
            client = Client(self.cat, lang)
            for b, fits in ((mine, True), (other, False)):
                item = self.read(client.copy(b))
                self.assertEqual(slotwear.fits(goal, item), fits, (lang, b['name']))
                row = itemcopy.compare(plan, view, item)['rows'][0]
                self.assertEqual((row['base']['byName'], row['base']['to']), (fits, 'g' if fits else None), (lang, b['name']))


if __name__ == '__main__':
    unittest.main()
