# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Базы с одним названием (basepick): игра зовёт одним словом разные базы, а программа брала первую. Каждая база каталога на
каждом языке клиента читается собой — по классу, требованиям, собственному свойству, умению, защите и урону в тексте предмета;
где текст двух баз один и тот же — той, что падает.
Запуск: python -m unittest planner.test_basepick"""
import copy
import json
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import basepick  # noqa: E402
import buildplan  # noqa: E402
import core  # noqa: E402
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import hands  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import modsref  # noqa: E402
import planlib  # noqa: E402
import server  # noqa: E402
import slotwear  # noqa: E402
import test_invest  # noqa: E402
from itemtext import Client  # noqa: E402

LIFE, RES = 'base_maximum_life', 'base_fire_damage_resistance_%'


def catalogue():
    return gamedata.load(Path(HERE).parent / 'catalog' / 'data')


def urgencies(view):
    """Цели вида «Игры» с их срочностью: {(цель, срочность)}."""
    if isinstance(view, dict):
        own = {(view['id'], view['urgency'])} if view.get('id') and view.get('urgency') else set()
        return own.union(*(urgencies(x) for x in view.values()))
    return set().union(*(urgencies(x) for x in view)) if isinstance(view, (list, tuple)) else set()


class FallsTest(unittest.TestCase):
    """Что из баз игрок может получить (признак drop каталога) — одно правило на всю программу."""
    BASES = [{'name': name, 'drop': drop, 'tags': tags} for name, drop, tags in (
        ('A', 'd', []), ('B', '-', []), ('C', 'r', []), ('D', 'n', []), ('Runeforged D', 'n', ['runeforged']), ('Runeforged Morning Star', 'n', []))]

    def names(self, recs):
        return [b['name'] for b in recs]

    def test_order_of_the_marks(self):
        # падает, особым путём, источники не знают, не получить; каталог без признаков — как «источники не знают»
        self.assertEqual(self.names(sorted(self.BASES[:4], key=basepick.rank)), ['D', 'C', 'B', 'A'])
        self.assertEqual([basepick.real(b) for b in self.BASES[:4]], [False, True, True, True])
        self.assertEqual((basepick.rank({}), basepick.real({})), (basepick.rank({'drop': '-'}), True))
        self.assertEqual([basepick.made(b) for b in self.BASES], [False, False, False, False, True, True])

    def test_what_is_offered(self):
        self.assertEqual(self.names(basepick.obtainable(self.BASES)), ['B', 'C', 'D', 'Runeforged D', 'Runeforged Morning Star'])
        self.assertEqual(self.names(basepick.choice(self.BASES)), ['B', 'C', 'D'])
        self.assertEqual(self.names(basepick.falling(self.BASES)), ['D', 'Runeforged D', 'Runeforged Morning Star'])
        # выбирать не из чего — остаётся то, что есть: узнать названное в плане программа должна всегда
        self.assertEqual(self.names(basepick.choice(self.BASES[4:])), ['Runeforged D', 'Runeforged Morning Star'])
        self.assertEqual([self.names(rule(self.BASES[:1])) for rule in (basepick.obtainable, basepick.choice, basepick.falling)], [['A']] * 3)
        self.assertEqual([rule([]) for rule in (basepick.obtainable, basepick.choice, basepick.falling)], [[]] * 3)


class ForgedTest(unittest.TestCase):
    """База, сделанная рунами: сама она не падает, её куют из базы, которую нашли, — ту программа и ищет на земле."""

    def cat(self):
        """Два фокуса, чьи кованые игра зовёт не по ним, и шлем, у которого есть близнец по названию под уникальный предмет."""
        focus = lambda name, level, drop, *tags: {'name': name, 'class': 'Focus', 'tags': ['focus', 'armour', *tags], 'level': level, 'drop': drop}   # noqa: E731
        return {'bases': {
            'F/Focus1': focus('Attuned Focus', 54, 'n'), 'F/Focus1Verisium': focus('Runeforged Elegant Focus', 55, 'r', 'runeforged'),
            'F/Focus2': focus('Radiant Focus', 58, 'n'), 'F/Focus2Verisium': focus('Runeforged Attuned Focus', 58, 'r', 'runeforged'),
            'F/Focus3': focus('Twig Focus', 1, 'n'), 'F/Focus3Verisium1': focus('Runeforged Twig Focus', 1, 'r', 'runeforged'),
            'F/Focus3VerisiumUnique1': focus('Runemastered Twig Focus', 65, 'd', 'runeforged'),
            'F/Lone': focus('Runeforged Lone Focus', 30, 'r', 'runeforged'),
            # базы одного уникального предмета: сама она не падает, а путь её кованой — не её путь
            'F/Unique1': focus('Old Focus', 65, 'd'), 'F/VerisiumUnique1': focus('Runemastered Old Focus', 65, 'd', 'runeforged')},
            'uniques': {'Decree': {'class': 'Focus', 'bases': ['Old Focus', 'Runemastered Old Focus']}},
            'lang': {'ru': {'bases': {'Attuned Focus': 'Гармоничный фокус', 'Radiant Focus': 'Лучистый фокус', 'Twig Focus': 'Веточный фокус',
                                      'Runeforged Elegant Focus': 'Руннокованый изящный фокус', 'Runeforged Attuned Focus': 'Руннокованый гармоничный фокус',
                                      'Runeforged Twig Focus': 'Руннокованый веточный фокус', 'Runemastered Twig Focus': 'Рунномастерский веточный фокус',
                                      'Runeforged Lone Focus': 'Руннокованый одинокий фокус'}}}}

    def test_what_it_is_made_of(self):
        cat = self.cat()
        own = {rid: basepick.plain(cat, b)['name'] for rid, b in cat['bases'].items()}
        self.assertEqual(own, {'F/Focus1': 'Attuned Focus', 'F/Focus1Verisium': 'Attuned Focus', 'F/Focus2': 'Radiant Focus',
                               'F/Focus2Verisium': 'Radiant Focus', 'F/Focus3': 'Twig Focus', 'F/Focus3Verisium1': 'Twig Focus',
                               'F/Focus3VerisiumUnique1': 'Twig Focus', 'F/Lone': 'Runeforged Lone Focus',
                               'F/Unique1': 'Old Focus', 'F/VerisiumUnique1': 'Runemastered Old Focus'})
        # что из неё куют — только то, что можно получить
        self.assertEqual([basepick.forged(cat, x) for x in ('Attuned Focus', 'Radiant Focus', 'Twig Focus', 'Lone Focus')],
                         [['Runeforged Elegant Focus'], ['Runeforged Attuned Focus'], ['Runeforged Twig Focus'], []])
        self.assertEqual((basepick.plain(None, {'name': 'Runeforged X'}), basepick.forged({}, 'X')), ({'name': 'Runeforged X'}, []))

    def test_row_of_the_list(self):
        """Строка списка названий: уровень зоны — той базы, что падает; зовётся та иначе — и её имя."""
        rows = {gamedata.english(r['name']): r for r in buildplan.class_bases(self.cat())['Focus'] if 'Old' not in r['name']}
        self.assertEqual({en: (r['level'], r.get('made'), r.get('of')) for en, r in rows.items()}, {
            'Attuned Focus': (54, None, None), 'Radiant Focus': (58, None, None), 'Twig Focus': (1, None, None),
            'Runeforged Elegant Focus': (54, True, 'Гармоничный фокус (Attuned Focus)'), 'Runeforged Attuned Focus': (58, True, 'Лучистый фокус (Radiant Focus)'),
            'Runeforged Twig Focus': (1, True, None), 'Runemastered Twig Focus': (1, True, None), 'Runeforged Lone Focus': (30, True, None)})

    def test_goal_on_it(self):
        """Цель на кованой базе: рано — пока не падает та, из которой её куют, и образец для фильтра — она же. Цель на простой
        узнаёт её и после ковки, как бы кованую ни звали."""
        cat = self.cat()
        plan = gamedata.with_facts(cat, {'slots': [{'id': 's', 'wear': [{'classes': ['Focus']}]}], 'goals': [
            {'id': en, 'slot': 's', 'title': en} for en in ('Runeforged Elegant Focus', 'Runeforged Twig Focus', 'Attuned Focus', 'Runeforged Attuned Focus')]})
        elegant, twig, attuned, forged = plan['goals']
        self.assertEqual([g.get('opens') for g in plan['goals']], [54, None, 54, 58])
        at = lambda g, level: (gamedata.ground_base(cat, g, ['Focus'], level)[1] or {}).get('name')      # noqa: E731
        self.assertEqual([at(elegant, 53), at(elegant, 54), at(twig, 1), at(attuned, 60), at(forged, 60)],
                         [None, 'Attuned Focus', 'Twig Focus', 'Attuned Focus', 'Radiant Focus'])
        # уникальный предмет падает на своей базе, а не на кованой
        self.assertEqual([at({'id': 'u', 'slot': 's', 'title': 'Decree'}, level) for level in (64, 65)], [None, 'Old Focus'])
        fits = lambda g: [b['name'] for b in cat['bases'].values() if slotwear.fits(g, {'base': b['name'], 'base_en': b['name'], 'lang': 'en'})]      # noqa: E731
        self.assertEqual((fits(attuned), fits(elegant), fits(forged)), (['Attuned Focus', 'Runeforged Elegant Focus', 'Runeforged Attuned Focus'],
                                                                       ['Runeforged Elegant Focus'], ['Runeforged Attuned Focus']))

    def test_find_to_forge(self):
        """Находка на базе, из которой куют базу цели: слова окна называют её, а зовёт игра кованую иначе — и что из неё выйдет."""
        cat = self.cat()
        titles = ('Руннокованый веточный фокус (Runeforged Twig Focus): с духом', 'Руннокованый изящный фокус (Runeforged Elegant Focus): с духом',
                  'Runeforged Attuned Focus', 'руннокованый', 'Веточный фокус (Twig Focus)', 'Руннокованый одинокий фокус (Runeforged Lone Focus)')
        plan = gamedata.with_facts(cat, {'slots': [{'id': 's', 'wear': [{'classes': ['Focus']}]}], 'goals': [
            {'id': x, 'slot': 's', 'title': x, 'forgeFrom': ['old']} for x in (*titles, 'Старый фокус (Old Focus)', 'Гармоничный фокус (Attuned Focus)')]})
        item = lambda en: {'base': en, 'base_en': en, 'lang': 'en', 'rarity': 'rare'}      # noqa: E731
        said = [{en: slotwear.forge_words(g, item(en)) for en in sorted({b['name'] for b in cat['bases'].values()}) if slotwear.forges(g, item(en))}
                for g in plan['goals']]
        words = 'база для рунной ковки'
        self.assertEqual(said, [{'Twig Focus': words}, {'Attuned Focus': words + ' → Руннокованый изящный фокус'},
                                {'Radiant Focus': words + ' → Runeforged Attuned Focus'},
                                {'Attuned Focus': words, 'Radiant Focus': words, 'Twig Focus': words}, {}, {}, {}, {}])
        self.assertEqual(['forgeFrom' in g for g in plan['goals']], [True] * 4 + [False] * 4)
        # на языке страницы — слова программы и имя базы этого языка
        cat['lang']['de'] = {'bases': {'Runeforged Elegant Focus': 'Runengeschmiedeter Eleganter Fokus'}}
        self.assertEqual(i18n.render({'x': said[1]['Attuned Focus']}, 'de', i18n.Names('de', cat), plain=True)['x'],
                         'Basis zum Runenschmieden → Runengeschmiedeter Eleganter Fokus')

    def test_window_words(self):
        """Окно F2: прежняя шапка («?» — сравнить не с чем) не говорит о такой базе «не из плана», окно надетого называет её рядом с местом."""
        page = (Path(HERE) / 'static' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('const base = b && b.forge ? `<span class="cpe cpf">${esc(b.forge)}</span>`', page)
        self.assertIn('.cpf{white-space:normal}', page)         # строка шапки не переносится, а эти слова шире окна над игрой
        self.assertIn('.cpc:has(.cpf){flex-wrap:wrap', page)    # соседняя пометка — своей строкой, а не справа от стрелки
        self.assertRegex(page, r"\$\{esc\(a\.slot(Name)? \|\| ''\)\}\$\{forge \? ' · ' \+ esc\(forge\) : ''\}</div>")

    def test_page_words(self):
        """Откуда база, «Редактор» пишет в одном месте (baseFrom) — и в списке названий, и под ним, и в карточках «Из игры» предмета и самоцвета: только оно
        знает, что кованая сама не падает."""
        page = (Path(HERE) / 'static' / 'admin.html').read_text(encoding='utf-8')
        self.assertIn("if (!r.made) return zone ? say(dropWords(r.level)) : '';", page)
        # число держится за своё слово: на второй строке списка оно одно не остаётся
        self.assertIn(r"const say = s => ' ' + s.replace(/ (?=T?\d+$)/, '\u00a0');", page)
        self.assertEqual(len(re.findall(r'\breturn say\(', page)), 2)
        self.assertEqual([len(re.findall(r'\b%s\(' % name, page)) for name in ('baseFrom', 'dropWords')], [5, 1])

    def test_bases_of_the_game(self):
        """Настоящий каталог: из обычных предметов куют только доспехи, и у каждого есть база, которую можно найти; оружие, пояса и
        амулеты на таких базах бывают только уникальными — их программа не предлагает."""
        cat = catalogue()
        lot = [b for b in (cat or {}).get('bases', {}).values() if basepick.made(b)]
        if not lot:
            self.skipTest('каталог данных игры не собран')
        real = [b for b in lot if basepick.real(b)]
        self.assertGreater(len(real), 300)
        for b in real:
            own = basepick.plain(cat, b)
            self.assertTrue('armour' in b['tags'] and not basepick.made(own) and basepick.real(own) and own['class'] == b['class'], (b['name'], own['name']))
            self.assertLessEqual(abs(own['level'] - b['level']), 1, b['name'])
        self.assertEqual({b['drop'] for b in real}, {'r'})
        # цель на каждой: окно узнаёт находку на её обычной базе — и только на ней
        plan = gamedata.with_facts(cat, {'slots': [{'id': c, 'wear': [{'classes': [c]}]} for c in {b['class'] for b in real}], 'goals': [
            {'id': str(n), 'slot': b['class'], 'title': gamedata.base_title(cat, b['name'])} for n, b in enumerate(real)]})
        for g, b in zip(plan['goals'], real):
            self.assertEqual(g['forgeFrom'], [basepick.plain(cat, b)['name']], b['name'])
        rows = {gamedata.english(r['name']): r for lot in buildplan.class_bases(cat).values() for r in lot}
        self.assertEqual({en for en, r in rows.items() if r.get('made') and not r.get('gone')}, {b['name'] for b in real} & set(rows))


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
            self.assertLessEqual(basepick.rank(got), basepick.rank(base), (client.lang, base['name']))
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
            local = basepick.own_name(self.cat, lang, b)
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
                    ways = [lambda b: client.copy(b, 'magic', name='Qq %s zz' % basepick.own_name(self.cat, lang, b), mods=both[:1]),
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
                if len({basepick.own_name(self.cat, lang, b).lower() for b in pair}) > 1:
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
        for b in list(mine.values())[:40]:      # класс не узнан — самое длинное название, чьё бы ни было; узнан, а баз его в имени нет — нет и базы
            name = client.pack['bases'][b['name']]
            self.assertIn(b['name'], {x['name'] for x in basepick.called(self.cat, 'en', name)})
            self.assertEqual(basepick.called(self.cat, 'en', name, 'Zz'), [], name)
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
        self.assertNotIn(other['name'], goal['baseNames'])
        view = {'holders': [{'id': 'weapon', 'slot': 'weapon', 'base': {'chain': ['g']}}]}
        for lang in ('ru', 'en', 'ja'):
            client = Client(self.cat, lang)
            for b, fits in ((mine, True), (other, False)):
                item = self.read(client.copy(b))
                self.assertEqual(slotwear.fits(goal, item), fits, (lang, b['name']))
                row = itemcopy.compare(plan, view, item)['rows'][0]
                self.assertEqual((row['base']['byName'], row['base']['to']), (fits, 'g' if fits else None), (lang, b['name']))


def two_names():
    """Каталог, где базу зовут по-разному: «Храмовый скипетр» падает, «Скипетр святыни» стоит под уникальным предметом. По-немецки имя одно,
    на турецком другое имя длиннее, чем строчными."""
    base = {'name': 'Shrine Sceptre', 'class': 'Sceptre', 'level': 26, 'req': {'level': 26}, 'tags': ['sceptre'], 'icon': 'a'}
    return {'bases': {'S6': dict(base, drop='n', grants=['PurityOfFire']), 'SU': dict(base, drop='d', grants=['ImpurityGem']),
                      'R1': {'name': 'Iron Ring', 'class': 'Ring', 'level': 1, 'drop': 'n', 'tags': ['ring']},
                      'R2': {'name': 'Iron Ring', 'class': 'Ring', 'level': 9, 'drop': 'd', 'tags': ['ring']}},
            'gems': {'PurityOfFire': {'name': 'Purity of Fire', 'level': 0}, 'ImpurityGem': {'name': 'Impurity', 'level': 0}},
            'uniques': {'Palm of the Dreamer': {'class': 'Sceptre', 'bases': ['Shrine Sceptre'], 'grants': [{'skill': 'Impurity', 'level': None}]},
                        'Sacred Flame': {'class': 'Sceptre', 'bases': ['Shrine Sceptre'], 'grants': [{'skill': 'Purity of Fire', 'level': None}]},
                        'Guiding Palm': {'class': 'Sceptre', 'bases': ['Shrine Sceptre']}, 'Zz': {'class': 'Jewel'}},
            'lang': {'en': {'bases': {'Shrine Sceptre': 'Shrine Sceptre', 'Iron Ring': 'Iron Ring'}},
                     'ru': {'bases': {'Shrine Sceptre': 'Храмовый скипетр', 'Iron Ring': 'Железное кольцо'},
                            'basesOther': {'Shrine Sceptre': {'Скипетр святыни': ['SU'], 'Скипетра святыни': []}},
                            'uniques': {'Длань Спящего': 'Palm of the Dreamer', 'Священное пламя': 'Sacred Flame', 'Зз': 'Zz'}},
                     'de': {'bases': {'Shrine Sceptre': 'Schreinzepter', 'Iron Ring': 'Eisenring'}},
                     'pt': {'bases': {'Shrine Sceptre': 'Cetro do Altar', 'Iron Ring': 'Anel de Ferro'},
                            'basesOther': {'Shrine Sceptre': {'Cetro do Santuário': ['SU']}}},
                     'tr': {'bases': {'Shrine Sceptre': 'Mabet Septeri', 'Iron Ring': 'İyi Yüzük'},
                            'basesOther': {'Iron Ring': {'İİ Yüzük': ['R2']}}}}}


class OtherNamesTest(unittest.TestCase):
    """У одной английской базы местных имён бывает несколько: план зовёт её именем падающей, предмет в руках — тем, что на нём стоит,
    а узнаётся она по каждому."""

    def test_names_of_a_base_and_of_a_record(self):
        cat = two_names()
        ru, falls, under = cat['lang']['ru'], cat['bases']['S6'], cat['bases']['SU']
        self.assertEqual(basepick.names(ru, 'Shrine Sceptre'), ['Храмовый скипетр', 'Скипетр святыни', 'Скипетра святыни'])
        self.assertEqual([basepick.names(cat['lang'][lang], en) for lang, en in (('de', 'Shrine Sceptre'), ('ru', 'Iron Ring'), ('ru', 'Zz'))],
                         [['Schreinzepter'], ['Железное кольцо'], []])
        for lang, want in (('ru', ('Храмовый скипетр', 'Скипетр святыни')), ('pt', ('Cetro do Altar', 'Cetro do Santuário')),
                           ('de', ('Schreinzepter',) * 2), ('en', ('Shrine Sceptre',) * 2), ('zz', (None, None))):
            self.assertEqual((basepick.own_name(cat, lang, falls), basepick.own_name(cat, lang, under)), want, lang)
        self.assertEqual((basepick.own_name(cat, 'ru', None), basepick.own_name(None, 'ru', falls)), (None, None))

    def test_name_that_stands_on_the_item(self):
        """Копия с клиента того же языка — слово самой копии, с другого — имя записи предмета; записи не видно — имя падающей."""
        cat = two_names()
        item = lambda lang, base, **kw: dict({'lang': lang, 'base': base, 'base_en': 'Shrine Sceptre', 'cls_id': 'Sceptre'}, **kw)      # noqa: E731
        for x, want in ((item('ru', 'Скипетр святыни'), 'Скипетр святыни'), (item('ru', 'Крепкий Храмовый  Скипетр кита'), 'Храмовый скипетр'),
                        (item('ru', 'Скипетр святыни', base_id='S6'), 'Скипетр святыни'), (item('ru', 'Крепость Скипетра святыни', base_id='SU'), 'Скипетр святыни'),
                        (item('de', 'Schreinzepter', base_id='SU'), 'Скипетр святыни'), (item('de', 'Schreinzepter', base_id='S6'), 'Храмовый скипетр'),
                        (item('de', 'Schreinzepter'), 'Храмовый скипетр'), (item('de', None), 'Храмовый скипетр'),
                        ({'lang': 'ru', 'base': 'Кольцо', 'base_en': 'Iron Ring'}, 'Железное кольцо'), ({'lang': 'ru', 'base': 'Сфера'}, None), (None, None)):
            self.assertEqual(basepick.name_on(cat, 'ru', x), want, x)
        self.assertEqual([basepick.name_on(cat, lang, item('ru', 'Скипетр святыни', base_id='SU')) for lang in ('pt', 'de', 'en', 'zz')],
                         ['Cetro do Santuário', 'Schreinzepter', 'Shrine Sceptre', None])
        # слово копии — слово её языка: в другом языке им зовётся другая запись той же базы
        cat['lang']['es'] = {'bases': {'Shrine Sceptre': 'Cetro do Santuário'}, 'basesOther': {'Shrine Sceptre': {'Cetro do Altar': ['SU']}}}
        self.assertEqual([basepick.name_on(cat, lang, item('pt', 'Cetro do Santuário', base_id='SU')) for lang in ('pt', 'es')], ['Cetro do Santuário', 'Cetro do Altar'])
        # одно имя базы стоит внутри другого её имени — на предмете то, что длиннее
        cat['lang']['ru']['basesOther']['Iron Ring'] = {'Кованое Железное кольцо': ['zz']}
        for text, want in (('Кованое Железное кольцо кита', 'Кованое Железное кольцо'), ('Тонкое Железное кольцо', 'Железное кольцо')):
            self.assertEqual(basepick.name_on(cat, 'ru', {'lang': 'ru', 'base': text, 'base_en': 'Iron Ring'}), want)

    def test_a_plan_written_with_the_other_name(self):
        """Прежняя программа писала в план имя записи, что не падает: название показано нынешним, слова автора и чужие названия — как
        записаны. Без пары — так же, если этим именем не зовут сейчас другую базу."""
        cat = two_names()
        now = lambda t: gamedata.title_now(cat, t, item=True)                       # noqa: E731
        for title, want in (('Скипетр святыни (Shrine Sceptre)', 'Храмовый скипетр (Shrine Sceptre)'),
                            ('Скипетр святыни (Shrine Sceptre): с духом', 'Храмовый скипетр (Shrine Sceptre): с духом'),
                            (' скипетр святыни (Shrine Sceptre) ', 'Храмовый скипетр (Shrine Sceptre)'),
                            ('Скипетр святыни', 'Храмовый скипетр'), ('Скипетр святыни (с духом)', 'Храмовый скипетр (с духом)'),
                            ('Скипетр святыни: с духом', 'Храмовый скипетр: с духом'), ('Cetro do Santuário (Shrine Sceptre)', 'Cetro do Altar (Shrine Sceptre)'),
                            # строчными имя длиннее: «İ» — два знака
                            ('İİ Yüzük (Iron Ring): söz', 'İyi Yüzük (Iron Ring): söz')):
            self.assertEqual(now(title), want, title)
        for title in ('Храмовый скипетр (Shrine Sceptre)', 'Скипетр с духом (Shrine Sceptre)', 'Скипетра святыни (Shrine Sceptre)', 'Shrine Sceptre',
                      'Скипетр святыни (Iron Ring)', 'любой', 'Мой скипетр святыни', '', None):
            self.assertEqual(now(title), title, title)
        self.assertEqual(gamedata.title_now(cat, 'Скипетр святыни (Shrine Sceptre)'), 'Скипетр святыни (Shrine Sceptre)')          # цель-умение
        self.assertEqual(gamedata.title_now(None, 'Скипетр святыни (Shrine Sceptre)', item=True), 'Скипетр святыни (Shrine Sceptre)')
        cat['lang']['ru']['bases']['Iron Ring'] = 'Скипетр святыни'
        self.assertEqual([now(t) for t in ('Скипетр святыни', 'Скипетр святыни (Shrine Sceptre)')], ['Скипетр святыни', 'Храмовый скипетр (Shrine Sceptre)'])

    def test_a_base_is_found_by_any_name(self):
        """Название, набранное в редакторе, находит базу любым из её имён; и список баз знает другие имена — на языке плана и страницы."""
        cat = two_names()
        for title in ('Скипетр святыни (Shrine Sceptre)', 'Скипетр святыни', 'Храмовый скипетр', 'cetro do santuário'):
            self.assertEqual({b['name'] for b in gamedata.named_bases(cat, title)[1]}, {'Shrine Sceptre'}, title)
        also = lambda shown: {r['name']: r.get('also') for v in buildplan.class_bases(cat, shown=shown).values() for r in v}            # noqa: E731
        self.assertEqual(also('ru'), {'Храмовый скипетр (Shrine Sceptre)': ['Скипетр святыни', 'Скипетра святыни'], 'Железное кольцо (Iron Ring)': None})
        self.assertEqual(also('pt'), {'Храмовый скипетр (Shrine Sceptre)': ['Скипетр святыни', 'Скипетра святыни', 'Cetro do Santuário'],
                                      'Железное кольцо (Iron Ring)': None})
        self.assertEqual(also('tr')['Железное кольцо (Iron Ring)'], ['İİ Yüzük'])
        mine, former = {'title': 'Храмовый скипетр (Shrine Sceptre)'}, {'title': 'Скипетр святыни (Shrine Sceptre): с духом'}
        self.assertTrue(slotwear.same_base(mine, former) and slotwear.same_base(former, mine))
        self.assertFalse(slotwear.same_base(mine, {'title': 'Скипетр святыни (Iron Ring)'}))

    def test_base_under_a_unique(self):
        """Уникальный предмет стоит на той записи базы, что сама даёт его умение: у «Длани Спящего» это не падающая."""
        cat = two_names()
        self.assertEqual([gamedata.unique_base(cat, en) for en in ('Palm of the Dreamer', 'Sacred Flame', 'Guiding Palm', 'Zz', 'Yy')],
                         [cat['bases'][x] if x else None for x in ('SU', 'S6', 'S6', None, None)])
        # запись, которую называет сама игра (base), главнее; такой в каталоге нет — как без неё
        told = two_names()
        for name, base in (('Guiding Palm', 'SU'), ('Sacred Flame', 'нет такой')):
            told['uniques'][name] = dict(told['uniques'][name], base=base)
        self.assertEqual([gamedata.unique_base(told, en) for en in ('Guiding Palm', 'Sacred Flame')], [told['bases'][x] for x in ('SU', 'S6')])
        for shown, want in (('ru', ('Скипетр святыни (Shrine Sceptre)', 'Храмовый скипетр (Shrine Sceptre)')), ('en', ('Shrine Sceptre',) * 2),
                            ('pt', ('Cetro do Santuário (Shrine Sceptre)', 'Cetro do Altar (Shrine Sceptre)'))):
            rows = {r['name']: r['base'] for v in buildplan.class_uniques(cat, shown=shown).values() for r in v}
            self.assertEqual(rows, {'Длань Спящего (Palm of the Dreamer)': want[0], 'Священное пламя (Sacred Flame)': want[1], 'Зз (Zz)': None}, shown)

    def test_page_of_another_language(self):
        """Имя другой записи без пары (база надетого предмета) — именем той же записи на языке страницы, а своего у неё нет — именем базы."""
        cat = two_names()
        for lang, want in (('pt', ['Cetro do Altar', 'Cetro do Santuário']), ('de', ['Schreinzepter'] * 2), ('en', ['Shrine Sceptre'] * 2)):
            names = i18n.Names(lang, cat)
            self.assertEqual([names.of(x) for x in ('Храмовый скипетр', 'Скипетр святыни')], want, lang)

    def test_the_game_itself(self):
        """Настоящий каталог: предмет с каждым из имён узнаётся своей базой и зовётся тем, что на нём стоит, а на странице другого языка —
        именем своей записи; план с каждым из имён показан и понят так же, как с нынешним."""
        cat = catalogue()
        if not cat or not any((p.get('basesOther') for p in (cat.get('lang') or {}).values())):
            self.skipTest('баз с несколькими именами в каталоге нет')
        itemcopy.use_catalog(cat)
        facts = lambda title, cls: gamedata.with_facts(cat, {'steps': [{'id': 'a'}], 'slots': [{'id': 's', 'name': 'Место', 'wear': [{'classes': [cls]}]}],   # noqa: E731
                                                             'goals': [{'id': 'g', 'slot': 's', 'title': title}]})['goals'][0]
        # что программа знает о цели, кроме самих слов
        known = lambda title, cls: {k: v for k, v in facts(title, cls).items() if k != 'title'}                                          # noqa: E731
        seen = 0
        for lang, pack in cat['lang'].items():
            for en, more in (pack.get('basesOther') or {}).items():
                client = Client(cat, lang) if lang in cat['lang'] else None
                for rid, base in basepick.rows(cat, en):
                    if base['class'] not in client.classes:
                        continue
                    own = next((x for x, ids in more.items() if rid in ids), pack['bases'][en])
                    item = itemcopy.identify(cat, itemcopy.parse(client.copy(base)))
                    self.assertEqual((item['base'], item['base_en']), (own, en), lang)
                    self.assertEqual({x: basepick.name_on(cat, x, item) for x in cat['lang']},
                                     {x: own if x == lang else basepick.own_name(cat, x, basepick.of_item(cat, item)) for x in cat['lang']}, (lang, own))
                    title = '%s (%s)' % (pack['bases'][en], en)
                    goal = facts(title, base['class'])
                    self.assertTrue(slotwear.fits(goal, item), (lang, own))
                    for more_ in ('', ': слово'):
                        former = '%s (%s)%s' % (own, en, more_)
                        self.assertEqual(gamedata.title_now(cat, former, item=True), title + more_, lang)
                        # набрано в редакторе, ещё не переписано: понято так же
                        self.assertEqual(known(former, base['class']), known(title + more_, base['class']), (lang, former))
                    seen += 1
        self.assertGreater(seen, 0)


    def test_every_page_says_what_stands_on_the_item(self):
        """Где назван предмет в руках — «Крафт», окно ресурса, возможные свойства, строка рук, — стоит имя с него самого, а не имя падающей
        записи; на странице другого языка — имя той же записи."""
        cat, seen = catalogue(), 0
        if not cat or not cat.get('craft'):
            self.skipTest('каталог данных игры не собран')
        itemcopy.use_catalog(cat)
        for lang, pack in cat['lang'].items():
            for en, more in (pack.get('basesOther') or {}).items():
                for own, rid in ((x, ids[0]) for x, ids in more.items() if ids and lang != 'zh-Hant'):          # страниц на китайском нет
                    base = cat['bases'][rid]
                    item = itemcopy.identify(cat, itemcopy.parse(Client(cat, lang).copy(base)))
                    for page in (lang, 'ru', 'pt'):
                        want, game = own if page == lang else basepick.own_name(cat, page, base), craftplan.Game(cat, page)
                        desk, window = types.SimpleNamespace(cat=cat, game=game), mock.MagicMock(cat=cat, lang=page)
                        pair = i18n.game_name(want, en, page)
                        self.assertEqual((str(game.base_name(base)), str(craftdesk.Desk.worn_base(desk, item))), (pair, pair), (page, own))
                        self.assertEqual(modsref.block(cat, item, page)['base'], want, (page, own))
                        self.assertEqual(invest.Words.item_row(window, {'item': item, 'slot': 's', 'key': 's', 'sure': True})['title'], want, (page, own))
                        seen += 1
                    self.assertEqual(hands.item_name(cat, item), basepick.name_on(cat, 'ru', item), own)
        self.assertGreater(seen, 0)
        for x, want in (({'base': 'Булава', 'cls_id': 'One Hand Mace'}, 'Булава'), ({'rarity': 'unique', 'name': 'Гибель', 'base_en': 'Zz'}, 'Гибель')):
            self.assertEqual(hands.item_name(cat, x), want)


class OtherNamesPlanTest(unittest.TestCase):
    """Билд, записанный прежней программой с именем записи, что не падает: «Скипетр святыни (Shrine Sceptre): с духом»."""
    ROUTE = {'id': 'r', 'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}, {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'}]}
    STAGES = [{'id': 'start', 'name': 'Кампания', 'kind': 'dex_int_armour', 'attrs': [], 'stats': {'order': ['life'], 'sum': [], 'tie': []}}]

    def setUp(self):
        self.cat = catalogue()
        ru = ((self.cat or {}).get('lang') or {}).get('ru') or {}
        self.en = next((en for en, more in (ru.get('basesOther') or {}).items() if any(more.values())), None)
        if not self.en or not self.cat.get('stats'):
            self.skipTest('баз с несколькими русскими именами в каталоге нет')
        self.now, self.former = ru['bases'][self.en], next(x for x, ids in ru['basesOther'][self.en].items() if ids)
        self.bases = {basepick.own_name(self.cat, 'ru', b): b for _i, b in basepick.rows(self.cat, self.en)}
        itemcopy.use_catalog(self.cat)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(mock.patch('time.time', lambda: 1797794000.0))            # две программы отвечают в один и тот же миг

    def start(self, name, goals=None):
        """Программа с планом, где база записана именем name (или с целями goals); план лежит в своей папке."""
        root = self.root / str(len(list(self.root.iterdir())))
        root.mkdir()
        goals = goals or [{'id': 'base', 'slot': 'weapon', 'title': '%s (%s): с духом' % (name, self.en), 'need': 'clearfell'}]
        for file, data in (('plan.json', {'version': 2, 'route': 'route.json', 'build': 'build.json'}), ('route.json', self.ROUTE)):
            (root / file).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        self.file = root / 'build.json'
        self.file.write_text(buildplan.render_sections(planlib.empty_build('проба', 'r'), {'stages': self.STAGES, 'goals': goals}), encoding='utf-8')
        (root / 'Client.txt').write_text(test_invest.LOG, encoding='utf-8')
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', backup_dir=root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        self.assertIsNone(app.plan_error)
        return app

    def same(self, a, b, what):
        """Ответы двух программ равны во всём, кроме отпечатка файлов и папки плана."""
        def clean(x):
            if isinstance(x, dict):
                return {k: clean(v) for k, v in x.items() if k != 'stamp'}
            return [clean(v) for v in x] if isinstance(x, (list, tuple)) else here.sub('', str(x)) if isinstance(x, (str, Path)) else x
        here = re.compile(re.escape(str(self.root)) + r'.\d+')
        a, b = clean(a), clean(b)
        self.assertEqual({k: (a.get(k), b.get(k)) for k in {*a, *b} if a.get(k) != b.get(k)}, {}, what)

    def test_the_plan_works_like_one_written_today(self):
        old, new = self.start(self.former), self.start(self.now)
        old_file, before = self.root / '0' / 'build.json', (self.root / '0' / 'build.json').read_bytes()
        title = '%s (%s): с духом' % (self.now, self.en)
        self.assertIn(self.former, before.decode('utf-8'))
        for app in (old, new):
            self.assertEqual([g['title'] for g in app.plan['goals'] if g['id'] == 'base'], [title])
            self.assertEqual([g['title'] for g in app.plan_parts()['build']['goals']], [title])
        for lang in ('ru', 'pt'):
            self.same(json.loads(old.view_json(lang)), json.loads(new.view_json(lang)), lang)
            self.same(old.build_view(lang), new.build_view(lang), lang)
        self.assertNotIn(self.former, json.dumps(old.view_json('ru'), ensure_ascii=False))
        self.assertEqual(old_file.read_bytes(), before)                  # файл плана от этого не переписан
        # предмет с любым из имён — это база плана, и в обоих планах одинаково
        for name, base in self.bases.items():
            text, rows = Client(self.cat, 'ru').copy(base), []
            for app in (old, new):
                self.assertTrue(app.take_copy(text, ts=100.0), name)
                rows.append(app.view()['copy']['rows'])
                row = next(r for r in rows[-1] if r['slot'] == 'weapon')
                self.assertEqual((row['base']['to'], row['base']['byName']), ('base', True), name)
                self.assertTrue(app.wear({'row': row['row']}), name)
                worn = [h['base']['have'] for h in json.loads(app.view_json('ru'))['holders'] if h['id'] == row['row']]
                self.assertEqual([(g['title'], g['urgency']) for g in worn], [(title, 'done')], name)
            # совет о крафте считается в фоне: после надевания одна программа его уже знает, другая ещё нет
            self.same(*({r['row']: dict(r, answer=None, craftLine=None) for r in x} for x in rows), name)
        # записывает цели автор — в файле нынешнее имя
        with old.cond:
            ok, problems = old.save_build({'goals': old.plan_parts()['build']['goals']})
        self.assertTrue(ok, problems)
        self.assertIn(title, old_file.read_text(encoding='utf-8'))
        self.assertNotIn(self.former, old_file.read_text(encoding='utf-8'))


class ForgedPlanTest(unittest.TestCase):
    """План ищет кованую базу, герой нашёл обычную, из которой её куют: окно F2 и «Верстак» говорят «ОСТАВИТЬ» и кто она для плана."""
    STAGES = [dict(OtherNamesPlanTest.STAGES[0], kind='str_armour', stats={'order': ['life'], 'sum': ['res_fire', 'res_cold'], 'tie': []})]
    start, ROUTE = OtherNamesPlanTest.start, OtherNamesPlanTest.ROUTE

    def setUp(self):
        self.cat = cat = catalogue()
        lot = [b for b in (cat or {}).get('bases', {}).values() if basepick.made(b) and basepick.real(b) and b['class'] == 'Body Armour'
               and 'str_armour' in b['tags']]
        if not lot or not cat.get('stats') or not cat.get('craft'):
            self.skipTest('каталог данных игры не собран')
        self.goal = max(lot, key=lambda b: (b['level'], b['name']))
        self.own = basepick.plain(cat, self.goal)
        self.other = max((b for b in cat['bases'].values() if b['tags'] == self.own['tags'] and b['name'] != self.own['name']
                          and basepick.real(b) and not basepick.made(b)), key=lambda b: (b['level'], b['name']))
        itemcopy.use_catalog(cat)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_the_find_is_kept(self):
        client = Client(self.cat, 'ru')
        strong = lambda b: client.item(b['name'], 'rare', 'IncreasedLife', 'FireResistance', 'ColdResistance')      # noqa: E731
        app = self.start(None, [{'id': 'made', 'slot': 'body', 'title': gamedata.base_title(self.cat, self.goal['name']), 'need': 'clearfell'}])
        words, less = 'база для рунной ковки', 'хуже на 34%'

        def ask(text, ts, lang='ru'):
            """Ответ окна (слово, причина) и кто предмет для плана; «Верстак» говорит то же."""
            self.assertTrue(app.take_copy(text, ts=ts))
            cp = json.loads(app.view_json(lang))['copy']
            table, said = json.loads(app.craft_json(lang))['table'], cp['answer']
            block = table.get('own') or table['found']
            self.assertEqual((block['kind'], block['why']), (said['kind'], said['why']))
            return (said['kind'], said['why']), cp['rows'][0]['base']['forge']

        def wear(b, ts):
            self.assertTrue(app.take_copy(strong(b), ts=ts))
            self.assertTrue(app.wear({'row': app.view()['copy']['rows'][0]['row']}))

        wear(self.other, 100.0)
        white = client.copy(self.own)
        self.assertEqual(ask(white, 200.0), (('keep', '%s · %s' % (words, less)), words))
        self.assertEqual(ask(white, 201.0, 'en'), (('keep', 'base for Runeforging · 34% worse'), 'base for Runeforging'))
        (kind, why), forge = ask(client.copy(self.other), 202.0)
        self.assertEqual((kind, words in why, forge), ('sell', False, None))
        # надета она сама: куют её, вторая не нужна — и окно надетого говорит, что это за база
        wear(self.own, 300.0)
        (kind, why), forge = ask(white, 301.0)
        self.assertEqual((kind, words in why, forge), ('sell', False, words))
        self.assertEqual(ask(strong(self.own), 302.0)[1], words)
        # выковано: обычная больше не нужна
        wear(self.goal, 400.0)
        (kind, why), forge = ask(white, 401.0)
        self.assertEqual((kind, words in why, forge), ('sell', False, None))


if __name__ == '__main__':
    unittest.main()
