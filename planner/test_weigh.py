# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Цель плана не отвергает сильную вещь, а взвешивается — слово автора 01.01.2027: «Да, взвешивать» на «F2: сильную вещь ниже цели плана по
скорости или ячейкам взвешивать, а не отвергать?». Скорость бега ниже цели на одну ступень — в итоге героя; ячейка оберега — ничто, пока нужным
оберегам хватает места. Дух, вещь, которая цель берёт, и размен «урон против выживаемости» — как были. Каталог — текущий.
Запуск: python -X utf8 -m unittest planner.test_weigh"""
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import charmuse  # noqa: E402
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import flaskplaces  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemtext  # noqa: E402
import riskorb  # noqa: E402
import server  # noqa: E402
import test_craftrunes as tr_  # noqa: E402
import test_craftworn as tw  # noqa: E402
import test_flaskplaces as tf  # noqa: E402
from test_charmuse import BREATH, CHOSEN, GIFT, charm  # noqa: E402
from test_ward import Case, lists, text  # noqa: E402

CELLS, RUN = flaskplaces.CELLS, herostats.RUN
PLAN = {'slots': [{'id': 'boots', 'name': 'Сапоги', 'gear': 'Boots'}, {'id': 'belt', 'name': 'Пояс', 'gear': 'Belt'}, {'id': 'charms', 'name': 'Обереги'}],
        'stats': [], 'goals': []}
# здоровья у героя много, стихии с запасом сверх предела, одна ячейка оберега — не от пояса
TREE = [['base_maximum_life', 1000], ['maximum_life_+%', 50], ['num_charm_slots', 1], ['base_fire_damage_resistance_%', 83],
        ['base_cold_damage_resistance_%', 80], ['base_lightning_damage_resistance_%', 80]]
RUBY, STAUNCH, DOUSE = charm('Ruby Charm'), charm('Staunching Charm'), charm('Dousing Charm')
FIRE, SPIRIT = '+%d%% к сопротивлению огню', '+%d к духу'


def life(n):
    return ['+%d к максимуму здоровья' % n] * bool(n)


def boots(speed, hp=0):
    return text('Сапоги', 'Сапоги из кожи дракона', *['%d%% повышение скорости передвижения' % speed] * bool(speed), *life(hp))


def belt(cells, hp=0, *more):
    return text('Пояса', 'Ремень из пластин', 'Имеет %s для оберегов (implicit)' % ('%d ячейки' % cells if cells > 1 else '1 ячейку'), *life(hp), *more)


class WeighCase(Case):
    """Герой 80 уровня; урон его «посчитан» (meter): свирепость ему ни к чему — бьёт не он."""
    limits = {CELLS: {'kind': 'charms', 'value': 3}}

    def ask(self, slot, worn, new, goal=None, charms=(), tree=(), cells=None, **kw):
        """Ответ сравнения: goal — {стат: порог цели плана}, charms — надетые обереги по ячейкам (cells — номера ячеек)."""
        plan = herostats.common(dict(PLAN, lists=lists(boots=([], ['life'], []), belt=([], ['life'], [])), lowered={},
                                     floors={slot + '/': [{'stat': s, 'min': n} for s, n in (goal or {}).items()]}))
        hero = dict(self.hero('тест', extra={'тест': TREE + list(tree)}, level=80), **kw)
        self.worn = {slot + '/': {'at': 1.0, 'item': self.item(worn)},
                     **{flaskplaces.cell_key(n): {'item': self.item(x)} for n, x in zip(cells or range(1, 9), charms)}}
        return herostats.compare(self.cat, plan, slot, slot + '/', self.item(new), self.worn, {}, 79, hero=hero, limits=self.limits)

    def why(self, st):
        return str(i18n.render(craftdesk.differs_by(st, 'ru', self.cat, None), 'ru'))

    def told(self, *a, **kw):
        """(слово, причина) — как у окна (craftdesk.word_of)."""
        st = self.ask(*a, **kw)
        kind = craftdesk.word_of(st, 'ru', self.cat)[0] if st['verdict'] == 'better' or st['whole']['split'] else 'sell'
        return kind, self.why(st)

    def line(self, st, sid):
        return next(ln for ln in st['lines'] if ln['id'] == sid)


class SpeedTest(WeighCase):
    def test_one_step_below_the_goal_is_weighed(self):
        """Ботинки героя 28: цель «от 30%», 30 → 25% — потеря входит в число (лучшая скорость места — десятая часть силы героя), и вещь лучше."""
        st = self.ask('boots', boots(30), boots(25, 190), {RUN: 30})
        whole, ln = st['whole'], self.line(st, RUN)
        self.assertEqual((st['verdict'], whole['own'], whole['pure'], ln['cls'], ln['floor']), ('better', False, True, 'grow', 30))
        self.assertLess(whole['total'], whole['life'])
        self.assertEqual(self.why(st), 'лучше на %d%% · скорость 30 → 25%%' % whole['total'])
        self.assertEqual(craftdesk.word_of(st, 'ru', self.cat)[0], 'wear')

    def test_the_numbers_of_the_sheet(self):
        """+11% и скорость 30 → 25% — это +9%: строка скорости такая, какой её даёт сравнение."""
        ln = {k: self.line(self.ask('boots', boots(30), boots(25, 190), {RUN: 30}), RUN)[k] for k in ('id', 'cls', 'd', 'delta', 'minor', 'group')}
        got = herostats.hero_word([ln], herostats.math.log(1.11), 0.0, 0.08)
        self.assertEqual((ln['d'], got['verdict'], got['shown']['total']), (-0.17, 'better', 9))

    def test_further_below_the_goal_decides_first(self):
        """Граница — одна ступень, 5%: дальше «НЕ НУЖНО», чем бы вещь ни была хороша."""
        for goal, was, near, far in ((30, 30, 25, 20), (20, 21, 15, 10), (20, 21, 16, 0), (30, 35, 25, 24)):
            kinds = [self.told('boots', boots(was), boots(n, 190), {RUN: goal})[0] for n in (near, far)]
            self.assertEqual(kinds, ['wear', 'sell'], (goal, was, near, far))
            # и второй заменой ниже границы не уйти, а внутри неё взвешивается и она
            self.assertEqual(self.told('boots', boots(near), boots(far, 190), {RUN: goal})[0], 'sell', (goal, near, far))
        self.assertEqual([self.told('boots', boots(a), boots(b, 190), {RUN: 30})[0] for a, b in ((28, 25), (20, 10), (10, 0))], ['wear'] * 3)
        st = self.ask('boots', boots(30), boots(20, 190), {RUN: 30})
        self.assertEqual((st['whole']['own'], self.line(st, RUN)['cls'], self.why(st)),
                         (True, 'floor', 'лучше на %d%%, но скорость 30 → 20%%' % st['whole']['total']))

    def test_the_goal_is_named_however_small_the_loss(self):
        """30 → 28% весит мало, но цели «от 30%» больше нет: потеря названа. Без цели такая мелочь молчит."""
        st = self.ask('boots', boots(30), boots(28, 190), {RUN: 30})
        self.assertEqual((self.line(st, RUN)['minor'], self.why(st)), (False, 'лучше на %d%% · скорость 30 → 28%%' % st['whole']['total']))
        self.assertEqual(self.told('boots', boots(30), boots(28, 190)), ('wear', 'лучше на %d%%' % st['whole']['total']))

    def test_a_weak_item_stays_unneeded(self):
        """Взвешено — не значит «надеть»: здоровья столько же — герой чуть слабее; меньше — хуже, и число называет потерю рядом."""
        for was, now, want in ((0, 0, 'почти так же: \u22121% · скорость 30 → 25%'), (190, 0, None)):
            st = self.ask('boots', boots(30, was), boots(25, now), {RUN: 30})
            self.assertEqual(self.why(st), want or 'хуже на %d%% · скорость 30 → 25%%' % -st['whole']['total'])
            self.assertEqual(st['verdict'], 'same' if want else 'worse')

    def test_an_item_that_reaches_the_goal_is_as_before(self):
        """Порог вверх решает первым и за одну ступень: 25 → 30% при цели «от 30%»."""
        for hp, verdict in ((0, 'better'), (190, 'better')):
            st = self.ask('boots', boots(25), boots(30, hp), {RUN: 30})
            self.assertEqual((st['verdict'], st['by']['id'], st['whole']['own'], self.line(st, RUN)['cls']), (verdict, RUN, True, 'floor'))

    def test_a_hero_the_program_does_not_measure(self):
        """Уровень героя не известен — решает прежний счёт строк: порог плана в нём первый."""
        plan = dict(PLAN, lists=lists(boots=([], ['life', RUN], [])), floors={'boots/': [{'stat': RUN, 'min': 30}]}, lowered={})
        st = herostats.compare(self.cat, plan, 'boots', 'boots/', self.item(boots(25, 190)), {'boots/': {'item': self.item(boots(30))}}, {}, 79)
        self.assertEqual((st['verdict'], self.line(st, RUN)['cls'], 'whole' in st), ('worse', 'floor', False))


class CellsTest(WeighCase):
    def test_a_cell_with_a_useless_charm_weighs_nothing(self):
        """Пояс автора 01.01.2027: ячеек 3 → 2, а огонь и без «Оберега с рубином» на пределе. Цель плана по ячейкам пояса тоже не отвергает."""
        for goal in (None, {CELLS: 2}):
            st = self.ask('belt', belt(2), belt(1, 190), goal, (RUBY, GIFT, STAUNCH))
            ln, n = self.line(st, CELLS), st['whole']['total']
            self.assertEqual((st['verdict'], n, st['whole']['pure'], ln['d'], ln['minor'], ln['cls'], ln['floor']), ('better', st['whole']['life'], True, 0.0, True, 'grow', None))
            self.assertEqual(self.why(st), 'лучше на %d%% · ячейки для оберегов 3 → 2, снимите «Оберег с рубином»' % n)
            self.assertEqual(craftdesk.word_of(st, 'ru', self.cat), ('wear', craftdesk.differs_by(st, 'ru', self.cat)))

    def test_three_useful_charms_keep_the_belt(self):
        for goal in (None, {CELLS: 2}):
            kind, why = self.told('belt', belt(2), belt(1, 190), goal, (DOUSE, GIFT, STAUNCH))
            self.assertEqual((kind, why), ('sell', 'лучше на 10%, но ячейки для оберегов 3 → 2'), goal)

    def test_what_the_program_does_not_know_is_needed(self):
        """«Дыханье гор»: холод на пределе, а кому нужен заряд энергии, данные игры не говорят. Урон не посчитан — свирепость тоже."""
        self.assertEqual(self.told('belt', belt(2), belt(1, 190), None, (BREATH, GIFT, STAUNCH))[0], 'sell')
        own = lambda x: {'meter': SimpleNamespace(dmg=SimpleNamespace(model=SimpleNamespace(own=x)))}         # noqa: E731
        self.assertEqual([self.charm_idle(CHOSEN, **kw) for kw in ({}, own('attack'), own('spell'))], [False, False, True])

    def charm_idle(self, x, tree=(), **kw):
        hero = dict(self.hero('тест', extra={'тест': TREE + list(tree)}, level=80), **kw)
        held = charmuse.Held(self.cat, hero, {'charms/1': {'item': self.item(x)}}, 'belt/', self.item(belt(1)))
        return held.idle(self.totals((belt(1), 'Belt'), nodes=('тест',), extra={'тест': TREE + list(tree)})) == (1,)

    def test_the_hero_is_measured_with_the_new_belt(self):
        """Прежний пояс держал огонь на пределе, новый — нет: «Оберег с рубином» снова нужен, и места ему нет."""
        low = [['base_fire_damage_resistance_%', -30]]
        for fire, kind in ((30, 'wear'), (0, 'sell')):
            new = belt(1, 600, *[FIRE % fire] * bool(fire))
            got = self.told('belt', belt(2, 0, FIRE % 30), new, None, (RUBY, GIFT, STAUNCH), low)
            self.assertEqual(got[0], kind, got)
        self.assertRegex(got[1], r'^лучше на \d+%, но ячейки для оберегов 3 → 2$')

    def test_an_empty_cell_is_lost_for_nothing(self):
        """Оберегов два, ячеек три — или оберегов ещё нет совсем: снимать нечего."""
        for charms in ((GIFT, STAUNCH), ()):
            self.assertEqual(self.told('belt', belt(2), belt(1, 190), {CELLS: 2}, charms), ('wear', 'лучше на 10% · ячейки для оберегов 3 → 2'))

    def test_as_many_charms_as_must_go(self):
        """Лишних два, а уйдёт одна ячейка — снять один, дальний: последнюю игра освободит сама; обе — оба."""
        two = RUBY, charm('Sapphire Charm'), GIFT
        self.assertEqual(self.told('belt', belt(2), belt(1, 190), None, two)[1], 'лучше на 10% · ячейки для оберегов 3 → 2, снимите «Оберег с сапфиром»')
        bare = text('Пояса', 'Ремень из пластин', *life(190))
        self.assertEqual(self.told('belt', belt(2), bare, None, two),
                         ('wear', 'лучше на 10% · ячейки для оберегов 3 → 1, снимите «Оберег с рубином», «Оберег с сапфиром»'))

    def test_a_cell_the_program_did_not_count(self):
        """Третью ячейку открыла награда, которой лог не пишет: надето три оберега, насчитано две ячейки. С новым поясом останется две."""
        self.limits = {}
        one = [['num_charm_slots', -1]]
        self.assertEqual(self.told('belt', belt(2), belt(1, 190), None, (RUBY, GIFT, STAUNCH), one)[0], 'wear')
        self.assertEqual(self.told('belt', belt(2), belt(1, 190), None, (DOUSE, GIFT, STAUNCH), one)[0], 'sell')

    def test_an_immunity_of_the_tree(self):
        """Поджечь героя нельзя и без «Охлаждающего оберега» (узел: hero immune) — он лишний."""
        ask = 'belt', belt(2), belt(1, 190), None, (DOUSE, GIFT, STAUNCH)
        self.assertEqual([self.told(*ask, immune=x)[0] for x in ((), ('base_cannot_be_ignited',))], ['sell', 'wear'])
        self.assertEqual(charmuse.standing(('a', 'b'), {'a': [['base_cannot_be_ignited', 1], ['life', 5]], 'b': [['immune_to_curses', 0]], 'c': [['immune_to_poison', 1]]}),
                         ('base_cannot_be_ignited',))

    def test_a_belt_for_later_asks_to_take_off_nothing(self):
        """Пояс, который пока не надеть, ждёт уровня: снимать оберег рано."""
        st = self.ask('belt', belt(2), belt(1, 190), None, (RUBY, GIFT, STAUNCH))
        kind, why = craftdesk.word_of(st, 'ru', self.cat, lacking={'level': 84})
        self.assertEqual((kind, str(i18n.render(why, 'ru'))), ('keep', 'с 84 уровня героя: лучше на 10%'))

    def test_a_weaker_belt_is_still_weaker(self):
        """Пояс хуже — снимать ради него нечего: причина об оберегах молчит."""
        self.assertEqual(self.told('belt', belt(2, 190), belt(1), None, (RUBY, GIFT, STAUNCH)), ('sell', 'хуже на 9%'))

    def test_one_more_cell_is_as_before(self):
        st = self.ask('belt', belt(1), belt(2), None, (GIFT, STAUNCH))
        self.assertEqual((st['verdict'], st['by']['id'], st['whole']['own']), ('better', CELLS, True))


class SwingTest(WeighCase):
    """Письма «Публикации» от 01.01.2027, 11:23 и 11:29: «НАДЕТЬ» в обе стороны не бывает, и за несколько замен ниже границы скорости не уйти."""
    HELD = (RUBY, GIFT, STAUNCH)
    # место, вещь с целью, вещь без неё, цель, обереги с первой и со второй
    PAIRS = (('boots', boots(30), boots(25), {RUN: 30}, (), ()), ('boots', boots(21), boots(15), {RUN: 20}, (), ()),
             ('belt', belt(2), belt(1), {CELLS: 2}, HELD, HELD[1:]), ('belt', belt(2), belt(1), None, HELD, HELD[1:]))

    def test_both_ways_are_never_better(self):
        """Прибавка от −5 до +12% через полпроцента, выживаемостью и уроном: вещь с целью решает, как решала, а «лучше» другая — только там, где
        первую назад не зовут; обе молчат, лишь когда слаба сама прибавка или упала выживаемость."""
        log, both = (lambda n: herostats.math.log(1 + n / 100.0)), lambda *ws: [w['verdict'] == 'better' for w in ws]
        for slot, goal_, less, goal, one, two in self.PAIRS:
            there, back = self.ask(slot, goal_, less, goal, one)['lines'], self.ask(slot, less, goal_, goal, two)['lines']
            there, back = ([ln for ln in x if ln['id'] in (RUN, CELLS)] for x in (there, back))
            seen = set()
            for life_, hit in [(n / 2.0, m) for n in range(-10, 25) for m in (-6, -3, 0, 2, 5)]:
                x, y = log(life_), log(hit)
                put, off = herostats.hero_word(there, x, y, 0.08), herostats.hero_word(back, -x, -y, 0.08)
                new, old = both(put, off)
                self.assertFalse(new and old, (slot, goal, life_, hit))
                self.assertEqual(old, herostats.percent(-x) > -herostats.NOTED and herostats.percent(-x - y) > -herostats.NOTED, (slot, goal, life_, hit))      # как в 1.0.1.43
                strong = put['shown']['total'] >= herostats.BETTER and put['shown']['life'] > -herostats.NOTED
                self.assertEqual(new, strong and not old, (slot, goal, life_, hit))
                seen.add((new, old))
            self.assertEqual(seen, {(True, False), (False, True), (False, False)}, (slot, goal))

    def test_the_threshold_is_one(self):
        """Сменят порог вещи с целью — сменится и обратный: число одно (NOTED)."""
        there = [ln for ln in self.ask('belt', belt(2), belt(1), None, self.HELD)['lines'] if ln['id'] == CELLS]
        for noted in (3, 6):
            with mock.patch.object(herostats, 'NOTED', noted):
                first = next(n for n in range(0, 200) if herostats.hero_word(there, herostats.math.log(1 + n / 1000.0), 0.0, 0.08)['verdict'] == 'better')
                self.assertEqual(herostats.percent(-herostats.math.log(1 + first / 1000.0)), -noted)
                self.assertGreater(herostats.percent(-herostats.math.log(1 + (first - 1) / 1000.0)), -noted)

    def test_real_items_both_ways(self):
        """То же целыми вещами, со словом окна и причиной: слабая прибавка — «НЕ НУЖНО», и причина называет потерю рядом с числом."""
        for slot, goal_, _less, goal, one, two in self.PAIRS[:3]:
            went = []
            for hp in range(0, 121, 10):
                less = {'boots': lambda: boots(25 if goal[RUN] == 30 else 15, hp), 'belt': lambda: belt(1, hp)}[slot]()        # noqa: B023
                (there, why), back = self.told(slot, goal_, less, goal, one), self.told(slot, less, goal_, goal, two)[0]
                self.assertNotEqual((there, back), ('wear', 'wear'), (slot, hp, why))
                went.append(there)
                if there == 'sell' and '+' in why:
                    self.assertRegex(why, r'^почти так же: \+\d%, но (скорость \d+ → \d+%|ячейки для оберегов 3 → 2)$')
            self.assertEqual(went, sorted(went), slot)        # с какой-то прибавки — «надеть», и дальше всегда
            self.assertEqual(set(went), {'sell', 'wear'}, slot)

    def test_no_chain_of_swaps_leads_below_the_border(self):
        """От 30% любыми шагами через «НАДЕТЬ», хоть по +12% каждый, ниже 25% не уйти; при цели «от 20%» — ниже 15%. Кто ходит ниже границы сам,
        тому меньшая скорость — только вес."""
        speeds = (0, 5, 10, 14, 15, 18, 20, 21, 24, 25, 28, 30, 35)
        for goal, start, least in ((30, 30, 25), (30, 35, 25), (20, 21, 15), (20, 30, 15)):
            way = {a: [b for b in speeds if self.told('boots', boots(a), boots(b, 230), {RUN: goal})[0] == 'wear'] for a in speeds}
            reached, todo = set(), [start]
            while todo:
                a = todo.pop()
                if a not in reached:
                    reached.add(a)
                    todo += way[a]
            self.assertEqual(min(reached), least, (goal, start, way))
            self.assertIn(0, way[10], goal)


class CraftTest(tw.Case):
    """«Крафт» и «Поиск» судят той же мерой: счёт пути складывает слово из строк (craftcore.Core._by_total), а нужен ли оберег, зависит от огня
    самого пояса."""

    def belts(self, *charms):
        """(ядро окна, ядро счёта пути, надетый пояс, белый пояс с одной ячейкой) героя, у которого третья ячейка — не от пояса."""
        mods = [tr_.mod_text(self.cat, tr_.MODS[sid] + str(tier), n) for sid, tier, n in ((tr_.FIRE, 4, 20),)]
        d = self.own('belt', belt=tr_.item_text('Пояса', 'Редкий', 'Проба', self.cat['lang']['ru']['bases']['Rawhide Belt'], ilvl=70, mods=mods, extra=[
            ['{ Собственное свойство — Оберег }', 'Имеет 2(1-2) ячейки для оберегов (implicit)']]))
        read = lambda x: itemcopy.identify(self.cat, itemcopy.parse(x))       # noqa: E731
        w = d.window
        d.window = dict(w, plan=herostats.common(w['plan']), limits=dict(w['limits'], **{CELLS: {'kind': 'charms', 'value': 3}}), worn=dict(w['worn'], **{flaskplaces.cell_key(n): {'item': read(x)} for n, x in enumerate(charms, 1)}))
        d._gauge_of.clear()          # меру окна Desk помнит с прежним билдом и надетым
        d._gauges.clear()
        white = d.white_of('Rawhide Belt', cells=1)
        core, fast = (craftcore.Core(d.for_found('belt', self.key, white), (), memo={}) for _n in range(2))
        fast.brief = True
        return core, fast, self.worn, white

    def items(self, core, white):
        """Пояса из белого: с одной строкой, с двумя и с тремя."""
        pool, out = {s: core.pool(white, s) for s in 'PS'}, []
        for n in range(0, len(pool['S']), 5):
            one = core.put(white, pool['S'][n], low=False)
            two = core.put(one, pool['P'][n % len(pool['P'])], low=False)
            out += [one, two] + [core.put(two, r, low=False) for r in core.pool(two, 'S')[n % 11::23]]
        return out

    def test_the_short_count_says_the_same(self):
        """Каждый пояс — и целым сравнением окна, и счётом пути: слово и число одни. Без пользы «Оберег с рубином», только пока огонь на пределе;
        с двумя нужными оберегами пояс с одной ячейкой не лучше никогда."""
        words = {}
        for name, charms in (('лишний', (RUBY, GIFT)), ('нужны', (DOUSE, GIFT))):
            core, fast, worn, white = self.belts(*charms)
            for it in self.items(core, white):
                whole, short = core.cmp('belt', self.key, it, worn, seen=core.d.gauge), fast._by_rows('belt', self.key, it, worn, False, fast.d.gauge)
                said = lambda res: (res['verdict'], res['whole']['total'], res['whole']['own'])         # noqa: E731
                self.assertEqual(said(whole), said(short), (name, [m['lines'] for m in it['mods']]))
                k = name, any(ln.get('off') is not None for ln in whole['lines']), whole['verdict']
                words[k] = words.get(k, 0) + 1
        self.assertEqual({v for n, _off, v in words if n == 'нужны'}, {'worse'}, words)
        self.assertEqual({v for n, off, v in words if n == 'лишний' and not off}, {'worse'}, words)
        self.assertGreater(words.get(('лишний', True, 'better'), 0), 0, words)
        self.assertGreater(sum(n for (_name, off, _v), n in words.items() if off), 5, words)


    def test_boots_below_the_goal_in_the_short_count(self):
        """Сапоги с целью «от 30%», надеты 30%: у счёта пути и у окна слово одно на каждой ступени скорости. Ниже 25% — «хуже» всегда, 25% — как
        выйдет, и «лучше» среди них есть."""
        text = self.piece('boots', evasion=300, sockets=1).rstrip('\n') + '\n--------\n{ Префикс "Проба" (Уровень: 1) }\n30% повышение скорости передвижения\n'
        d = self.own('boots', boots=text)
        w = d.window
        d.window = dict(w, plan=dict(herostats.common(w['plan']), floors={self.key: [{'stat': RUN, 'min': 30}]}))
        d._gauge_of.clear()
        d._gauges.clear()
        white = d.white_of(self.worn['base_en'])
        core, fast = (craftcore.Core(d.for_found('boots', self.key, white), (), memo={}) for _n in range(2))
        fast.brief = True
        runs = [r for r in core.pool(white, 'P') if [x[0] for x in r.get('st') or ()] == ['base_movement_velocity_+%']]
        tail, words, alone, band = core.pool(white, 'S'), {}, [], 0
        for rec in runs:
            fleet = core.put(white, rec, low=False)
            speed = core.d.passport(fleet)['stats'][RUN]
            # здоровье — от крохи до лучшей ступени: среди сапог с 25% есть и слабая прибавка, с которой снятые звали бы обратно
            life_ = [r for r in core.pool(fleet, 'P') if [x[0] for x in r.get('st') or ()] == ['base_maximum_life']] if speed == 25 else []
            for it in [fleet] + [core.put(fleet, r, low=False) for r in life_ + tail[speed % 7::9]]:
                whole, short = core.cmp('boots', self.key, it, self.worn, seen=core.d.gauge), fast._by_rows('boots', self.key, it, self.worn, False, fast.d.gauge)
                said = lambda res: (res['verdict'], res['whole']['total'], res['whole']['own'])         # noqa: E731
                alone.append(short is None)         # строку, что меняет другие, счёт пути отдаёт целому сравнению
                self.assertEqual(said(whole), said(short or whole), (speed, [m['lines'] for m in it['mods']]))
                words.setdefault(speed, set()).add(whole['verdict'])
                band += whole['verdict'] == 'same' and whole['whole']['total'] >= herostats.BETTER and not whole['whole']['split']
        self.assertLess(alone.count(True), len(alone) / 4, alone)
        self.assertGreater(band, 0)
        self.assertEqual({v for n, vs in words.items() if n < 25 for v in vs}, {'worse'}, words)
        self.assertIn('better', words[25], words)

    def test_the_craft_remembers_which_charms_are_on(self):
        """Память счёта живёт дольше состояния: сменили оберег — ответ о поясе считают заново, а о кольце — нет."""
        sigs = []
        for charms in ((RUBY, GIFT), (DOUSE, GIFT), (RUBY, GIFT)):
            self.belts(*charms)
            sigs.append([self.d.scale(slot, self.d.keys[slot])['sig'] for slot in ('belt', 'ring')] + [riskorb.sign(self.d, self.key, self.worn)])
        (belt_, ring, orb), other, again = sigs
        self.assertEqual((again, ring), (sigs[0], other[1]))
        self.assertNotIn(belt_, other)
        self.assertNotEqual(orb, other[2])

    def test_a_cell_the_divine_orb_may_take(self):
        """«Рискнуть»: бросок «1–2» отнимает у пояса ячейку. Нужна она двум оберегам — вещь стала хуже, а с лишним оберегом потеря не стоит ничего."""
        for charms, lead in (((RUBY, GIFT), 0), ((DOUSE, GIFT), -1)):
            core, _fast, worn, _white = self.belts(*charms)
            case = riskorb.Case(self.d, 'belt', self.key, worn)
            less, = case.spun({(0, 0): [1]})[:1]
            self.assertEqual((core.d.charm_slots(worn), core.d.charm_slots(less)), (2, 1))
            self.assertEqual(case.apart(less), (0.0, lead), lead)


class WindowTest(WeighCase):
    """Что к слову дописывает окно (server)."""

    def decided(self, *a, **kw):
        ans = {}
        server.App._decided(SimpleNamespace(catalog=self.cat, _two_colors=server.App._two_colors), ans, self.ask(*a, **kw), 'ru')
        return str(i18n.render(ans['by'], 'ru')) if ans.get('by') else None

    def test_the_reason_is_not_told_twice(self):
        """«лучше на 9% · скорость 30 → 25%» — и всё: «решает …» дописано, когда среди строк есть и другая потеря."""
        self.assertIsNone(self.decided('boots', boots(30), boots(25, 190), {RUN: 30}))
        self.assertIsNone(self.decided('belt', belt(2), belt(1, 190), {CELLS: 2}, (RUBY, GIFT, STAUNCH)))
        st = self.ask('boots', boots(30), boots(25, 190), {RUN: 30})
        st['lines'].append({'id': herostats.DAMAGE, 'short': 'Урон героя', 'cls': 'grow', 'd': -0.2, 'delta': -1, 'minor': False, 'now': 100, 'new': 98})
        ans = {}
        server.App._decided(SimpleNamespace(catalog=self.cat, _two_colors=server.App._two_colors), ans, st, 'ru')
        self.assertEqual(ans['dec'], herostats.SURVIVAL)

    def test_the_speed_that_decided_is_named(self):
        """Сапоги лучше из-за скорости: число её учло, а какая она — говорит «решает …», как и раньше. Решила выживаемость — хватает числа."""
        self.assertEqual((self.decided('boots', boots(0), boots(10)), self.why(self.ask('boots', boots(0), boots(10)))),
                         ('решает скорость: 0 → 10%', 'лучше на %d%%' % self.ask('boots', boots(0), boots(10))['whole']['total']))
        self.assertIsNone(self.decided('boots', boots(0), boots(10, 190)))



class ServedTest(tf.AppFlaskTest):
    """Окно F2 программы: что оно пишет об оберегах, когда у нового пояса ячейка одна, а было две."""

    @staticmethod
    def better(cells, level=45):
        """Другой пояс: здоровье вместо маны, cells — есть ли на нём ячейка, level — с какого уровня его носят."""
        out = tf.BELT_1.replace('Ветхая петля', 'Новая петля').replace('+28(25-34) к максимуму маны', '+99(85-99) к максимуму здоровья')
        out = out.replace('Требуется: Уровень 45', 'Требуется: Уровень %d' % level)
        return out if cells else out.replace('{ Собственное свойство — Оберег }\nИмеет 1(1-2) ячейку для оберегов\n', '')

    def belts(self, first, second, idle, level=45):
        """(ответ, строки «уйдёт») о поясе получше с одной ячейкой: надеты пояс с двумя и обереги first и second; idle — ячейки тех, что без пользы."""
        app = self.start()
        for n, x in enumerate((tf.BELT_2, first, second), 1):
            self.copy(app, x, 100.0 * n)
            self.assertTrue(self.wear(app))
        with mock.patch.object(charmuse.Held, 'idle', lambda held, tot: idle):
            cp = self.copy(app, self.better(True, level), 900.0)
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.app, self.row = app, row
        return (cp['answer']['kind'], str(cp['answer']['why'])), [str(o['text']) for o in row['answer']['offs'] if o.get('cell')]

    def test_what_the_window_says_about_the_charms(self):
        """Последнюю ячейку игра освобождает сама. Лишний оберег в ней — и всё; лишний в первой — выпавший нужный вернуть на его место."""
        answer, gone = self.belts(RUBY, tf.SILVER, (1,))
        self.assertEqual(answer[0], 'wear')
        self.assertRegex(answer[1], r'^лучше на \d+% · ячейки для оберегов 2 → 1, снимите «Оберег с рубином»$')
        self.assertEqual(gone, ['уйдёт: Стойкий Серебряный оберег запаса · ячейка 2 — верните его вместо «Оберег с рубином»'])
        self.assertEqual(self.row['cellsGone'], ['charms/2'])

    def test_a_belt_for_later_moves_no_charm(self):
        """Пояс не по уровню ждёт: снимать и возвращать обереги рано."""
        answer, gone = self.belts(RUBY, tf.SILVER, (1,), level=60)
        self.assertEqual(answer[0], 'keep')
        self.assertRegex(answer[1], r'^с 60 уровня героя: лучше на \d+%$')
        self.assertEqual(gone, ['уйдёт: Стойкий Серебряный оберег запаса · ячейка 2'])

    def test_a_useless_charm_in_the_last_cell(self):
        answer, gone = self.belts(tf.SILVER, RUBY, (2,))
        self.assertRegex(answer[1], r', снимите «Оберег с рубином»$')
        self.assertEqual(gone, ['уйдёт: Оберег с рубином · ячейка 2'])

    def test_needed_charms_are_only_told_to_leave(self):
        answer, gone = self.belts(tf.THAWING_160, tf.SILVER, ())
        self.assertNotIn('снимите', answer[1])
        self.assertEqual(gone, ['уйдёт: Стойкий Серебряный оберег запаса · ячейка 2'])

    def test_a_cell_the_program_did_not_count_stays(self):
        """Ячейку открыла награда, которой лог не пишет: с поясом без ячеек она остаётся, и уйдёт один оберег, а не два."""
        app = self.start()
        for n, x in enumerate((tf.BELT_1, RUBY), 1):
            self.copy(app, x, 100.0 * n)
            self.assertTrue(self.wear(app))
        app.run.worn['charms/2'] = {'at': 1.0, 'item': tf.item(tf.SILVER)}
        app._bump()
        cp = self.copy(app, self.better(False), 900.0)
        self.assertEqual(cp['rows'][0]['cellsGone'], ['charms/2'])

    def test_a_cell_of_a_belt_the_program_did_not_see(self):
        """Пояса программа не запомнила, а обереги стоят в двух ячейках: вторую открыл он, и с поясом на одну ячейку оберег из неё уйдёт — занятым
        ли отмечено место или выглядит пустым. Вещь другого места ячеек не трогает."""
        plan = json.loads(self.plan.read_text(encoding='utf-8'))
        plan['goals'].append({'id': 'own-belt', 'slot': 'belt', 'title': 'любой', 'any': True})
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        app.run.worn = {flaskplaces.cell_key(n): {'at': 1.0, 'item': tf.item(x)} for n, x in enumerate((RUBY, tf.SILVER), 1)}
        amulet = itemtext.Client(app.catalog, 'ru').item('Pearlescent Amulet', 'rare', 'FireResistance')
        for at, seen in enumerate((False, True), 1):
            with app.cond:
                if seen:
                    app._put('own-belt', 2)
                app._bump()
            row = self.copy(app, self.better(True).replace('Новая петля', 'Петля %d' % at), 1000.0 * at)['rows'][0]
            with self.subTest(seen=seen):
                self.assertEqual((row['key'], row['cellsGone']), ('belt/', ['charms/2']))
                self.assertEqual(self.copy(app, amulet, 1000.0 * at + 1)['rows'][0].get('cellsGone'), None)

    def test_the_hero_carries_the_immunities_of_the_tree(self):
        """Сравнение вещей узлов не знает: что из них держит иммунитет всегда, ему говорит герой (server: immune)."""
        with mock.patch.object(charmuse, 'standing', return_value=('base_cannot_be_ignited',)):
            app = self.start()
            with app.cond:
                app.view('ru')
                self.assertEqual(app._copy_ctx['ru']['hero']['immune'], ('base_cannot_be_ignited',))


for name in [n for n in dir(tf.AppFlaskTest) if n.startswith('test_')]:
    setattr(ServedTest, name, None)         # проверки самих флаконов и оберегов — в своём файле


class KeptTest(WeighCase):
    """Чего правило не трогает."""

    def test_spirit_below_its_goal(self):
        plan = herostats.common(dict(PLAN, slots=PLAN['slots'] + [{'id': 'amulet', 'name': 'Амулет', 'gear': 'Amulet'}], lowered={},
                                     lists=lists(amulet=([], ['life'], [])), floors={'amulet/': [{'stat': 'spirit', 'min': 50}]}))
        old, new = (text('Амулеты', 'Солнечный амулет', *x) for x in ([SPIRIT % 50], [SPIRIT % 47, *life(190)]))
        st = herostats.compare(self.cat, plan, 'amulet', 'amulet/', self.item(new), {'amulet/': {'item': self.item(old)}}, {}, 79,
                               hero=self.hero('тест', extra={'тест': TREE}, level=80))
        self.assertEqual((st['verdict'], self.line(st, 'spirit')['cls']), ('worse', 'floor'))

    def test_speed_for_survival_is_named(self):
        """Скорость прибавилась, выживаемость упала — решать игроку, и то, ради чего ждать, названо: число итога скорость не заменяет."""
        st = self.ask('boots', boots(0, 80), boots(30))
        self.assertEqual((st['verdict'], st['whole']['split'], st['whole']['pure'], st['by']['id']), ('same', True, True, RUN))
        kind, why = craftdesk.word_of(st, 'ru', self.cat)
        self.assertEqual((kind, str(i18n.render(why, 'ru'))),
                         ('keep', 'ждёт выживаемость на другой вещи: скорость 0 → 30%%, выживаемость \u2212%d%%' % -st['whole']['life']))

    def test_less_survival_for_a_step_of_speed_is_the_choice_of_the_player(self):
        """Урон вырос, выживаемость упала — решать игроку, и скорость среди потерь названа."""
        ln = {'id': RUN, 'short': 'Скорость', 'cls': 'grow', 'd': -0.17, 'delta': -1, 'minor': False, 'group': 'sum', 'now': 30, 'new': 25, 'unit': '%', 'floor': 30}
        got = herostats.hero_word([ln], herostats.math.log(0.92), herostats.math.log(1.3), 0.08)
        self.assertEqual((got['verdict'], got['shown']['split']), ('same', True))
        kind, why = craftdesk.word_of({'verdict': 'same', 'whole': got['shown'], 'lines': [ln], 'by': None}, 'ru')
        self.assertEqual((kind, str(i18n.render(why, 'ru'))), ('keep', 'ждёт выживаемость на другой вещи: урон +30%, выживаемость \u22128% · скорость 30 → 25%'))


if __name__ == '__main__':
    unittest.main()
