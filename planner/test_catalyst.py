# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Катализаторы (catalyst): что они поднимают на кольце и амулете, до скольких, и какой из них зовут надетому.
Запуск: python -X utf8 -m unittest planner.test_catalyst"""
import json
import math
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import basepick  # noqa: E402
import catalyst  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import itemtext  # noqa: E402
import test_craftworn  # noqa: E402
from test_craftrunes import BOLT, COLD, FIRE  # noqa: E402
from test_modeffect import MARK  # noqa: E402

CATALOG = Path(HERE).parent / 'catalog'
LIFE, ALL, ES = 'base_maximum_life', 'base_resist_all_elements_%', 'base_maximum_energy_shield'
RES = {'fire': 'base_fire_damage_resistance_%', 'cold': 'base_cold_damage_resistance_%', 'lightning': 'base_lightning_damage_resistance_%'}
WORD = {'life': 'Здоровье', 'fire': 'Огонь', 'cold': 'Холод'}


class RuleTest(unittest.TestCase):
    """Правило игры — на копиях предметов, какие пишет клиент."""

    @classmethod
    def setUpClass(cls):
        if not (CATALOG / 'data' / 'current.txt').is_file():
            raise unittest.SkipTest('каталог данных игры не собран')
        cls.cat = gamedata.load(CATALOG / 'data')
        itemcopy.use_catalog(cls.cat)

    def thing(self, base, *rows, told=None, own=(), lang='ru', rarity='rare', short=False, below=()):
        """Предмет на базе base. rows — [(ключ строки, бросок, от, до, её метка или None)], own — такие же свои у базы, told — (катализатор,
        процент): у подробной копии он — в заголовках строк с его меткой, у простой (short) — уже в числах."""
        say, tag, q = itemtext.Client(self.cat, lang), catalyst.KINDS[told[0]] if told else None, told[1] if told else 0

        def lines(key, roll, lo, hi, mark, head):
            up = q if mark == tag and tag else 0
            v = itemstats.share_line(self.cat, key, roll, 1 + up / 100.0) if short else roll
            show = lambda *_a: '%g' % v if short else '%g(%g-%g)' % (v, lo, hi)          # noqa: E731
            head += ' — ' + WORD[mark] if mark and lang == 'ru' else ''
            return ['{ %s%s }' % (head, MARK[lang].replace('{0}', '%g' % up) if up and not short else '')] + itemstats.write_line(
                self.cat, key, [(lo, hi)], lang, own=True, say=show)[0].split('\n')
        base = basepick.named(self.cat, base)
        text = say.text(base, rarity, None, [[x for r in own for x in lines(*r, say.say['implicit'])] or say.own(base),
                                             [x for r in rows for x in lines(*r, say.say['prefix'].replace('{0}', 'Zz'))], list(below)])
        if told:
            word = catalyst.WORDS[lang][list(catalyst.KINDS).index(told[0])]
            text = text.replace(itemtext.SEP, '%s%s: +%d%% (augmented)%s' % (itemtext.SEP, word, q, itemtext.SEP), 1)
        item = itemcopy.parse(itemtext.short(text) if short else text)
        self.assertIsNotNone(item, text)
        itemcopy.identify(self.cat, item)
        return item

    @staticmethod
    def said(item):
        return [v for m in item['mods'] for vs in m['values'] for v in vs]

    def test_the_table_is_the_games(self):
        """Каждый катализатор — вещь игры, его метка — та же, что у «Очищенного» для самоцветов, а слова о качестве есть у каждого клиента."""
        jewel = self.cat['jewels']['catalysts']
        self.assertEqual({'Refined ' + name: tag for name, tag in catalyst.KINDS.items()}, {name: x['tag'] for name, x in jewel.items()})
        self.assertLessEqual(set(catalyst.KINDS), set(self.cat['lang']['ru']['bases']))
        self.assertEqual(set(catalyst.WORDS), set(self.cat['lang']))
        for lang, words in catalyst.WORDS.items():
            quality = next(w for w, what in self.cat['lang'][lang]['props'].items() if what == 'quality')
            self.assertEqual((len(set(words)), [w for w in words if not w.startswith(quality)]), (len(catalyst.KINDS), []), lang)

    def test_tags_by_the_numbers_are_the_games(self):
        """Простая копия меток не пишет. По числам свойства они те же, что назвала ему игра, — у всего, что бывает на кольце и амулете."""
        src = CATALOG / 'sources' / self.cat['version'] / 'mods.json'
        if not src.is_file():
            self.skipTest('нет исходных таблиц игры (catalog/sources)')
        raw, say, seen = json.loads(src.read_text(encoding='utf-8')), itemtext.Client(self.cat, 'ru'), 0
        ring = basepick.named(self.cat, 'Ruby Ring')
        recs = [(m['id'], fam, m['vals']) for fam in self.cat['mods'].values() for m in fam['mods'] if any(w and t in ('ring', 'amulet') for t, w in m.get('on') or ())]
        recs += [(mid, self.cat['implicits'][mid], self.cat['implicits'][mid]['vals']) for b in self.cat['bases'].values() if b['class'] in catalyst.CLASSES
                 for mid in b.get('implicits') or () if mid in self.cat['implicits']]
        for mid, rec, vals in recs:
            item = itemcopy.parse(itemtext.short(say.text(ring, 'rare', None, [['{ %s }' % say.say['prefix'].replace('{0}', 'Zz')] + say.lines(rec, vals)])))
            itemcopy.identify(self.cat, item)
            real = set(raw[mid].get('implicit_tags') or ()) & set(catalyst.KINDS.values())
            self.assertEqual(set().union(*(catalyst.tags_of(self.cat, item, m) for m in item['mods'])), real, (mid, [m['lines'] for m in item['mods']]))
            seen += 1
        self.assertGreater(seen, 300)
        for gid, tag in (('global_armour_evasion_energy_shield_+%', 'defences'), ('strength_+%', 'attribute')):        # сущность и очернённое амулета
            self.assertEqual(catalyst.tags_of(self.cat, *self.first(self.thing('Bloodstone Amulet', (gid, 10, 8, 12, None), short=True))), {tag}, gid)

    @staticmethod
    def first(item):
        return item, item['mods'][-1]

    def test_who_takes_a_catalyst(self):
        """Кольцо, амулет и «Цепкая кольчуга» — да; пояс, колчан, шлем и прочий доспех — нет; осквернённому кольцу — уже нет."""
        got = {b: catalyst.takes(self.cat, self.thing(b)) for b in ('Ruby Ring', 'Bloodstone Amulet', 'Grasping Mail', 'Rawhide Belt', 'Hunter Hood', 'Smuggler Coat')}
        self.assertEqual([b for b, yes in got.items() if yes], ['Ruby Ring', 'Bloodstone Amulet', 'Grasping Mail'])
        self.assertFalse(catalyst.takes(self.cat, dict(self.thing('Ruby Ring'), corrupted=True)))
        self.assertFalse(catalyst.takes(self.cat, None))

    def test_the_quality_is_read_in_every_language(self):
        """Строка «Качество (…)» любого клиента: вид и процент; числа копии — уже с ним, и с полным делать нечего."""
        for lang in self.cat['lang']:
            for name, tag in catalyst.KINDS.items():
                item = self.thing('Ruby Ring', (LIFE, 95, 85, 99, 'life'), told=(name, 20), lang=lang, short=True)
                self.assertEqual(catalyst.quality(self.cat, item), (tag, 20), (lang, name))
            item = self.thing('Ruby Ring', (LIFE, 95, 85, 99, 'life'), told=('Flesh Catalyst', 20), lang=lang)
            self.assertEqual(self.said(item)[-1], 114, lang)
            self.assertIsNone(catalyst.grown(self.cat, item, 'Flesh Catalyst'), lang)
        self.assertEqual(catalyst.quality(self.cat, self.thing('Ruby Ring')), (None, 0))

    def test_rings_of_the_ladder(self):
        """Свои свойства баз на вещах лестницы с 20% качества (декабрь 2026) — больше, чем база даёт сама. «Ко всем стихиям» растёт от любой из них."""
        for base, key, lo, hi, roll, name, shown in (
                ('Prismatic Ring', ALL, 7, 10, 10, "Xoph's Catalyst", 12), ('Topaz Ring', RES['lightning'], 20, 30, 26, "Esh's Catalyst", 31),
                ('Topaz Ring', RES['lightning'], 20, 30, 29, "Esh's Catalyst", 34), ('Sapphire Ring', RES['cold'], 20, 30, 29, "Tul's Catalyst", 34),
                ('Ruby Ring', RES['fire'], 20, 30, 29, "Xoph's Catalyst", 34), ('Vitalic Ring', 'maximum_life_+%', 4, 6, 6, 'Flesh Catalyst', 7),
                ('Stellar Amulet', 'additional_all_attributes', 5, 7, 7, 'Adaptive Catalyst', 8)):
            for short in (False, True):
                with self.subTest(base=base, roll=roll, short=short):
                    item = self.thing(base, own=[(key, roll, lo, hi, None)], short=short)
                    self.assertEqual(self.said(catalyst.grown(self.cat, item, name)), [shown])
        ring = self.thing('Prismatic Ring', own=[(ALL, 10, 7, 10, None)])
        self.assertEqual([n for n in catalyst.KINDS if catalyst.grown(self.cat, ring, n)], ["Xoph's Catalyst", "Tul's Catalyst", "Esh's Catalyst"])

    def test_the_fraction_is_dropped(self):
        """Два уровня умений и с 20% — два: ради одного такого свойства катализатор не зовут. С 40% кольца Разлома три — это четыре."""
        level = 'minion_skill_gem_level_+' if 'minion_skill_gem_level_+' in self.cat['lang']['ru']['stats'] else next(
            k for k in self.cat['lang']['ru']['stats'] if k.startswith('minion') and k.endswith('gem_level_+'))
        self.assertIsNone(catalyst.grown(self.cat, self.thing('Bloodstone Amulet', (level, 2, 1, 3, None), short=True), 'Necrotic Catalyst'))
        breach = catalyst.grown(self.cat, self.thing('Breach Ring', (level, 3, 1, 3, None), short=True), 'Necrotic Catalyst')
        self.assertEqual(self.said(breach)[-1], 4)

    def test_another_kind_replaces_the_old_one(self):
        """Катализатор другого вида снимает прежнее качество: здоровье снова — каким брошено, растёт огонь; строка о качестве одна."""
        rows = (LIFE, 95, 85, 99, 'life'), (RES['fire'], 38, 36, 40, 'fire')
        for short in (False, True):
            with self.subTest(short=short):
                item = self.thing('Prismatic Ring', *rows, told=('Flesh Catalyst', 20), own=[(ALL, 9, 7, 10, None)], short=short)
                self.assertEqual(self.said(item), [9, 114, 38])
                new = catalyst.grown(self.cat, item, "Xoph's Catalyst")
                self.assertEqual(self.said(new), [10, 95, 45])
                self.assertEqual((catalyst.quality(self.cat, new), self.said(item)), (('fire', 20), [9, 114, 38]))        # сама вещь — прежняя
                text = [p['text'] for p in new['plain'] if 'Качество' in p['text']]
                self.assertEqual(text, ['Качество (свойства урона от огня): +20%'])
                self.assertEqual(itemstats.passport(self.cat, new)['props']['quality'], 20)
                self.assertIn('45', new['mods'][-1]['lines'][0])

    def test_a_partial_quality_is_filled(self):
        """Качества 12% — зовут до полных; число считается от броска, а не от уже поднятого."""
        for short in (False, True):
            item = self.thing('Ruby Ring', (LIFE, 95, 85, 99, 'life'), told=('Flesh Catalyst', 12), short=short)
            self.assertEqual((self.said(item)[-1], self.said(catalyst.grown(self.cat, item, 'Flesh Catalyst'))[-1]), (106, 114))
            self.assertIsNone(catalyst.grown(self.cat, item, 'Neural Catalyst'))            # маны на кольце нет

    def test_the_header_of_the_copy_is_the_law(self):
        """Метки подробной копии — слово самой игры: у уникальных свойств они бывают и не те, что обычно у таких чисел."""
        item = self.thing('Ruby Ring', (LIFE, 95, 85, 99, 'cold'))
        self.assertEqual(catalyst.tags_of(self.cat, *self.first(item)), {'cold'})
        self.assertEqual(self.said(catalyst.grown(self.cat, item, "Tul's Catalyst"))[-1], 114)

    def test_the_limit_of_the_item(self):
        """Полное качество — 20%; кольца Разлома и Сущность Разлома поднимают предел, но не выше 50%."""
        more = ('local_maximum_quality_+', 20, 20, 20, None)
        got = [catalyst.limit(self.cat, self.thing(b, *rows, short=True)) for b, rows in (
            ('Ruby Ring', ()), ('Breach Ring', ()), ('Refined Breach Ring', ()), ('Ruby Ring', (more,)), ('Breach Ring', (more,)))]
        self.assertEqual(got, [20, 40, 45, 40, 50])

    def test_where_they_come_from(self):
        """Место — именами клиента на каждом языке."""
        for lang in self.cat['lang']:
            text = str(i18n.render(catalyst.where(craftplan.Game(self.cat, lang)), lang))
            self.assertRegex(text, r'.+ · .+', lang)
            self.assertEqual('Breach (' in text or 'Genesis Tree (' in text, False, (lang, text))
        self.assertEqual(str(i18n.render(catalyst.where(craftplan.Game(self.cat, 'ru')), 'ru')), 'Разлом (Breach) · Дерево зарождения (The Genesis Tree)')


class StepTest(test_craftworn.Case):
    """Шаг надетому — итогом героя (test_craftworn: 81 уровень, карты 82-го, уклонение)."""

    def worth(self, name, item=None):
        """Во сколько раз (логарифмом) герой живучее с катализатором name на вещи: счётом самого Desk. None — вещи он ничего не даёт."""
        new = catalyst.grown(self.cat, item or self.worn, name)
        return None if new is None else self.d.alive({self.key: new}) - self.d.alive()

    def test_the_best_for_the_hero_is_called(self):
        """Из всех тринадцати — тот, с которым герой сильнее; в шаге — готовая вещь, что вырастет и до скольких качество."""
        self.own('ring', ring=self.ring((FIRE, 4, 22), (BOLT, 7, 38), ('life', 8, 130)))
        got = {n: x for n in catalyst.KINDS for x in [self.worth(n)] if x is not None}
        self.assertGreater(len(got), 2)
        best = max(got, key=got.get)
        s = catalyst.step(self.d, self.key, self.worn)
        self.assertEqual((s['act'], s['uses'], s['sure'], s['p'], s['side']), ('catalyst', [best], True, 1.0, None))
        self.assertEqual(catalyst.quality(self.cat, s['after']), (catalyst.KINDS[best], 20))
        self.assertAlmostEqual(self.d.alive({self.key: s['after']}) - self.d.alive(), got[best])
        self.assertRegex(test_craftworn.said(s['label']), r'^[^\d]+ \d+ → \d+')
        self.assertEqual(test_craftworn.said(s['note']), 'качество 0 → 20%')
        self.assertIsNone(catalyst.step(self.d, self.key, s['after']))              # полное — больше не зовут

    def test_no_more_than_the_limit_is_promised(self):
        """Сопротивление сверх предела герою ничего не даёт: в подписи — предел, а не сумма свойств."""
        self.own('ring', ring=self.ring((FIRE, 6, 32), (COLD, 8, 45)), helmet=self.piece('helmet', (FIRE, 5, 30), (COLD, 7, 40), ('life', 12, 215), evasion=300))
        self.assertEqual(self.d.totals()[1][COLD], 75)
        s = catalyst.step(self.d, self.key, self.worn)
        then = self.d.totals({self.key: s['after']})[0]
        numbers = [int(x) for x in test_craftworn.said(s['label']).replace('%', '').split() if x.isdigit()]
        self.assertTrue(max(then[FIRE], then[COLD]) > 75 >= max(numbers), (then[FIRE], then[COLD], s['uses'], numbers))

    def test_the_damage_weighs_as_much(self):
        """Урон героя весит столько же, сколько выживаемость; а выживаемость ради него не отдают."""
        self.own('ring', ring=self.ring((FIRE, 4, 22), (BOLT, 7, 38), ('life', 8, 130)))
        real, hot = craftdesk.Desk.ask_measure, catalyst.grown(self.cat, self.worn, "Xoph's Catalyst")['mods']
        line = {'id': herostats.DAMAGE, 'rel': 30, 'worth': math.log(1.3), 'delta': 1}

        def ask(d, what, *args, **more):
            return (dict(line) if args[1]['mods'] == hot else None) if what == 'dealt' else real(d, what, *args, **more)
        with mock.patch.object(craftdesk.Desk, 'ask_measure', ask):
            s = catalyst.step(self.d, self.key, self.worn)
            self.assertEqual(s['uses'], ["Xoph's Catalyst"])
            self.assertIn('урон +30%', test_craftworn.said(s['label']))
            alive = craftdesk.Desk.alive
            with mock.patch.object(craftdesk.Desk, 'alive', lambda d, world=None: alive(d, world) - (0.2 if world and world[self.key]['mods'] == hot else 0)):
                self.assertNotEqual((catalyst.step(self.d, self.key, self.worn) or {}).get('uses'), ["Xoph's Catalyst"])

    def test_when_there_is_nothing_to_call(self):
        """Молчит: осквернённой вещи, поясу, в кампании, герою без посчитанного итога и ради меньшего, чем процент."""
        self.own('ring', ring=self.ring((FIRE, 4, 22), (BOLT, 7, 38), ('life', 8, 130)))
        self.assertIsNotNone(catalyst.step(self.d, self.key, self.worn))
        self.assertIsNone(catalyst.step(self.d, self.key, dict(self.worn, corrupted=True)))
        self.assertIsNone(catalyst.step(self.d, self.d.keys['belt'], self.d.worn[self.d.keys['belt']]['item']))
        for where, what, new in ((craftplan, 'MAPS_FROM', 99), (invest, 'LEAST', 0.5), (craftdesk.Desk, 'weighs', lambda _d: False)):
            with mock.patch.object(where, what, new):
                self.assertIsNone(catalyst.step(self.d, self.key, self.worn), what)


if __name__ == '__main__':
    unittest.main()
