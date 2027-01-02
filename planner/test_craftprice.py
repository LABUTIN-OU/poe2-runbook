# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Весь крафт — итогом героя (слово автора 30.12.2026, 21:21): пользу свойства у находки, белой базы и в счёте пути даёт итог героя
(craftcore.Core.priced), а не место в списке слота; чего он не видит — дух, скорость бега, ячейки оберегов — стоит у всех планов одинаково
(herostats.common). Урон героя не посчитан — судят списки плана, как прежде.
Запуск: python -X utf8 -m unittest planner.test_craftprice"""
import copy
import gc
import math
import os
import sys
import unittest
import weakref
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import flaskplaces  # noqa: E402
import herostats  # noqa: E402
import toughness  # noqa: E402
import test_craftworn as tw  # noqa: E402
import test_pobcount as tp  # noqa: E402
from test_craftrunes import BOLT, COLD, FIRE  # noqa: E402

CELLS = flaskplaces.CELLS


class PriceTest(tw.Case):
    """Находка и белая база у героя, чей урон программа считает (test_craftworn.Case)."""

    def find(self, *mods):
        """Найденное кольцо и Desk, которым ему отвечает окно."""
        d = self.own(ring=self.ring((BOLT, 6, 32), ('life', 8, 130)))
        it = copy.deepcopy(self.worn)
        for m in mods:
            it = self.core.put(it, m, low=True)
        return d, it

    def lines(self, core, item):
        return [(rec, g) for side in 'PS' for rec, g in core.side_lines(self.slot, self.key, item, side) if g.get('new') is not None]

    def test_a_find_is_priced_by_the_hero(self):
        """Строка находки полезна, когда герой с ней сильнее хоть на процент, что бы ни искал список слота; белая база — тоже."""
        d, _it = self.find()
        white = d.white_of(self.worn['base_en'])
        core = d.for_white('ring', self.key, white).core
        self.assertEqual((core.priced, core.own, self.core.own), (True, False, True))
        got = self.lines(core, white)
        self.assertGreater(len(got), 20)
        for rec, g in got:
            raw = core.cmp('ring', self.key, g['new'], white, seen=core.d.gauge)['whole']['raw']
            self.assertEqual(g['cls'] == 1, raw[2] >= craftcore.LEAST, (rec['id'], raw))
            if g['cls'] == 1:
                self.assertAlmostEqual(g['amount'], raw[2], 9)

    def test_the_short_count_prices_the_same(self):
        """Ядро окна и счёт пути складывают пользу свойства из строк сравнения (brief, _swiftly), а польза, её название и слово о вещи — те же, что у
        сравнения предмета целиком. Само сравнение ядро окна считает, только когда его спросят (full_of)."""
        d, _it = self.find()
        for slot in ('ring', 'gloves', 'body', 'belt'):
            key = d.keys[slot]
            worn = d.worn[key]['item']
            white = d.white_of(worn['base_en'])
            core, fast = (craftcore.Core(d.for_white(slot, key, white), (), memo={}) for _n in range(2))
            fast.brief = True
            want = core.want_of(slot)
            capped = [s for s in want if s in core.caps and s not in core.late]
            rows = [(rec, g) for side in 'PS' for rec, g in core.side_lines(slot, key, white, side) if g.get('new') is not None]
            self.assertGreater(len(rows), 10, slot)
            for rec, g in rows:
                new, m = g['new'], g['new']['mods'][-1]
                whole = core._by_hero(slot, key, new, white, (new, white), None, want, capped)
                short = fast.gain(slot, key, new, white)
                named = lambda c, x: c.line_stat(slot, x['stats'], d._touched(new, m), new, m) if x['cls'] else None      # noqa: B023, E731
                self.assertEqual((g['cls'], named(core, g)), (whole['cls'], named(core, whole)), (slot, rec['id']))
                self.assertEqual((short['cls'], named(fast, short)), (whole['cls'], named(core, whole)), (slot, rec['id']))
                self.assertAlmostEqual(g['amount'], whole['amount'], 6, (slot, rec['id']))
                self.assertAlmostEqual(short['amount'], whole['amount'], 6, (slot, rec['id']))
                self.assertEqual(core.versus(slot, key, new, worn), fast.versus(slot, key, new, worn), (slot, rec['id']))
            # строка самой вещи: что она даёт против неё же без строки
            for n in range(len(worn['mods'])):
                g, off = core.gives(slot, key, worn, n), core.off(worn, n)
                if worn['mods'][n].get('kind') == 'explicit':
                    self.assertTrue(craftcore.one_line(worn, off), (slot, n))
                    self.assertAlmostEqual(g['amount'], core._by_hero(slot, key, worn, off, (worn, off), None, want, capped)['amount'], 6, (slot, n))
            # качество, вставка и другая база — разница самого предмета, а не строки
            for other in (dict(worn, props=dict(worn.get('props') or {}, quality=7)), dict(worn, base_en='Другая'), copy.deepcopy(worn)):
                self.assertFalse(craftcore.one_line(worn, other), slot)
                self.assertFalse(craftcore.one_line(core.off(other, 0), worn), slot)
            g = next(g for _r, g in rows if g['cls'] == 1)
            self.assertIsNone(g['res'])
            self.assertTrue(craftcore.full_of(g)['lines'])
            self.assertIs(craftcore.full_of(g), g['res'])
        # память короткого счёта лежит в памяти самого Desk: с нею её и убирают
        f = d.for_white('ring', d.keys['ring'], d.white_of(d.worn[d.keys['ring']]['item']['base_en']))
        self.assertTrue(f.core.side_lines('ring', d.keys['ring'], f.white_of(d.worn[d.keys['ring']]['item']['base_en']), 'S'))
        self.assertTrue(any(m for x in f._memo['swift'].values() for m in x['core'].values()))
        craftpath.release(f)
        self.assertFalse(any(m for x in f._memo['swift'].values() for m in x['core'].values() if isinstance(m, dict)))

    def test_a_finished_count_leaves_only_its_answer(self):
        """Счёт пути кончился — в памяти его ответ, и только: сам счёт (копия Desk, её ядро и короткий счёт ядра, Core._twin) уходит сразу, не дожидаясь
        уборки памяти. До 01.01.2027 ответ держал его весь ради строк «было → стало» первого шага — по 16 МБ на вещь: теперь эти строки уже в
        ответе — и у слова раньше числа (over), и у самого числа."""
        d, it = self.find()
        found, real, seen = d.for_found('ring', self.key, it), craftpath._Count.dispose, []

        def dispose(ctx):
            seen.append([weakref.ref(x) for x in (ctx.desk, ctx.core, ctx.core._twin)])
            real(ctx)
        self.addCleanup(craftpath._STEP.clear)
        on = gc.isenabled()
        gc.disable()
        try:
            with mock.patch.object(craftpath, 'N_MAX', 40), mock.patch.object(craftpath._Count, 'dispose', dispose):
                for over in (0.0, None, 1.0):               # больше порога — число придёт следом; само число; не больше порога
                    craftpath._PATH.clear()
                    craftpath._EARLY.clear()
                    got = craftpath.chance(found.core, 'ring', self.key, it, self.worn, **({} if over is None else {'over': over}))
                    self.assertEqual(([r() for r in seen.pop()], got['p'] is None), ([None] * 3, over is not None), over)
        finally:
            if on:
                gc.enable()
        # строки шага — те же, что посчитало бы ядро окна
        lines = lambda res: [(ln['id'], ln.get('now'), ln.get('new')) for ln in res['lines']]      # noqa: E731
        aims, seen = [g for _rec, g in got['first']['aim']], found.core._gauge('ring', self.key, False)
        self.assertGreater(len(aims), 3)
        for g in aims:
            self.assertEqual(lines(craftcore.full_of(g)), lines(found.core.cmp('ring', self.key, g['new'], it, seen=seen)))

    def test_the_step_behind_is_told_too(self):
        """Строки «было → стало» есть и у шага за первым (then: кость на место снятого свойства, сущность после сферы) — и они в ответе сразу."""
        outcome = {'res': None, 'full': lambda: {'lines': ['строка']}}
        craftpath._told({'act': 'clear', 'aim': [], 'then': {'act': 'bone', 'aim': [({}, outcome)]}})
        self.assertEqual(outcome, {'res': {'lines': ['строка']}, 'full': None})
        craftpath._told(None)           # первого шага нет: путь не начался

    def test_without_the_damage_the_lists_speak(self):
        """Урон героя не посчитан: ядро — прежнее, по спискам."""
        with mock.patch.object(craftdesk.Desk, 'known', lambda d: False):
            d, _it = self.find()
            self.assertFalse(d.core.priced)
            self.assertIs(self.f, d)
            self.assertTrue(d.core.lists)
            white = d.white_of(self.worn['base_en'])
            self.assertFalse(d.for_white('ring', self.key, white).core.priced)

    def test_near_bases_are_told_apart_by_the_defence_of_the_stage(self):
        """Две чистые базы, с которыми герой почти такой же: лучше та, чей вид ближе к полю «Защита»."""
        d = self.own('gloves')
        core = d.for_white('gloves', self.key, d.white_of(self.worn['base_en'])).core
        with mock.patch.object(core, 'cmp', lambda *_a, **_k: {'verdict': 'same', 'lines': [{'cls': 'kind', 'id': 'kind', 'delta': 1}]}):
            self.assertEqual(core._settled('gloves', self.key, {'base': 'а'}, {'base': 'б'}, 'same'), 'better')
        self.assertEqual(core._settled('gloves', self.key, {'base': 'а'}, {'base': 'б'}, 'worse'), 'worse')


    def test_a_spare_line_does_not_forbid_the_craft(self):
        """Строка, от которой герою ноль, места уже стоила: итог и шанс это видят. У меры списка она по-прежнему запрещает крафт находки. Характеристику
        мусором не зовут нигде: требований камней итог не видит."""
        d, it = self.find()
        spare = lambda core, x: {(pl['text'], pl['verdict']) for ps in core.places('ring', self.key, dict(x, advanced=True), None).values() for pl in ps if pl['state'] == 'line' and not pl['cls']}      # noqa: E731
        with_mana = self.core.put(it, next(r for r in self.core.pool(it, 'P') if [x[0] for x in r.get('st') or ()] == ['base_maximum_mana']), low=True)
        with_dex = self.core.put(it, next(r for r in self.core.pool(it, 'S') if [x[0] for x in r.get('st') or ()] == ['additional_dexterity']), low=True)
        core, lists = d.for_found('ring', self.key, with_mana).core, d.core
        self.assertEqual({v for _t, v in spare(core, with_mana)}, {'loss'})
        self.assertEqual({v for _t, v in spare(core, with_dex)} - {'neutral'}, set())
        found = d.for_found('ring', self.key, with_mana)
        self.assertEqual(found.core.junk_sides('ring', self.key, with_mana), {'P'})
        for like in (True, False):          # почти такой же, как надетый, — крафту не запрет; хуже надетого — запрет
            with mock.patch.object(found, 'alike', lambda *_a, like=like: like):
                self.assertEqual((found.spoilt('ring', self.key, with_mana), craftpath.cond3_why(found.core, 'ring', self.key, with_mana) == 'places'), (not like, not like))
        with mock.patch.object(craftdesk.Desk, 'known', lambda d: False):
            lists = craftcore.Core(d, (), memo={})
            self.assertEqual(lists.priced, False)
            with mock.patch.object(d, 'core', lists), mock.patch.object(lists, 'places', lambda *_a: {'P': [{'verdict': 'loss'}], 'S': [{'verdict': 'free'}]}), \
                    mock.patch.object(d, 'alike', lambda *_a: True):
                self.assertEqual((lists.junk_sides('ring', self.key, with_mana), d.spoilt('ring', self.key, with_mana)), ({'P'}, True))

    def test_a_certain_step_goes_before_luck(self):
        """Строка владыки наверняка — раньше кости на удачу, чья средняя прибавка чуть больше; списку их разводит место стата."""
        d, _it = self.find()
        core = d.for_white('ring', self.key, d.white_of(self.worn['base_en'])).core
        step = lambda **k: dict({'act': 'bone', 'stage': 'once', 'top': 1, 'tier': 0, 'unknown': False}, **k)      # noqa: E731
        luck, sure = step(p=0.5, mean=0.1), step(p=1.0, mean=0.045, certain=True)
        self.assertIs(core.pick([luck, sure], 'rare'), sure)
        with mock.patch.object(core, 'priced', False):
            self.assertIs(core.pick([luck, sure], 'rare'), luck)

    def test_the_search_skips_a_base_that_starves_the_skills(self):
        """Базу, с которой умениям не хватит духа, «Поиск» не зовёт; годных нет вовсе — строка о том, что надето."""
        weak = {'ring': self.ring((BOLT, 1, 6))}        # слабое кольцо: лучше него найдётся многое
        d = self.own(**weak)
        was = d.find_of('ring', d.row_of('ring'))
        self.assertIn(was['state'], ('odds', 'sure'))
        for starves, state in ((lambda key, new: new.get('base_en') == self.worn['base_en'], None), (lambda *_a: True, 'nothing')):
            f = self.dress(**self.suit(**weak))
            with mock.patch.object(f, 'starves', starves):
                got = f.find_of('ring', f.row_of('ring'))
            if state:
                self.assertEqual((got['state'], got['base'], got['p']), (state, f.worn_base(f.worn[self.key]['item']), 0.0))
                self.assertTrue(got['icon'] is None or got['icon'])
            else:
                self.assertNotEqual((f._find_best.get('ring') or {}).get('en'), self.worn['base_en'])


class NamelessTest(tp.RealCase):
    """Свойство урона, которому в таблице статов имени нет («Добавляет от 1 до 12 урона от молнии к атакам», когда план о нём молчит)."""

    def test_it_is_worth_what_the_hero_gains(self):
        """Короткий счёт «Крафта» ценит его тем же итогом героя, что и сравнение вещи целиком, и зовёт «Уроном героя»: прежде звать было нечем, и польза
        выходила нулём."""
        self.wear(self.gloves(*self.WORN), 'gloves')
        self.meter()
        with self.app.cond:
            self.app.view('ru')
            d = self.app.desk_for('ru')
        key = d.keys['gloves']
        core, bare = d.for_worn('gloves', key).core, dict(d.worn[key]['item'], mods=[])
        self.assertTrue(core.priced)
        nameless, seen = 0, core._gauge('gloves', key, False)
        for rec, g in [x for side in 'PS' for x in core.side_lines('gloves', key, bare, side) if x[1].get('new') is not None]:
            raw = core.cmp('gloves', key, g['new'], bare, seen=seen)['whole']['raw']
            self.assertEqual(g['cls'] == 1, raw[2] >= craftcore.LEAST, (rec['id'], raw, g['cls']))
            if g['cls'] == 1 and not d._touched(g['new'], g['new']['mods'][-1]):
                nameless += 1
                self.assertEqual(g['stats'], [herostats.DAMAGE], rec['id'])
                self.assertAlmostEqual(g['amount'], raw[2], 6, rec['id'])
        self.assertGreater(nameless, 3)


class NeedsTest(tw.Case):
    """«Нужды» там, где пользу даёт итог героя (Desk.serves)."""

    def test_the_needs_and_the_window_name_one_essence(self):
        d = self.own()
        r = {'kind': 'essence', 'key': self.key, 'opts': {FIRE: {}, COLD: {}}}
        ids = {FIRE: {'fire'}, COLD: {'cold'}}
        for best, fits in (([['fire', 11, 15]], {FIRE: True, COLD: False}), ([['life', 30, 39]], {FIRE: False, COLD: False}), (None, {FIRE: False, COLD: False})):
            d._outdone = set()
            with mock.patch.object(self.core, 'essence', lambda *_a, best=best: best and ({'st': best}, {'cls': 1})), \
                    mock.patch.object(d.core, 'ids_on', lambda sid, _cls: ids[sid]), mock.patch.object(d, 'for_worn', lambda *_a: self.f), \
                    mock.patch.dict(d.worn[self.key], item=dict(self.worn, rarity='magic')):
                self.assertEqual({sid: d.serves(r, sid) for sid in r['opts']}, fits)
            self.assertEqual(d._outdone, {sid for sid, ok in fits.items() if not ok} if best else set())
        # о нужде без средств говорит строка: место отдано другой сущности
        d._outdone = {COLD}
        self.assertEqual((d.outrun(COLD, {'laid': False}), d.outrun(FIRE, {'laid': False})), ('essence', None))

    def test_a_new_item_does_not_weaken_the_hero(self):
        d = self.own()
        r = {'kind': 'new', 'slot': 'ring', 'key': self.key, 'opts': {FIRE: {}}}
        # надетое, что само примет сущность, новым не меняют — кроме того, что и так «на замену»
        blue, essence = dict(self.worn, rarity='magic'), mock.patch.object(self.core, 'essence', lambda *_a: ({'st': [['life', 30, 39]]}, {'cls': 1}))
        with mock.patch.dict(d.worn[self.key], item=blue), essence, mock.patch.object(d, 'for_worn', lambda *_a: self.f), \
                mock.patch.object(d.core, 'need_item', lambda *_a: {}), mock.patch.object(d, 'starves', lambda *_a: False), \
                mock.patch.object(d.core, 'versus', lambda *_a: 'better'), mock.patch.object(d, 'alive', lambda *_a: 1.0):
            for sure in (False, True):
                d._outdone = set()
                with mock.patch.object(d, 'find_sure', lambda _slot, sure=sure: sure):
                    self.assertEqual((d.serves(r, FIRE), d._outdone), (sure, set() if sure else {FIRE}))
        for new, starves, said, lives, ok in ((None, False, 'same', (1.0, 1.0), False), ({}, True, 'better', (1.0, 2.0), False), ({}, False, 'worse', (1.0, 2.0), False),
                                              ({}, False, 'same', (1.0, 0.99), False), ({}, False, 'same', (1.0, 1.0), True), ({}, False, 'better', (None, None), True)):
            alive = iter(lives)
            with mock.patch.object(d.core, 'need_item', lambda *_a, new=new: new), mock.patch.object(d, 'starves', lambda *_a, starves=starves: starves), \
                    mock.patch.object(d.core, 'versus', lambda *_a, said=said: said), mock.patch.object(d, 'alive', lambda *_a, alive=alive: next(alive)):
                self.assertEqual(d.serves(r, FIRE), ok, (new, starves, said, lives))
        self.assertTrue(d.serves(dict(r, key='ring/нет'), FIRE))          # место пусто: терять нечего
        self.assertTrue(d.serves({'kind': 'rune', 'key': self.key, 'opts': {}}, FIRE))


class CommonTest(tw.Case):
    """Общие правила планов: дух, скорость бега, ячейки оберегов (herostats.common), отклонение урона."""

    def lists(self, lack=False, **own):
        d = self.own()
        at = dict(d.at, lists={s: dict({'own': False, 'order': [{'id': 'life'}, {'id': 'speed'}, {'id': 'spirit'}], 'sum': [{'id': FIRE}], 'tie': [{'id': CELLS}]}, **own.get(s, {}))
                               for s in ('body', 'boots', 'belt', 'ring', 'jewels', flaskplaces.LIFE if hasattr(flaskplaces, 'LIFE') else 'flask-life')})
        return {s: {g: [x['id'] for x in lst[g]] for g in ('order', 'sum', 'tie')} for s, lst in herostats.common(at, lack)['lists'].items()}

    def test_one_rule_for_every_plan(self):
        got = self.lists()
        self.assertEqual(got['body'], {'order': [CELLS, 'life'], 'sum': [FIRE, 'spirit'], 'tie': []})
        self.assertEqual(got['boots'], {'order': [CELLS, 'life'], 'sum': [FIRE, 'spirit', 'speed'], 'tie': []})
        self.assertEqual(got['jewels'], {'order': [CELLS, 'life'], 'sum': [FIRE, 'spirit', 'speed'], 'tie': []})        # как в плане
        self.assertEqual(self.lists(lack=True)['body'], {'order': [CELLS, 'spirit', 'life'], 'sum': [FIRE], 'tie': []})
        self.assertEqual(got['flask-life']['order'], ['life', 'speed', 'spirit'])
        empty = {'own': True, 'order': [], 'sum': [], 'tie': []}
        self.assertEqual(self.lists(ring=empty)['ring'], {'order': [], 'sum': [], 'tie': []})         # «на этом слоте ничего не ищем»

    def test_the_best_line_is_a_tenth_of_the_hero(self):
        """Лучшая строка скорости бега — +10% силы героя, где бы план её ни поставил; урон не посчитан — прежняя мера."""
        ln = lambda d, **k: dict({'id': 'speed', 'cls': 'need', 'd': d, 'delta': d, 'group': 'sum', 'minor': False}, **k)      # noqa: E731
        said = lambda lines, **k: herostats.hero_word(lines, 0.0, 0.0, 0.05, **k)['shown']['total']     # noqa: E731
        self.assertEqual((said([ln(1.0)]), said([ln(-0.5)]), said([ln(1.0)], blind=True), said([ln(1.0)], small=True)), (10, -5, 5, 5))
        self.assertAlmostEqual(herostats.WORTH, math.log(1.1))

    def test_deflection_counts_on_any_item(self):
        """Отклонение урона — в таблице статов у любого плана: им судят выживаемость."""
        self.assertIn(toughness.DEFLECT, self.app.catalog['stats']['stats'])
        d = self.own('gloves')
        self.assertIn(toughness.DEFLECT, d.table)


class OneLineTest(unittest.TestCase):
    def test_an_empty_place_is_not_a_line(self):
        """Место пустое — не одна строка: «герой без этой вещи» спрашивает ответ F2 о ресурсе, и меряет его целое сравнение."""
        item = {'mods': [{'kind': 'explicit'}]}
        self.assertEqual([craftcore.one_line(a, b) for a, b in ((None, item), (item, None), (None, None))], [False] * 3)


if __name__ == '__main__':
    unittest.main()
