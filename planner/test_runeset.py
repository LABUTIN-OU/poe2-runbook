# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Обычные руны в гнёздах брони (runeset): какие гнёзда свободны, лучшая расстановка против полного перебора и слово окна F2, которое от
вставленного сейчас не зависит. Каталог — текущий (данные игры 1.0).
Запуск: python -X utf8 -m unittest planner.test_runeset"""
import os
import random
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemstats  # noqa: E402
import runeset  # noqa: E402
from test_craftdesk import item_text  # noqa: E402
from test_ward import ES, EV, Case, lists  # noqa: E402

FIRE, COLD, BOLT, IRON, LIFE = 'res_fire', 'res_cold', 'res_lightning', runeset.IRON, runeset.LIFE
LINE = {FIRE: '+%d%% к сопротивлению огню', COLD: '+%d%% к сопротивлению холоду', BOLT: '+%d%% к сопротивлению молнии',
        IRON: '%d%% повышение брони, уклонения и энергетического щита', LIFE: '+%d к максимуму здоровья'}
JACKET = 'Плащ подпольщика'
PLACES = (('body', 'Нательный доспех', 'Body Armour'), ('gloves', 'Перчатки', 'Gloves'), ('boots', 'Сапоги', 'Boots'), ('helmet', 'Шлем', 'Helmet'),
          ('ring', 'Кольцо', 'Ring'))
PLAN = {'slots': [{'id': s, 'name': name, 'gear': cls} for s, name, cls in PLACES], 'stats': [{'id': 'life'}], 'goals': []}
NAMES = {s + '/': name for s, name, _cls in PLACES}


def wear(cls, base, *mods, props=(), runes=(), sockets=0):
    """Предмет: runes — [(что, сколько даёт)], одинаковые руны игра пишет одной строкой с суммой; sockets — сколько гнёзд; props —
    [(строка, собственное число)]: напечатано оно вместе с железом."""
    sums = {}
    for kind, n in runes:
        sums[kind] = sums.get(kind, 0) + n
    props = [text % round(n * (1 + sums.get(IRON, 0) / 100.0)) for text, n in props]
    extra = [['Гнезда:' + ' S' * sockets]] * bool(sockets) + [[LINE[k] % n + ' (rune)' for k, n in sums.items()]] * bool(sums)
    return item_text(cls, 'Редкий', 'Проба', base, props=props, mods=mods, extra=extra)


def body(*mods, **kw):
    return wear('Нательные доспехи', JACKET, *mods, **kw)


def ring(*mods):
    return wear('Кольца', 'Кольцо с рубином', *mods)


class SocketTest(Case):
    """Какие гнёзда свободны."""

    def free(self, level=None, **items):
        return {k: [(s.now, s.res, s.iron) for s in ss]
                for k, ss in runeset.free(self.cat, {k: self.item(x) for k, x in items.items()}, level).items()}

    def test_the_tiers_of_the_game(self):
        """Обычная руна четырёх ступеней: у огня, холода и молнии число одно, у железа и здоровья свои; руна здоровья падает позже."""
        self.assertEqual([(r['level'], r['res'], r['iron'], r['life'], r['falls'], sorted(r['names'])) for r in runeset.ranks(self.cat)],
                         [(*row, sorted(runeset.KINDS)) for row in ((0, 10, 14, 30, 11), (15, 14, 16, 60, 37), (30, 18, 18, 75, 57), (50, 22, 20, 90, 65))])

    def test_what_is_free(self):
        """Руна сопротивления, железа, здоровья и пустое гнездо; две одинаковые игра пишет одной строкой — гнёзд всё равно два."""
        for runes, sockets, want in (
                (((FIRE, 18), (FIRE, 18)), 2, [(FIRE, 18, 18)] * 2),
                (((IRON, 18), (IRON, 18), (IRON, 18)), 3, [(IRON, 18, 18)] * 3),
                (((COLD, 14),), 2, [(COLD, 14, 16), (None, 14, 16)]),
                (((LIFE, 75), (LIFE, 75)), 2, [(LIFE, 18, 18)] * 2),
                (((FIRE, 22), (LIFE, 90)), 2, [(FIRE, 22, 20), (LIFE, 22, 20)]),
                (((BOLT, 22), (IRON, 18)), 2, [(BOLT, 22, 20), (IRON, 18, 18)])):
            with self.subTest(runes=runes):
                self.assertEqual(self.free(body=body(props=[(EV, 300)], runes=runes, sockets=sockets)), {'body': want})

    def test_no_more_runes_than_sockets(self):
        """+90 здоровья — это одна руна или 30 + 60. Второе гнездо занято огнём — значит, одна; гнездо свободно — неизвестно, и рун считают две. Своя
        строка огня от этого не пропадает."""
        def parts(sockets, *runes):
            got = itemstats.rune_parts(self.cat, self.item(body(props=[(EV, 300)], runes=runes, sockets=sockets)))
            return [(p['name'], p['sure'], p['exact']) for p in got]
        fire, whole = ('Perfect Desert Rune', True, True), ('Perfect Body Rune', True, True)
        self.assertEqual((parts(2, (FIRE, 22), (LIFE, 90)), parts(2, (LIFE, 90), (FIRE, 22))), ([fire, whole], [whole, fire]))
        self.assertEqual([x[1] for x in parts(2, (LIFE, 90))], [False, False])
        self.assertEqual(parts(3, (FIRE, 22), (LIFE, 60))[0], fire)
        self.assertEqual(sorted(x[0] for x in parts(3, (FIRE, 22), (FIRE, 22), (LIFE, 60))), ['Body Rune'] + ['Perfect Desert Rune'] * 2)

    def test_the_tier_of_an_empty_socket(self):
        """Ступень пустого гнезда — младшая из стоящих у героя, на любой вещи; не стоит ничего — на одну ниже лучшей по уровню героя."""
        empty = body(props=[(EV, 300)], sockets=1)
        got = self.free(82, body=empty, gloves=wear('Перчатки', 'Колючие наручи', props=[(EV, 100)], runes=[(FIRE, 14)], sockets=1))
        self.assertEqual(got['body'], [(None, 14, 16)])
        self.assertEqual([self.free(n, body=empty)['body'] for n in (None, 1, 15, 30, 50, 82)],
                         [[(None, *x)] for x in ((10, 14), (10, 14), (10, 14), (14, 16), (18, 18), (18, 18))])

    def test_the_life_rune_falls_later(self):
        """Здоровье в гнезде — от руны той же ступени, а пока герою она не падает — от младшей; до первой не дошёл — 0, и здоровья в гнездо не
        ставят. Та, что уже стоит, даёт своё число."""
        def life(level, *runes):
            got = runeset.free(self.cat, {'body': self.item(body(props=[(EV, 300)], runes=runes, sockets=1))}, level)
            return got['body'][0].life
        self.assertEqual([life(n, (FIRE, 18)) for n in (None, 80, 57, 56, 37, 36, 11, 10)], [75, 75, 75, 60, 60, 30, 30, 0])
        self.assertEqual([life(n, (IRON, 14)) for n in (80, 10)], [30, 0])
        self.assertEqual([life(n) for n in (80, 40, 20, 5)], [75, 60, 30, 0])
        self.assertEqual([life(n, (LIFE, 90)) for n in (None, 80, 10)], [90] * 3)

    def test_what_stays(self):
        """Прочие вставки — сердцевина души, идол — стоят, где стояли; у кольца и оружия гнёзд для этих рун нет."""
        core = item_text('Нательные доспехи', 'Редкий', 'Проба', JACKET, props=[EV % 300], extra=[['Гнезда: S S'], ['+13% к сопротивлению хаосу (rune)']])
        self.assertEqual([x[0] for x in self.free(50, body=core).get('body', [])], [None])
        self.assertEqual(self.free(82, ring=ring(LINE[FIRE] % 20)), {})

    def test_what_the_other_inserts_give(self):
        """aside: из того, что дают вставки вещи, вычитаются только руны, которые переставляют."""
        item = self.item(body(props=[(EV, 300)], runes=[(FIRE, 18), (IRON, 18), (LIFE, 75)], sockets=3))
        p = itemstats.passport(self.cat, item)
        mine = runeset.part(self.cat, runeset.free(self.cat, {'body': item})['body'], 'Body Armour', p)
        self.assertEqual({s for s, v in itemstats.inserts(p).items() if v}, {FIRE, 'evasion', LIFE})
        self.assertEqual(runeset.aside(itemstats.inserts(p), mine), {})
        self.assertEqual(runeset.aside(dict(itemstats.inserts(p), mana=40), mine), {'mana': 40})

    def test_a_share_of_the_item(self):
        """Бонусы вещи герой получает наполовину (фокус при посохе) — и от рун половину: сопротивления и здоровья."""
        item = self.item(body(props=[(EV, 300)], runes=[(FIRE, 18), (LIFE, 90)], sockets=2))
        ss = runeset.free(self.cat, {'body': item})['body']
        self.assertEqual([(s.res, s.iron, s.life) for s in runeset.shared(self.cat, ss, (0.5, None))], [(9, 18, 37.5), (11, 20, 45)])
        self.assertEqual(runeset.shared(self.cat, ss, None), ss)


class HeroCase(Case):
    """Герой 80 уровня в плаще, перчатках, сапогах и шлеме; спрашивают о плаще или о кольце."""
    level, zone = 80, 79
    lists = {s: ([], ['life', 'es', 'evasion', 'res_fire', 'res_cold', 'res_lightning', 'res_chaos'], []) for s, _name, _cls in PLACES}

    def compare(self, worn, slot, new, tree=(), born=(), **kw):
        plan = dict(PLAN, lists=lists(**self.lists), floors={}, lowered={})
        keys = herostats.hero_keys(plan)
        hero = dict(self.hero('тест', extra={'тест': [['evasion_rating_+%', 100], ['maximum_life_+%', 50], *tree]}, level=self.level), **dict(born))
        return herostats.compare(self.cat, plan, slot, keys[slot], self.item(new), {keys[s]: {'at': 1.0, 'item': self.item(x)} for s, x in worn.items()},
                                 {}, self.zone, hero=hero, **kw)

    def sides(self, *a, **kw):
        """Стороны сравнения (runeset.Side): герой с надетым и герой с находкой."""
        seen, orig = [], runeset.Side.fit

        def fit(side):
            got = orig(side)
            seen.append(side)
            return got
        with mock.patch.object(runeset.Side, 'fit', fit):
            self.compare(*a, **kw)
        return seen

    def dressed(self, *runes, **other):
        """Надетое: два гнезда в плаще и по одному в перчатках, сапогах и шлеме; runes — что в них, по порядку (None — пусто)."""
        runes = list(runes) + [None] * (5 - len(runes))
        at = lambda *ks: dict(runes=[(k, 75 if k == LIFE else 18) for k in ks if k], sockets=len(ks))      # noqa: E731
        return dict({'body': body(LINE[FIRE] % 40, props=[(EV, 900)], **at(*runes[:2])),
                     'gloves': wear('Перчатки', 'Колючие наручи', LINE[COLD] % 45, '+90 к максимуму здоровья', props=[(EV, 200)], **at(runes[2])),
                     'boots': wear('Сапоги', 'Сапоги из кожи дракона', LINE[BOLT] % 38, props=[(EV, 250)], **at(runes[3])),
                     'helmet': wear('Шлемы', 'Тиара волшебника надзирателя', LINE[FIRE] % 30, '+80 к максимуму здоровья', props=[(ES, 100)], **at(runes[4])),
                     'ring': ring(LINE[COLD] % 40, LINE[BOLT] % 35)}, **other)


class BestTest(HeroCase):
    """Лучшая расстановка — та же, что у полного перебора."""

    def close(self, side):
        top = runeset.every(side)[0]
        self.assertLess(top[0] - side.worth(side.picks), 0.001, (side.picks, top[1]))

    def test_against_every_way(self):
        """Пять гнёзд — 3125 расстановок. Герои разные: по уклонению, по энергощиту, с пределом огня 80%, с сопротивлениями в избытке и в недостатке."""
        for name, tree in (('уклонение', []), ('щит', [['maximum_energy_shield_+%', 300]]), ('предел', [['base_maximum_fire_damage_resistance_%', 5]]),
                           ('много сопротивлений', [['base_resist_all_elements_%', 35]]), ('мало', [['base_resist_all_elements_%', -30]])):
            with self.subTest(name):
                sides = self.sides(self.dressed(IRON, IRON, FIRE, IRON, FIRE), 'ring', ring(LINE[FIRE] % 40, LINE[COLD] % 20), tree=tree)
                self.assertEqual([len(s.rows) for s in sides], [5, 5])
                for side in sides:
                    self.close(side)

    def test_against_every_way_at_random(self):
        rnd = random.Random(12)
        for n in range(12):
            worn = self.dressed(*(rnd.choice(runeset.KINDS + (None,)) for _i in range(5)),
                                ring=ring(*(LINE[s] % rnd.randint(5, 45) for s in rnd.sample((FIRE, COLD, BOLT), rnd.randint(0, 3)))))
            tree = [['base_resist_all_elements_%', rnd.randint(-40, 40)], ['evasion_rating_+%', rnd.randint(0, 300)]]
            for side in self.sides(worn, 'ring', ring(LINE[rnd.choice((FIRE, COLD, BOLT))] % rnd.randint(5, 45)), tree=tree):
                with self.subTest(n=n):
                    self.close(side)

    def test_what_life_is_worth(self):
        """Умения удерживают часть здоровья — из руны доходит остальное; здоровья у героя 1 («Иммунитет к хаосу (Chaos Inoculation)») — её не ставят,
        как и герою, которому она ещё не падает."""
        worn, new = self.dressed(IRON, LIFE, FIRE, None, FIRE), ring(LINE[FIRE] % 40, LINE[COLD] % 20)
        ci = next(gid for gid, r in self.cat['stats']['taken'].items() if r.get('as') == 'ci')
        for name, kw, there in (('как есть', {}, True), ('удержано', {'born': {'held': 60}}, True), ('здоровье 1', {'born': {
                'asked': {ci: [1]}, 'voided': frozenset({LIFE})}, 'tree': [['base_maximum_energy_shield', 900]]}, False)):
            with self.subTest(name):
                sides = self.sides(worn, 'ring', new, **kw)
                self.assertEqual([LIFE in s.picks for s in sides], [there] * 2)
                for side in sides:
                    self.close(side)
        with mock.patch.object(HeroCase, 'level', 10):
            low = self.dressed(IRON, None, FIRE, None, FIRE)
            self.assertEqual([LIFE in s.picks for s in self.sides(low, 'ring', new)], [False] * 2)
            self.assertNotIn(LIFE, {kind for _now, kind, _at in (self.compare(low, 'ring', new).get('swap') or {'runes': ()})['runes']})

    def test_the_numbers_are_of_the_whole_model(self):
        """Герой, каким его меряют (Side.wearing), — тот же, кого посчитает модель героя, если руны и правда так переставить."""
        for picks in ((FIRE, COLD, BOLT, IRON, IRON), (IRON,) * 5, (BOLT, BOLT, BOLT, COLD, COLD), (LIFE, IRON, LIFE, COLD, LIFE)):
            side = self.sides(self.dressed(IRON, IRON, FIRE, None, FIRE), 'ring', ring(LINE[FIRE] % 40))[0]
            order = [s.place for s, _way in side.rows]
            asked = dict(zip(('body/', 'body/ 2', 'gloves/', 'boots/', 'helmet/'), picks))
            put = [asked.pop(p) if p in asked else asked.pop(p + ' 2') for p in order]
            got = side.wearing(put)
            worn = {k: self.item(x) for k, x in self.dressed(*picks).items()}
            pairs = [(itemstats.passport(self.cat, x), x.get('cls_id')) for x in worn.values()]
            hero = self.hero('тест', extra={'тест': [['evasion_rating_+%', 100], ['maximum_life_+%', 50]]}, level=self.level)
            true = heromodel.totals(self.cat, hero, pairs)
            for s in side.sids:
                self.assertAlmostEqual(got[s]['total'], true[s]['total'], delta=2 if s in runeset.OWN + (LIFE,) else 0.001, msg=(picks, s))


class TurnedTest(HeroCase):
    """Доспех превращает всю броню героя в уклонение, а узел растит «уклонение от нательного доспеха»."""
    PICKS = ((IRON,) * 5, (IRON, FIRE, IRON, COLD, IRON), (FIRE, LIFE, COLD, IRON, BOLT), (BOLT, BOLT, IRON, FIRE, COLD))

    def test_iron_in_the_sockets(self):
        """Железо растит обе части числа доспеха, и узел «от нательного доспеха» ложится на обе; у шлема с бронёй — только общие проценты.
        Числа героя, каким его меряют, — те же, что у модели героя с такими рунами."""
        turns, armour = self.cat['lang']['ru']['stats']['converts_all_armour_to_evasion_rating'][0], 'Броня: %d'
        for grow in (0, 100):
            tree = [['evasion_rating_+%', 100], ['maximum_life_+%', 50], ['body_armour_evasion_rating_+%', grow]]

            def dressed(*runes):
                at = lambda *ks: dict(runes=[(k, 75 if k == LIFE else 18) for k in ks if k], sockets=len(ks))      # noqa: E731
                return self.dressed(*runes, body=body(LINE[FIRE] % 40, turns, props=[(armour, 700), (EV, 600)], **at(*runes[:2])),
                                    helmet=wear('Шлемы', 'Тиара волшебника надзирателя', LINE[FIRE] % 30, props=[(armour, 300)], **at(runes[4])))
            side = self.sides(dressed(IRON, IRON, FIRE, None, FIRE), 'ring', ring(LINE[FIRE] % 40), tree=tree[2:])[0]
            order, seen = [s.place for s, _way in side.rows], set()
            for picks in self.PICKS:
                asked = dict(zip(('body/', 'body/ 2', 'gloves/', 'boots/', 'helmet/'), picks))
                put = [asked.pop(p) if p in asked else asked.pop(p + ' 2') for p in order]
                got = side.wearing(put)
                pairs = [(itemstats.passport(self.cat, x), x.get('cls_id')) for x in map(self.item, dressed(*picks).values())]
                true = heromodel.totals(self.cat, self.hero('тест', extra={'тест': tree}, level=self.level), pairs)
                self.assertEqual((got['armour']['total'], true['armour']['total']), (0, 0))
                self.assertAlmostEqual(got['evasion']['total'], true['evasion']['total'], delta=5, msg=(grow, picks))
                seen.add(true['evasion']['total'])
            self.assertGreater(max(seen) - min(seen), 100)


class LaidTest(HeroCase):
    """laid: у героя с находкой в гнезде уже стоит руна атрибута — остальные руны делят то, что осталось."""

    def test_the_socket_of_an_attribute_rune(self):
        worn, new = self.dressed(FIRE, IRON, IRON, IRON, FIRE), ring(LINE[COLD] % 40, LINE[BOLT] % 35, '+60 к максимуму здоровья')
        plain = self.compare(worn, 'ring', new)
        boots = self.item(wear('Сапоги', 'Сапоги из кожи дракона', LINE[BOLT] % 38, '+12 к интеллекту (rune)', props=[(EV, 250)], sockets=1))
        got = self.compare(worn, 'ring', new, laid={'boots/': boots})
        self.assertLess(got['whole']['total'], plain['whole']['total'])
        # руна атрибута стоит в сапогах, и другой туда не зовут; у героя сейчас всё прежнее
        self.assertNotIn('boots/', {place for _now, _kind, places in (got.get('swap') or {'runes': ()})['runes'] for place in places})
        side = lambda st, k: {ln['id']: ln[k] for ln in st['lines'] if ln['id'] in ('life', 'evasion')}      # noqa: E731
        self.assertEqual(side(got, 'hero').get('life'), side(plain, 'hero').get('life'))
        self.assertEqual(self.compare(worn, 'ring', new, laid={})['whole'], plain['whole'])
        mine = self.sides(worn, 'ring', new, laid={'boots/': boots})
        self.assertEqual([sum(s.place == 'boots/' for s, _way in side.rows) for side in mine], [1, 0])


class WordTest(HeroCase):
    """Слово окна: обе стороны — с лучшими рунами."""
    STANDS = ((IRON, IRON, FIRE, IRON, FIRE), (FIRE, FIRE, FIRE, FIRE, FIRE), (IRON,) * 5, (), (COLD, BOLT, None, FIRE, IRON), (LIFE, IRON, LIFE, LIFE, BOLT))
    LOW = [['base_resist_all_elements_%', -30]]         # сопротивлений мало: руны держат их у предела

    def test_the_word_does_not_depend_on_what_is_in_the_sockets(self):
        """Один и тот же предмет герою с железом, рунами огня, вперемешку и с пустыми гнёздами — одно слово и один процент."""
        for new in (ring(LINE[FIRE] % 45, LINE[COLD] % 30), ring(LINE[FIRE] % 12), ring('+120 к максимуму здоровья', LINE[BOLT] % 20)):
            got = [self.compare(self.dressed(*stand), 'ring', new) for stand in self.STANDS]
            # пустое гнездо без единой руны у героя — ступени 18, как и стоящие
            self.assertEqual(len({(st['verdict'], st['whole']['total'], str(herostats.said(st))) for st in got}), 1,
                             [(st['verdict'], st['whole']['total']) for st in got])

    def test_a_capped_element_is_worth_its_rune(self):
        """Огонь героя держат на пределе руны. Кольцо с огнём взамен холода и молнии: сами по себе они ушли бы за так, а с рунами холода и молнии
        вместо огня герой почти такой же."""
        ask = self.dressed(IRON, IRON, FIRE, IRON, FIRE), 'ring', ring(LINE[FIRE] % 45, LINE[COLD] % 30), self.LOW
        self.assertIn(self.compare(*ask)['verdict'], ('same', 'better'))
        with mock.patch.object(runeset, 'free', lambda *a, **k: {}):
            self.assertEqual(self.compare(*ask)['verdict'], 'worse')

    def test_a_stat_the_runes_give_back_is_no_row(self):
        """Сопротивление, что у предметов разное, а у героя с лучшими рунами одно и то же, — не строка: «75 → 75%» не говорит ничего. И
        «не в счёт» его не зовут (dealt: server._offs): от него зависит, какие руны свободны."""
        worn, back = self.dressed(IRON, IRON, FIRE, IRON, FIRE), 0
        for got, new in (({FIRE, BOLT}, ring(LINE[FIRE] % 18, LINE[COLD] % 40, LINE[BOLT] % 17)), (set(), ring('+90 к максимуму здоровья')),
                         ({BOLT}, ring(LINE[COLD] % 40, LINE[BOLT] % 17, '+90 к максимуму здоровья'))):
            st = self.compare(worn, 'ring', new, self.LOW)
            rows = {ln['id']: ln for ln in st['lines'] if ln.get('firm')}
            self.assertEqual([s for s, ln in rows.items() if ln['hero'] == ln['heroNew']], [])
            same = {s for s, (a, b) in st['fitted'].items() if a == b}
            self.assertFalse(same & set(rows))
            self.assertLessEqual(same & got, set(st['dealt']['stats']))
            self.assertLessEqual(got, same)
            back += len(got)
        self.assertGreater(back, 0)

    def test_the_new_item_has_the_sockets_of_the_worn_one(self):
        """Своих рун и гнёзд у находки не считают: она меряется с гнёздами надетой, какими бы ни были её."""
        worn = self.dressed(IRON, IRON, FIRE, IRON, FIRE)
        plain, rich = (body(LINE[FIRE] % 40, props=[(EV, 900)], **kw) for kw in ({}, {'runes': [(COLD, 22), (COLD, 22)], 'sockets': 2}))
        got = [self.compare(worn, 'body', x) for x in (plain, rich)]
        self.assertEqual({(st['verdict'], st['whole']['total']) for st in got}, {('same', 0)})

    def test_which_runes_to_change(self):
        """swap называет руны, которых не хватает герою с находкой, и гнёзда одним местом; bare — насколько он слабее нынешнего без этой замены."""
        worn = self.dressed(FIRE, FIRE, FIRE, FIRE, FIRE)
        st = self.compare(worn, 'ring', ring(LINE[FIRE] % 45, '+60 к максимуму здоровья'))
        swap = st['swap']
        self.assertTrue(all(now == FIRE and kind in (COLD, BOLT, IRON, LIFE) and len(set(places)) == len(places) for now, kind, places in swap['runes']), swap)
        self.assertIn(LIFE, {kind for _now, kind, _places in swap['runes']})
        self.assertLessEqual(swap['bare'], -herostats.NOTED)
        told = str(i18n.render(herostats.runes_said(st, NAMES, 'ru'), 'ru'))
        self.assertRegex(told, r'^сначала руны: огонь → (холод|молния|железо|здоровье) \(.*(перчатки|шлем|сапоги|нательный доспех).*\).*, без них выживаемость −\d+%$')
        self.assertIn('огонь → здоровье (', told)
        self.assertNotIn('Перчатки', told)

    def test_runes_the_hero_needs_anyway(self):
        """Те же руны нужны герою и без находки, а гнёзд у неё нет: о рунах — ни слова, как бы их ни не хватало. Кольцо, с которым лучшие руны другие, и
        доспех, в чьи гнёзда их вставлять, — называют."""
        worn, same = self.dressed(IRON, IRON, FIRE, IRON, FIRE), (LINE[COLD] % 40, LINE[BOLT] % 35)
        life = '+90 к максимуму здоровья'
        for slot, new, named in (('ring', ring(*same, life), False), ('ring', ring(*same, '30% увеличение уклонения'), False), ('ring', ring(life), True),
                                 ('body', body(LINE[FIRE] % 40, life, props=[(EV, 900)]), True)):
            with self.subTest(new):
                was, soon = (side.changes() for side in self.sides(worn, slot, new))
                self.assertTrue(was and soon)
                self.assertEqual(was == soon, slot == 'body' or not named)
                st = self.compare(worn, slot, new)
                self.assertEqual((st.get('swap') is not None, herostats.runes_said(st, NAMES, 'ru') is not None), (named, named))

    def test_a_percent_inside_survivability_is_told_once(self):
        """«30% увеличение уклонения», которое ищет список слота, — внутри «Выживаемости героя»: сколько оно дало герою, говорит её часть «Уклонение».
        Выживаемость та же — строка остаётся: больше о свойстве не скажет никто."""
        cat, _found = gamedata.with_stats(self.cat, None, refs=['evasion_rating'])
        self.assertEqual(cat['stats']['stats']['evasion_rating']['ids'], ['evasion_rating_+%'])
        worn, same = self.dressed(IRON, IRON, FIRE, IRON, FIRE), (LINE[COLD] % 40, LINE[BOLT] % 35)
        with mock.patch.object(type(self), 'cat', cat), mock.patch.object(type(self), 'lists', dict(self.lists, ring=([], ['life', 'evasion_rating'], []))):
            for new, want in ((ring(*same, '30% увеличение уклонения'), {herostats.SURVIVAL, 'evasion'}), (ring(*same, '20% увеличение урона от огня'), set())):
                self.assertEqual({ln['id'] for ln in self.compare(worn, 'ring', new)['lines']}, want)

    def test_a_rune_of_the_new_item_goes_first(self):
        """В находку руны всё равно вставляют новые, а руну в надетом меняют, только если без неё не обойтись: старая пропадёт."""
        for slot, runes, new, told in (
                ('gloves', [LIFE, LIFE, LIFE, BOLT, LIFE], wear('Перчатки', 'Колючие наручи', '+120 к максимуму здоровья', props=[(EV, 260)]),
                 [(LIFE, FIRE, ['gloves/'])]),
                ('helmet', [COLD, FIRE, BOLT, LIFE, BOLT], wear('Шлемы', 'Тиара волшебника надзирателя', '+120 к максимуму здоровья', props=[(ES, 120)]),
                 [(COLD, FIRE, ['body/']), (BOLT, FIRE, ['helmet/'])])):
            with self.subTest(slot):
                side = self.sides(self.dressed(*runes), slot, new, [['base_resist_all_elements_%', -20]])[1]
                self.assertEqual({s.place for (s, _way), mine in zip(side.rows, side.fresh) if mine}, {slot + '/'})
                self.assertEqual(side.changes(), told)
                self.assertGreaterEqual(side.worth(side.nearest()), side.worth(side.picks) - runeset.CALL)

    def test_the_nearest_runes_at_random(self):
        """Расстановка, которую называет окно, не слабее лучшей больше чем на процент (CALL), а рун в надетом меняет не больше, чем лучшая: ради
        меньшего руну не зовут, и такие герои среди этих есть. Надетое меряют без
        находки — и чужих гнёзд у него нет."""
        rnd, saved = random.Random(31), 0
        for n in range(25):
            runes = [rnd.choice(runeset.KINDS) for _i in range(5)]
            new = wear('Сапоги', 'Сапоги из кожи дракона', *(LINE[s] % rnd.randint(10, 45) for s in rnd.sample((FIRE, COLD, BOLT), rnd.randint(0, 2))),
                       '+%d к максимуму здоровья' % rnd.randint(20, 140), props=[(EV, rnd.randint(150, 320))])
            with self.subTest(n):
                side = self.sides(self.dressed(*runes), 'boots', new, tree=[['base_resist_all_elements_%', rnd.randint(-30, 30)]])[1]
                at, best = side.nearest(), side.kept(side.picks)
                lost = lambda q: sum(a != b for a, b, mine in zip(q, side.now, side.fresh) if not mine)        # noqa: E731
                self.assertGreaterEqual(side.worth(at), side.worth(best) - runeset.CALL)
                self.assertLessEqual(lost(at), lost(best))
                swaps = lambda q: sum(a != b for a, b in zip(q, side.now))        # noqa: E731
                self.assertLessEqual(swaps(at), swaps(side.nearest(runeset.NEAR)))
                saved += swaps(at) < swaps(side.nearest(runeset.NEAR))
        self.assertGreater(saved, 0)

    def test_nothing_to_change(self):
        """Руны стоят как лучше — менять нечего: ни у сравнения, ни в причине о них ни слова."""
        side = None
        orig = runeset.Side.fit

        def fit(x):
            nonlocal side
            got = orig(x)
            side = side or x
            return got
        with mock.patch.object(runeset.Side, 'fit', fit):
            self.compare(self.dressed(IRON, IRON, FIRE, IRON, FIRE), 'ring', self.dressed()['ring'])
        best = dict(zip(('b1', 'b2', 'gloves/', 'boots/', 'helmet/'), [None] * 5))
        seen = []
        for (s, _way), kind in zip(side.rows, side.picks):
            place = 'b%d' % (1 + seen.count('body/')) if s.place == 'body/' else s.place
            seen.append(s.place)
            best[place] = kind
        st = self.compare(self.dressed(*best.values()), 'ring', ring(LINE[COLD] % 40, LINE[BOLT] % 35, '+20 к максимуму здоровья'))
        self.assertIsNone(st.get('swap'))
        self.assertIsNone(herostats.runes_said(st, {}, 'ru'))
        self.assertEqual(st['verdict'], 'better')

    def test_the_way_back_is_the_mirror(self):
        """«Туда» и «обратно» — обратный процент: мера у обеих сторон одна."""
        a, b = self.dressed(IRON, IRON, FIRE, IRON, FIRE), ring(LINE[FIRE] % 40, '+90 к максимуму здоровья')
        there, back = self.compare(a, 'ring', b), self.compare(dict(a, ring=b), 'ring', a['ring'])
        self.assertAlmostEqual((1 + there['whole']['total'] / 100.0) * (1 + back['whole']['total'] / 100.0), 1, delta=0.02)


if __name__ == '__main__':
    unittest.main()
