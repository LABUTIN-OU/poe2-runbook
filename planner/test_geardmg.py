# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""«Урон героя» в сравнении вещей (geardmg): свойства урона меряются вместе — уроном героя с одной вещью и с другой. Числа
проверок сосчитаны вручную: весь урон учебного героя — «Удар гадюки» одним кинжалом, и прибавку вещи видно на бумаге. Меряет здесь
прежний счёт программы (geardmg.Own) — тот, что считает и героев, каких Path of Building не берёт; сам Path of Building — test_pobcount.

Запуск: python -X utf8 -m unittest planner.test_geardmg"""
import copy
import json
import math
import os
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import geardmg  # noqa: E402
import hands  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import invest  # noqa: E402
import pobcount  # noqa: E402
import test_craftcore  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_invest as ti  # noqa: E402
import test_pathonce as once  # noqa: E402
import weapondmg  # noqa: E402
from itemtext import short  # noqa: E402

RULES = Path(HERE).parent / 'knowledge' / 'damage-rules.json'


class FakeKeeper:
    """Вместо счёта Path of Building (pobcount.Keeper): answer — его ответ о любом герое (None — ещё открывает, False — не посчитать),
    heroes — каких героев он берёт; остальных меряет прежний счёт."""

    def __init__(self, answer=False, heroes=()):
        self.answer, self.speech, self.rules, self.asked = answer, None, pobcount.Rules(RULES), None
        self.rules.heroes, self.lost = frozenset(heroes), ()

    def without(self, _hero):
        return self.lost

    def words(self, cat):
        self.speech = self.speech or pobcount.Speech(cat)
        return self.speech

    def config(self, level):
        return self.rules.config(level)

    def get(self, _cat, hero, _codes=()):
        self.asked = hero
        return self.answer

    def late(self):
        return False

    def fights(self, _count, _asks):
        """Бои с боссами меряет test_bossfight."""

    def tell(self, count, asks, then):
        """Из чего урон предмета: настоящий счёт отвечает в своём потоке, этот — сразу."""
        count.many(asks)
        then()


DAMAGE, WHOLE = herostats.DAMAGE, herostats.SURVIVAL
FLAT = 'attack_minimum_added_physical_damage_attack_maximum_added_physical_damage'
SPEED, ES, LIFE, FIRE = 'attack_speed', 'es', 'life', 'res_fire'
SLOTS = [{'id': 'weapon', 'name': 'Оружие', 'classes': ['Dagger'], 'gear': 'Dagger'},
         {'id': 'gloves', 'name': 'Перчатки', 'classes': ['Gloves'], 'gear': 'Gloves dex_int_armour'},
         {'id': 'amulet', 'name': 'Амулет', 'classes': ['Amulet'], 'gear': 'Amulet'},
         {'id': 'ring', 'name': 'Кольцо', 'classes': ['Ring'], 'gear': 'Ring'}]


def lists(order=(), add=(), tie=()):
    return dict(zip(('order', 'sum', 'tie'), ([{'id': s} for s in x] for x in (order, add, tie))))


class GearCase(ti.HeroCase):
    """Герой с кинжалом (урон 12–27, 1,90 атаки в секунду, шанс крита 15%, крит — вдвое) и перчатками. План ищет на
    перчатках энергощит, плоский урон и сопротивления, «если остальное равно» — скорость атаки; о крите он молчит."""
    slots = SLOTS
    GLOVES = lists(add=(ES, FLAT, FIRE), tie=(SPEED,))
    stages = [dict(ti.STAGES[0], stats=lists(add=(LIFE, 'local_physical_damage')), slotStats={'gloves': GLOVES})]
    DAGGER = ['Физический урон: 12-27 (augmented)', 'Шанс критического удара: 15,00%', 'Атак в секунду: 1,90']
    HIT, CRITS = (12 + 27) / 2.0, 0.15         # средний удар кинжала и шанс крита

    def setUp(self):
        super().setUp()
        self.app.counter = FakeKeeper()
        self.wear(self.dagger('LocalIncreasedPhysicalDamagePercent5'))

    def gloves(self, *mods, es=40, rarity='Редкий', extra=()):
        """Перчатки: mods — (свойство игры, число) или само свойство, extra — ещё секции текста."""
        return tc.item_text('Перчатки', rarity, 'Проба', 'Витые обмотки', props=['Уклонение: 40', 'Энергетический щит: %d' % es], ilvl=60, extra=extra,
                            mods=[tc.mod_text(self.cat, *(m if isinstance(m, tuple) else (m,))) for m in mods])

    # плоский урон 8–14 (в среднем 11) и 10% скорости атаки — надетые; 34% шанса крита — новые
    WORN = ('AddedPhysicalDamage6', ('IncreasedAttackSpeed2', 10))
    NEW = (('CriticalStrikeChance5', 34),)

    def row(self, text, lang='ru', slot='gloves'):
        """Ответ окна на копию text у слота slot: (строка ответа, строка «Урон героя» или None)."""
        with self.app.cond:
            self.app.view_json(lang)
            self.assertTrue(self.app.take_copy(text, ts=300.0))
            got = json.loads(self.app.view_json(lang))['copy']
        row = next(r for r in got['rows'] if r['slot'] == slot)
        return row, next((ln for ln in row['st']['lines'] if ln['id'] == DAMAGE), None)

    # счёт пути и его вопросы — как в test_pathonce
    core, place, path = test_craftcore.CoreCase.core, once.OnceCase.place, once.OnceCase.path
    whole, questions, check = once.SameTest.whole, once.SameTest.questions, once.SameTest.check

    def factor(self, flat=0, speed=0, crit=0):
        """Урон героя с вещью — против голых рук, на бумаге: удар × скорость × (1 + шанс крита × 100%)."""
        return (self.HIT + flat) / self.HIT * (1 + speed / 100.0) * (1 + self.CRITS * (1 + crit / 100.0))


class StopTest(unittest.TestCase):
    """С одним из двух предметов у героя нет урона вовсе."""

    def test_it_decides_before_the_list_of_the_slot(self):
        """Список слота ставит первым дух — но герой без урона не стал бы лучше ни с каким духом. База, названная планом, решает прежде."""
        spirit = {'id': 'spirit', 'cls': 'scarce', 'd': 0.9, 'delta': 1, 'minor': False, 'group': 'order'}
        none = {'id': DAMAGE, 'cls': 'grow', 'd': -20.0, 'delta': -1, 'minor': False, 'group': 'sum', 'worth': -3.0}
        base = {'id': 'base', 'cls': 'base', 'd': 1, 'delta': 1, 'minor': False}
        flip = lambda ln: dict(ln, d=-ln['d'], delta=-ln['delta'])      # noqa: E731

        def told(*lines):
            lines = [dict(ln) for ln in lines]
            return herostats.tally(lines)[0], [ln['id'] for ln in lines if ln.get('decides')]
        self.assertEqual(told(spirit, none), ('better', ['spirit']))
        none['stops'] = True
        self.assertEqual(told(spirit, none), ('worse', [DAMAGE]))
        self.assertEqual(told(flip(spirit), flip(none)), ('better', [DAMAGE]))
        self.assertEqual(told(base, spirit, none), ('better', ['base']))


class SocketTest(GearCase):
    """Гнездо у героя одно, и в нём самоцвет, который даёт урон."""
    plan_tree = {'phases': [{'id': 'main', 'name': 'Основа', 'nodes': [{'id': 'jewel_slot1969', 'name': 'Гнездо для самоцвета', 'kind': 'socket'}]}]}
    log_text = ti.LOG + ('2026/12/20 21:11:30 1 a [INFO Client 1] Successfully allocated passive skill id: jewel_slot1969, name: Гнездо для '
                         'самоцвета\n')

    def test_every_socket_is_filled(self):
        """Пустых гнёзд нет — «Крафт», ещё только собирая себя, меряет уроном героя, чей самоцвет слабее (Desk.ref_place), и окно отвечает."""
        jewel = lambda n: tc.item_text('Самоцветы', 'Редкий', 'Проба', 'Рубин', ilvl=60, mods=[tc.mod_text(self.cat, 'JewelPhysicalDamage', n)])     # noqa: E731
        self.wear(jewel(12))
        self.assertEqual(self.desk().ref_place('jewels'), 'jewels/jewel_slot1969')
        with self.app.cond:
            self.assertTrue(self.app.take_copy(jewel(8), ts=300.0))
            row = next(r for r in self.app.view()['copy']['rows'] if r['row'] == 'jewel:jewel_slot1969')
        self.assertEqual((row['verdict'], [ln['id'] for ln in row['st']['lines']]), ('worse', [DAMAGE]))


class CaseTest(GearCase):
    """Случай автора 26.12.2026: новые перчатки снимают плоский урон и скорость атаки, дают крит и энергощит."""

    def test_the_loss_of_damage_decides(self):
        """Урон героя — одной строкой: с 11 урона и 10% скорости к 34% крита — на 39% меньше; энергощит +10 этого не стоит."""
        self.wear(self.gloves(*self.WORN))
        row, ln = self.row(self.gloves(*self.NEW, es=50))
        want = self.factor(crit=34) / self.factor(flat=11, speed=10) - 1
        self.assertEqual(round(100 * want), -39)
        self.assertEqual((ln['rel'], ln['delta'], ln['arm'], ln['name'], ln['group']), (-39, -1, True, 'Урон героя', 'sum'))
        self.assertAlmostEqual(ln['new'] / float(ln['now']) - 1, want, delta=0.01)
        self.assertEqual(row['verdict'], 'worse')
        self.assertNotIn(row['answer']['kind'], ('wear', 'keep'))
        # своих строк у свойств урона нет, и «не в счёт» они не названы
        self.assertEqual([x['id'] for x in row['st']['lines']], [WHOLE, ES, DAMAGE])
        self.assertFalse([o['text'] for o in row['answer'].get('offs') or [] if 'урон' in o['text'] or 'крит' in o['text'] or 'атак' in o['text']])

    def test_the_goal_of_the_shield_does_not_outweigh_the_damage(self):
        """Энергощит — итог героя, как урон: цель плана «от 45» закрывают только новые, а урона с ними на 39% меньше — хуже."""
        self.plan_goals([{'id': 'gloves-es', 'slot': 'gloves', 'part': 'stat', 'stat': ES, 'min': 45, 'title': 'Энергетический щит от 45'}])
        self.wear(self.gloves(*self.WORN))
        row, ln = self.row(self.gloves(*self.NEW, es=50))
        self.assertEqual((row['verdict'], row['st']['by']['id'], ln['rel']), ('worse', DAMAGE, -39))

    def plan_goals(self, goals):
        self.app.plan['goals'] += goals
        self.app.state_version += 1

    def test_damage_kept_is_better(self):
        """Тот же плоский урон и скорость, ещё 34% крита: +4% урона — и крит в счёте, хотя план его не назвал."""
        self.wear(self.gloves(*self.WORN))
        row, ln = self.row(self.gloves(*(self.WORN + self.NEW), es=50).replace('Проба', 'Находка'))
        want = self.factor(flat=11, speed=10, crit=34) / self.factor(flat=11, speed=10) - 1
        self.assertEqual((row['verdict'], ln['rel'], round(100 * want)), ('better', 4, 4))

    def test_a_plain_copy_is_the_same_item(self):
        """Простой копией (Ctrl+C) вещь меняет урон на столько же — и рядом с собственным свойством: пометка в ней есть у него одного."""
        own = [['Добавляет от 1 до 4 физического урона к атакам (implicit)']]
        want = int(round(100 * (self.factor(crit=34) / self.factor(flat=11 + 2.5, speed=10) - 1)))
        for look in (str, short):
            self.wear(look(self.gloves(*self.WORN, extra=own)))
            for new in (str, short):
                self.assertEqual(self.row(new(self.gloves(*self.NEW, es=50)))[1]['rel'], want, (look, new))

    def test_the_first_gloves_of_the_hero(self):
        """Слот пуст — сравнение с голыми руками."""
        _row, ln = self.row(self.gloves(*self.WORN))
        self.assertEqual(ln['rel'], int(round(100 * (self.factor(flat=11, speed=10) / self.factor() - 1))))
        self.assertGreater(ln['d'], 1.0)        # плоский урон и скорость вместе — больше одного лучшего аффикса

    def test_a_noticed_difference_is_not_small(self):
        """6% урона — уже разница, хотя лучший аффикс слота прибавляет герою 80% и его доля здесь мала: строка не приглушена."""
        self.wear(self.gloves())
        with mock.patch.object(geardmg.Meter, 'unit', return_value=1.8):
            row, ln = self.row(self.gloves(('IncreasedAttackSpeed1', 6)))
        self.assertEqual((ln['rel'], ln['d'], ln['minor'], row['verdict']), (6, herostats.TIE, False, 'better'))

    def test_the_deciding_words_say_the_numbers_of_the_row(self):
        """«Решает урон героя: 20,4 → 35,2» — теми же числами, что в строке рядом: тысячи слитно, дробь знаком языка страницы."""
        self.wear(self.gloves(es=50))
        said = {}
        for lang in ('ru', 'en', 'de', 'tr'):
            row, ln = self.row(self.gloves(*self.WORN), lang)
            said[lang] = row['answer']['by']
            self.assertEqual((ln['now'], ln['new']), (20.4, 35.2))
        self.assertEqual(said, {'ru': 'решает урон героя: 20,4 → 35,2', 'en': 'decided by hero damage: 20.4 → 35.2',
                                'de': 'entscheidet: Schaden des Helden 20,4 → 35,2', 'tr': 'belirleyen Karakter hasarı: 20,4 → 35,2'})
        self.assertEqual([str(invest.Words.number(x)) for x in (4034, 3563.96, 1234.5)], ['4034', '3564', '1234,5'])

    def test_a_plain_base_has_no_damage_of_its_own(self):
        """«База лучше» (оставить под крафт) — сравнение одних баз: урон строк новой вещи её базе не засчитан. Сама вещь — два числа: урон
        выше, живучесть ниже."""
        self.wear(self.gloves(('FireResist4', 25)))
        row, ln = self.row(self.gloves(('IncreasedAttackSpeed2', 10), rarity='Волшебный'))
        self.assertEqual((row['verdict'], row['answer']['kind'], ln['delta'], row['st']['basis']), ('same', 'keep', 1, None))

    def test_no_difference_no_row(self):
        """Урон с обеими перчатками один — строки о нём нет."""
        self.wear(self.gloves(*self.WORN))
        _row, ln = self.row(self.gloves(*self.WORN, es=60))
        self.assertIsNone(ln)

    def test_an_item_whose_list_names_no_damage(self):
        """Список слота урона не ищет (амулет: здоровье) — строка есть и там, последней в «складываются»."""
        amulet = lambda *m: tc.item_text('Амулеты', 'Редкий', 'Проба', 'Лунный амулет', ilvl=60, mods=[tc.mod_text(self.cat, *x) for x in m])  # noqa: E731
        self.wear(amulet(('CriticalStrikeChance5', 34)))
        row, ln = self.row(amulet(('IncreasedLife1', 15)), slot='amulet')
        self.assertEqual((ln['rel'], ln['group'], row['st']['lines'][-1]['id']), (int(round(100 * (self.factor() / self.factor(crit=34) - 1))), 'sum', DAMAGE))

    def test_a_weapon_stays_on_its_own_damage(self):
        """Прежний счёт урона оружием героя не меряет: у кинжала строка одна — «Урон оружия», урона героя рядом с ней нет."""
        weak = self.dagger(props=['Физический урон: 6-14'] + self.DAGGER[1:])
        row, ln = self.row(weak, slot='weapon')
        self.assertIsNone(ln)
        self.assertEqual([x['short'] for x in row['st']['lines'] if x.get('arm')], ['Урон оружия'])
        # план урона на оружии не назвал — о нём он и не спрашивал: ответ прежний, без строки урона
        self.app.plan['stages'][0]['stats'] = lists(add=(LIFE,))
        self.app.state_version += 1
        row, ln = self.row(weak, slot='weapon')
        self.assertEqual((ln, row['verdict'], row['st']['lines']), (None, 'same', []))

    def test_every_language(self):
        """Название строки — на каждом языке страниц, без русских букв."""
        self.wear(self.gloves(*self.WORN))
        new = self.gloves(*self.NEW, es=50)
        for lang in (x['code'] for x in i18n.languages()):
            row, ln = self.row(new, lang)
            self.assertEqual(ln['rel'], -39, lang)
            self.assertTrue(lang == 'ru' or not i18n.CYR.search(ln['name'] + ln['short'] + str(row['answer'].get('why'))), (lang, ln['name']))


class SharesTest(GearCase):
    """Из чего «Урон героя» (Meter.shares): строки предметов словами игры и доля урона каждой. Слова автора 2026-12-30: «разве уровень
    камня не влияет напрямую на урон? и что считается уроном» — картинку окна он принял в тот же день."""
    FLAT_LINE, SPEED_LINE = 'Добавляет от 8 до 14 физического урона к атакам', '10% повышение скорости атаки'

    def parts(self, worn, new):
        """Расшифровка урона новой вещи против надетой: [(строка, прибавила ли, процент)]."""
        self.wear(worn)
        ln = self.row(new)[1]
        return ln and [(x['text'], x['up'], x['rel']) for x in ln.get('of') or ()]

    def test_what_is_lost_and_what_is_got(self):
        """Надетое — сколько герой теряет без строки, новое — сколько получает с нею; большие — первыми. Энергощит урона не даёт."""
        f, share = self.factor, lambda a, b: int(round(100 * (a / b - 1)))       # noqa: E731
        want = [(self.FLAT_LINE, False, share(f(speed=10), f(flat=11, speed=10))), (self.SPEED_LINE, False, share(f(), f(speed=10))),
                ('34% повышение шанса критического удара', True, share(f(crit=34), f()))]
        self.assertEqual([x[2] for x in want], [-36, -9, 4])
        self.assertEqual(self.parts(self.gloves(*self.WORN), self.gloves(*self.NEW, es=50)), want)

    def test_one_property_on_both(self):
        """Свойство на обоих — одной строкой: сколько меняет его другое число. Равное на обоих не даёт и не отнимает ничего."""
        worn, new = self.gloves(*self.WORN), self.gloves('AddedPhysicalDamage6', ('IncreasedAttackSpeed2', 5))
        self.assertEqual(self.parts(worn, new), [('10 → 5% повышение скорости атаки', False, -5)])
        self.assertEqual(self.parts(new, worn), [('5 → 10% повышение скорости атаки', True, 5)])

    def test_a_small_share_is_not_shown(self):
        """2% скорости у того же урона — меньше порога, 1% урона: в расшифровке такого нет."""
        worn, new = self.gloves(*self.WORN), self.gloves('AddedPhysicalDamage6', ('IncreasedAttackSpeed2', 10), ('CriticalStrikeChance5', 5)).replace('Проба', 'Находка')
        self.assertEqual(self.parts(worn, new), [])
        with mock.patch.object(geardmg, 'SEEN', 0.001):
            self.app.state_version += 1
            self.assertEqual(self.parts(worn, new), [('5% повышение шанса критического удара', True, 1)])

    def test_the_inserts_are_not_its_lines(self):
        """Руны ставят заново у обеих сторон: в расшифровке их нет, а доли остальных строк — с ними, как у героя на деле."""
        rune = [['Гнезда: S'], ['Добавляет от 1 до 4 физического урона к атакам (rune)']]
        got = self.parts(self.gloves(*self.WORN, extra=rune), self.gloves(*self.NEW, es=50))
        self.assertEqual([x[0] for x in got], [self.FLAT_LINE, self.SPEED_LINE, '34% повышение шанса критического удара'])
        self.assertEqual(got[0][2], int(round(100 * (self.factor(flat=2.5, speed=10) / self.factor(flat=13.5, speed=10) - 1))))

    def test_the_answer_does_not_wait(self):
        """Счёт ещё не сказал, из чего урон: окно отвечает без расшифровки и спрашивает его фоном, а сказал — дорисовывается; о том же
        второй раз не спрашивает. Урон прежний, но одна строка его отняла, а другая вернула — его строка есть, тихая."""
        self.wear(self.gloves(*self.WORN))
        app, told, known = self.app, [], []
        app.counter.tell = lambda _count, asks, then: told.append((asks, then))
        meter = types.SimpleNamespace(dmg=types.SimpleNamespace(has=lambda asks: bool(known)), share_asks=lambda *_a: ['вопрос'],
                                      shares=lambda *_a: known[0] if known else None)
        quiet = {'id': DAMAGE, 'delta': 0, 'cls': 'grow'}

        def view(line=None, at=5.0):
            st = {'lines': [{'id': WHOLE}, {'id': ES, 'firm': True}, {'id': 'mana'}],
                  '_shares': {'meter': meter, 'ask': ('gloves/',), 'line': line and dict(line), 'at': 2}}
            cp = {'at': at, 'rows': [{'row': 'r', 'st': st}]}
            app._damage_told(cp, 'ru', {})
            self.assertNotIn('_shares', st)
            return [ln['id'] for ln in st['lines']], [ln['of'] for ln in st['lines'] if ln.get('of')]
        with app.cond:
            app.view('ru')
            was = app.version
            self.assertEqual((view(quiet), len(told), app._shares_wait), (([WHOLE, ES, 'mana'], []), 1, True))
            self.assertEqual((view(quiet), len(told)), (([WHOLE, ES, 'mana'], []), 1))
            known.append([(-0.2, ('Skeletal Warrior', 14, 13)), (0.25, [({'mods': []}, '24(20-30)% урона')]), (None, ('Skeletal Warrior', None, 13))])
            told[0][1]()
            self.assertEqual((app.version, app._shares_wait), (was + 1, False))
            told[0][1]()
            self.assertEqual(app.version, was + 1)
            ids, of = view(quiet)
            self.assertEqual((ids, len(told)), ([WHOLE, ES, DAMAGE, 'mana'], 1))
            self.assertEqual([(i18n.render(x['text'], 'en', app.names('en')), x['up'], x['rel']) for x in of[0]],
                             [('Skeletal Warrior, level 14 → 13', False, -20), ('24% урона', True, 25), ('Skeletal Warrior, level 13', True, None)])
            known[0] = []
            self.assertEqual(view(quiet), ([WHOLE, ES, 'mana'], []))         # ни одной заметной строки — и строки о прежнем уроне нет

    def test_a_slip_does_not_take_the_answer(self):
        """Расшифровка не посчиталась — окно отвечает без неё."""
        self.wear(self.gloves(*self.WORN))
        with mock.patch.object(geardmg.Meter, 'shares', side_effect=KeyError('x')):
            row, ln = self.row(self.gloves(*self.NEW, es=50))
        self.assertEqual((row['verdict'], ln['rel'], ln.get('of')), ('worse', -39, None))


class OrderTest(GearCase):
    """«Решают по порядку»: свойства урона план поставил первыми, а слово о вещи — по итогу героя (herostats.hero_word): урон посчитан."""

    def first(self, *order, add=(ES, LIFE)):
        """План ставит на перчатках order в «решают по порядку», add — в «складываются»."""
        self.app.plan['stages'][0]['slotStats']['gloves'] = lists(order=order, add=add)
        self.app.state_version += 1

    def levels(self):
        """Скорость атаки здесь — уровень умений: урон меняют оба, а решает уровень сам."""
        got = mock.patch.object(geardmg.Meter, 'level', lambda _m, sid: sid == SPEED)
        got.start()
        self.addCleanup(got.stop)

    def test_damage_the_plan_did_not_name(self):
        """Первой план назвал скорость атаки. Потеряли крит (−4% урона) или её саму (−9%) — решает итог, а не место строки в списке."""
        self.first(SPEED)
        self.wear(self.gloves(*self.NEW))
        row, ln = self.row(self.gloves(('IncreasedLife4', 45)))
        self.assertEqual((ln['rel'], ln['group'], ln['lead'], row['verdict'], row['st']['by']['id']), (-4, 'order', 0, 'better', WHOLE))
        # скорость атаки — та самая: строка помнит, что план поставил её первой, но здоровья прибавилось столько же
        self.wear(self.gloves(('IncreasedAttackSpeed2', 10)))
        row, ln = self.row(self.gloves(('IncreasedLife4', 45)))
        self.assertEqual((ln['rel'], ln['lead'], row['verdict'], row['st']['by']), (-9, ln['d'], 'same', None))

    def test_a_skill_level_has_no_row(self):
        """Уровень умений в «решают по порядку» — внутри урона героя: решает урон, а своей строки у уровня нет — он в расшифровке."""
        self.first(SPEED)
        self.wear(self.gloves('AddedPhysicalDamage6'))
        new = self.gloves(('IncreasedAttackSpeed2', 10))
        row, ln = self.row(new)
        self.assertEqual((ln['delta'], row['verdict'], row['st']['by']['id']), (-1, 'worse', DAMAGE))
        self.levels()
        self.app.state_version += 1
        row, ln = self.row(new)
        self.assertEqual((ln['delta'], ln['group'], row['verdict'], row['st']['by']['id']), (-1, 'sum', 'worse', DAMAGE))
        self.assertEqual([(x['id'], x['delta']) for x in row['st']['lines']], [(DAMAGE, -1)])
        self.assertEqual([(x['text'], x['up']) for x in ln['of']], [('Добавляет от 8 до 14 физического урона к атакам', False), ('10% повышение скорости атаки', True)])

    def test_a_skill_level_of_minions_is_their_damage(self):
        """Урон героя — приспешники: их уровень план поставил первым ради урона, и решает урон. Своей строки у уровня нет и с порогом
        плана: он в расшифровке урона."""
        self.first(SPEED)
        self.wear(self.gloves('AddedPhysicalDamage6'))
        new = self.gloves(('IncreasedAttackSpeed2', 10))
        self.levels()
        with mock.patch.object(invest.Damage, 'by', 'minion', create=True):
            self.app.state_version += 1
            row, ln = self.row(new)
            self.assertEqual((ln['delta'], ln['group'], row['verdict'], [x['id'] for x in row['st']['lines']]), (-1, 'order', 'worse', [DAMAGE]))
            self.assertTrue(ln['d'] < 0 <= ln['lead'], ln)       # скорости прибавилось, урона меньше: по порядку решать нечему
            self.app.plan['goals'].append({'id': 'gloves-level', 'slot': 'gloves', 'part': 'stat', 'stat': SPEED, 'min': 8, 'title': 'Уровень от 8'})
            self.app.state_version += 1
            row, _ln = self.row(new)
            self.assertEqual((row['verdict'], row['st']['by']['id'], [x['id'] for x in row['st']['lines']]), ('worse', DAMAGE, [DAMAGE]))

    def test_a_goal_of_a_skill_level(self):
        """Порог плана на уровне умений берут только новые, а решает урон: уровень уже в нём. До 1.0.1.37 он стоял и своей строкой —
        «разве уровень камня не влияет напрямую на урон?» (слова автора 2026-12-30)."""
        self.levels()
        self.first(add=(ES, SPEED))
        self.wear(self.gloves('AddedPhysicalDamage6'))
        new = self.gloves(('IncreasedAttackSpeed2', 10))
        row, _ln = self.row(new)
        self.assertEqual((row['verdict'], [x['id'] for x in row['st']['lines']]), ('worse', [DAMAGE]))
        self.app.plan['goals'].append({'id': 'gloves-level', 'slot': 'gloves', 'part': 'stat', 'stat': SPEED, 'min': 8, 'title': 'Уровень от 8'})
        self.app.state_version += 1
        row, _ln = self.row(new)
        self.assertEqual((row['verdict'], row['st']['by']['id'], [x['id'] for x in row['st']['lines']]), ('worse', DAMAGE, [DAMAGE]))

    def test_which_stats_are_levels(self):
        with self.app.cond:
            self.app.view('ru')
            m = self.app._desk_args['ru'][4]['meter']
        table = {'level': {'ids': ['melee_skill_gem_level_+']}, 'speed': {'ids': ['attack_speed_+%']}}
        with mock.patch.object(m, 'table', table), mock.patch.object(geardmg.itemstats, 'game_ids', lambda st: st.get('ids') or ()):
            self.assertEqual([m.level(x) for x in ('level', 'speed', 'none')], [True, False, False])


class SameTest(GearCase):
    """Герой, чей урон программа не считает, отвечает как прежде."""

    def test_without_a_count_nothing_changes(self):
        """Счёта нет — строки те, что назвал план, своей мерой; о крите — «не в счёт»."""
        self.wear(self.gloves(*self.WORN))
        with mock.patch.object(self.app, '_damage_prep', return_value=None):
            self.app.state_version += 1
            row, ln = self.row(self.gloves(*self.NEW, es=50))
            self.assertIsNone(self.app._desk_args['ru'][4].get('meter'))
        self.assertIsNone(ln)
        self.assertEqual([x['id'] for x in row['st']['lines']], [WHOLE, ES, FLAT, SPEED])
        self.assertFalse(any((row['st'].get('dealt') or {}).values()))

    def test_a_program_without_the_count(self):
        """Файлов счёта нет (App.counter) — ответ тот же, что без урона героя."""
        self.wear(self.gloves(*self.WORN))
        self.app.counter = None
        row, ln = self.row(self.gloves(*self.NEW, es=50))
        self.assertEqual((ln, [x['id'] for x in row['st']['lines']]), (None, [WHOLE, ES, FLAT, SPEED]))

    def test_bonuses_that_go_to_minions(self):
        """Бонусы предмета достаются не герою (узел восхождения) — урона героя в сравнении нет."""
        self.wear(self.gloves(*self.WORN))
        with mock.patch.object(hands, 'away', return_value=['node']):
            self.app.state_version += 1
            _row, ln = self.row(self.gloves(*self.NEW, es=50))
        self.assertIsNone(ln)


class MeterTest(GearCase):
    """Прежний счёт за теми же вопросами (Own), мера — доля лучшего аффикса степенью."""

    def meter(self):
        with self.app.cond:
            self.app.view('ru')
            return self.app._desk_args['ru'][4]['meter']

    def item(self, text):
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        return self.app.copied

    def test_one_count_of_damage(self):
        """Урон с вещью — тот же, что у советов о ресурсах: invest.Damage.damage(swap=…)."""
        self.wear(self.gloves(*self.WORN))
        new = self.item(self.gloves(*self.NEW, es=50))
        m = self.meter()
        self.assertIsInstance(m.dmg, geardmg.Own)
        key = next(k for k in m.dmg.worn if k.startswith('gloves'))
        self.assertEqual((m.dps(key, new), m.dps(key, m.dmg.item_at(key))), (m.dmg.damage(swap={key: new}), m.dmg.damage0))

    def test_a_unique_item_gives_its_speed(self):
        """«10% повышение скорости атаки» уникальных перчаток — скорость героя, а не своя: счёт читает строку так же, как урон героя, и
        две копии с разным числом — разный урон."""
        m = self.meter()
        text = lambda n: tc.item_text('Перчатки', 'Уникальный', 'Проба', 'Витые обмотки', props=['Уклонение: 40', 'Энергетический щит: 40'],  # noqa: E731
                                      mods=['{ Уникальное свойство }', '%d%% повышение скорости атаки' % n])
        for n in (10, 12):
            new = self.item(text(n))
            self.assertEqual(m.codes(new), {'attack_speed_+%': n})
            self.assertAlmostEqual(m.dps('gloves/0', new) / m.dmg.damage0, self.factor(speed=n) / self.factor(), places=6)

    def test_what_moves_the_damage(self):
        """Живые свойства — те, что меняют урон этого героя: крит, скорость и урон атак; чары, здоровье, сопротивления — нет."""
        m = self.meter()
        self.assertEqual([m.live(s) for s in (FLAT, SPEED, LIFE, FIRE)], [1, 1, 0, 0])
        self.assertTrue(m.deals(['critical_strike_chance_+%']))
        self.assertFalse(m.deals(['base_cast_speed_+%']))
        self.assertFalse(m.deals(['base_maximum_life']))

    def test_degrees(self):
        """Доли считаются степенями: два одинаковых аффикса — ровно два, снять такой же — минус один."""
        m = self.meter()
        self.assertAlmostEqual(m.degree(100, 100 * 1.2 ** 2, 1.2), 2.0)
        self.assertAlmostEqual(m.degree(100, 100 / 1.2, 1.2), -1.0)
        self.assertEqual((m.times(0, 0), m.times(0, 5), m.times(5, 0)), (1.0, geardmg.FAR, 1 / geardmg.FAR))
        self.assertEqual((m.line(4034.0, 3564.0, 1.12)['rel'], m.line(100.0, 100.04, 1.2)['delta']), (-12, 0))
        self.assertEqual([(ln['rel'], ln['d']) for ln in (m.line(4034.0, 0.0, 1.2), m.line(100.0, 3000.0, 1.2))], [(-100, -16.43), (2900, 16.43)])

    def test_the_best_affix_of_the_slot(self):
        """Мера — лучший один аффикс урона базы, какую план ждёт, на уровне вещи: на 60-м у перчаток это плоский урон 11–20."""
        m = self.meter()
        unit = m.unit((), ['Gloves dex_int_armour'], 60)
        self.assertAlmostEqual(unit, self.factor(flat=(11 + 20) / 2.0) / self.factor(), places=2)

    def test_a_list_without_damage_is_measured_by_monsters(self):
        """Список урона не ищет — целый аффикс там прибавка, которой хватает на invest.BEST зон роста монстров."""
        m = self.meter()
        life, z = m.dmg.levels['life'], m.dmg.zone
        want = (life[z + geardmg.AROUND - 1] / float(life[z - geardmg.AROUND - 1])) ** (invest.BEST / (2 * geardmg.AROUND))
        self.assertAlmostEqual(m.unit(()), want)
        self.assertTrue(1.05 < want < 1.4)

    def test_a_better_base_of_the_item(self):
        """База самой вещи несёт аффикс урона сильнее, чем база из плана, — мера по ней: один аффикс не стоит больше целого."""
        m = self.meter()
        with mock.patch.object(m, 'best', lambda tags, ilvl=None: 1.5 if tags == ('bow',) else 1.2):
            self.assertEqual([m.unit(items, ['Gloves dex_int_armour'], 60) for items in ([None], [None, {'tags': ('bow',)}])], [1.2, 1.5])

    def test_a_weapon_that_leaves_with_the_slot(self):
        """Щит вместо двуручного оружия: оно уходит вместе со своим местом — урон после замены считан без него."""
        m = self.meter()
        key = m.dmg.keys['weapon']
        before, after = m.rest('gloves/0', m.dmg.worn, list(m.dmg.worn), gone=[key])
        self.assertEqual((before, after), ({}, {key: None}))
        self.assertLess(m.dps('gloves/0', None, rest=after), m.dps('gloves/0', None, rest=before))

    def test_the_signature_follows_the_hero(self):
        """Тот же герой — тот же счёт; надел другое — счёт новый. Память «Крафта» различает героев с разным уроном: подпись счёта
        меняют строки вещей, а сами вещи в подписи «Крафта» — отдельно."""
        one = self.meter()
        self.assertIs(self.meter(), one)
        desk = self.desk().memo_sig()
        self.wear(self.dagger('LocalIncreasedPhysicalDamagePercent5', props=['Физический урон: 20-45 (augmented)'] + self.DAGGER[1:]))
        two = self.meter()
        self.assertIsNot(two, one)
        self.assertGreater(two.dmg.damage0, one.dmg.damage0)
        self.assertNotEqual(self.desk().memo_sig(), desk)
        self.wear(self.gloves(*self.WORN))
        self.assertNotEqual(str(self.meter()), str(two))

    def test_an_item_improved_by_an_orb(self):
        """Надетую вещь улучшили сферой: записана она заново со временем прежней, а урон героя — уже с новым свойством."""
        self.wear(self.gloves(self.WORN[0]))
        (at, was), dmg = self.worn_gloves(), self.meter().dmg.damage0
        self.wear(self.gloves(*self.WORN))
        (now, item), new = self.worn_gloves(), self.meter().dmg.damage0
        self.assertEqual((now, len(item['mods']) - len(was['mods'])), (at, 1))
        self.assertAlmostEqual(new / dmg, 1.1, places=6)

    def worn_gloves(self):
        e = next(e for k, e in self.app.run.worn.items() if k.startswith('gloves'))
        return e['at'], e['item']

    def test_an_insert_is_not_counted_twice(self):
        """Без вставок вещь меряется и здесь: строка руны в счёт «без вставок» не идёт, «как есть» — идёт."""
        m = self.meter()
        item = {'mods': [{'kind': 'rune', 'fam': None}, {'kind': 'suffix', 'fam': None}, {'kind': 'implicit', 'fam': None}], 'plain': [{'text': 'x'}]}
        self.assertEqual([x['kind'] for x in m.cut(item, 'bare')['mods']], ['suffix', 'implicit'])
        self.assertEqual([x['kind'] for x in m.cut(item, 'base')['mods']], ['implicit'])
        self.assertIs(m.cut(item, None), item)
        self.assertIsNone(m.cut(None, 'bare'))


class SpotTest(unittest.TestCase):
    """Место строки в списке слота — место первого живого свойства урона, которое слот несёт."""
    TABLE = {'speed': {'gloves': {'rare': False}}, 'crit': {}, 'es': {'gloves': {'rare': False}}}

    def test_place_of_the_first_live_stat(self):
        live = {'speed': 1, 'crit': 1, 'es': 0, 'acc': -1}
        meter = types.SimpleNamespace(live=lambda sid: live.get(sid, 0), alone=lambda sid: sid == 'crit')
        seq = [({'id': s}, g) for s, g in (('es', 'sum'), ('acc', 'sum'), ('speed', 'tie'))]
        with mock.patch.object(herostats, 'is_rare', return_value=False), \
                mock.patch.object(herostats, 'is_source_at', lambda slot, f: f is not None):
            spot = lambda q: herostats.damage_spot(dict(self.TABLE, acc={'gloves': {}}), {}, 'gloves', meter, q)      # noqa: E731
            self.assertEqual(spot(seq), (2, 'speed'))
            self.assertEqual(spot(seq + [({'id': 'speed'}, 'sum')]), (1, 'speed'))
            self.assertEqual(spot(seq[:2]), (1, None))
            self.assertEqual(spot([({'id': 'speed', 'beside': True}, 'sum')]), (1, None))
            self.assertEqual(spot([({'id': 'crit'}, 'sum')]), (1, None))        # слот его не несёт
        # уровень умений из верхней группы места урону не даёт: у него своя строка
        with mock.patch.object(herostats, 'is_rare', return_value=True), mock.patch.object(herostats, 'is_source_at', return_value=True):
            self.assertEqual(herostats.damage_spot({}, {}, 'gloves', meter, [({'id': 'crit'}, 'order'), ({'id': 'speed'}, 'order')]), (0, 'speed'))
            self.assertEqual(herostats.damage_spot({}, {}, 'gloves', meter, [({'id': 'crit'}, 'order')]), (1, None))

    def test_spirit_below_the_damage(self):
        """По порядку решает только тот урон, чьи свойства план поставил в верхнюю группу; ниже урона дух — те, что выше него; уровень
        умений решает сам."""
        meter = types.SimpleNamespace(live=lambda sid: 1 if sid != 'spirit' else 0, alone=lambda sid: sid == 'level')
        table = {'spirit': {'limit': 'reserve'}, 'level': {}, 'speed': {}, 'crit': {}}
        numbers = {'level': 1, 'crit': 2, 'spirit': 3, 'speed': 4}
        self.assertEqual(herostats.ahead(table, (0, 'crit'), numbers, meter), ['crit'])
        self.assertEqual(herostats.ahead(dict(table, spirit={'limit': 'require'}), (0, 'crit'), numbers, meter), ['crit', 'speed'])
        self.assertEqual(herostats.ahead(table, (0, 'speed'), numbers, meter), ['crit', 'speed'])
        self.assertIsNone(herostats.ahead(table, (1, 'crit'), numbers, meter))
        self.assertEqual((herostats.by_order({'d': 0.5}), herostats.by_order({'d': 0.5, 'lead': 0.1})), (0.5, 0.1))
        # решила сумма, а в ней — урон, которого свойства выше духа не дали: шапка окна называет его
        line = {'id': DAMAGE, 'cls': 'scarce', 'group': 'order', 'd': 0.2, 'lead': 0.0, 'short': 'Урон'}
        self.assertEqual(herostats.decided_by('better', [line], None, None, table, {})['id'], DAMAGE)
        self.assertIsNone(herostats.decided_by('better', [{k: v for k, v in line.items() if k != 'lead'}], None, None, table, {}))


class BeastTest(GearCase):
    """У героя зверь, чьего урона программа не знает: окно говорит об этом словами, а не молча занижает урон."""
    goals = ti.GOALS + [{'id': 'skill-beast', 'kind': 'skill', 'group': 'Навыки', 'gemFrom': 5, 'title': ti.MONSTERS['Companion: {0}']}]
    MEASURED = {'ru': 'без «Компаньон: Свирепый хряк»', 'en': 'excluding “Companion: Diretusk Boar”', 'de': 'ohne „%s“', 'ja': '「%s」を除く'}
    REFUSED = {'ru': 'Урон героя не посчитан: программа не знает урона «Компаньон: Свирепый хряк»',
               'en': 'Hero damage not calculated: the program does not know the damage of “Companion: Diretusk Boar”'}

    def setUp(self):
        super().setUp()
        self.wear(self.gloves(*self.WORN))

    def said(self, text, lang='ru'):
        """Слова программы под сравнением с копией text: они не из строк вещей (line)."""
        return [o['text'] for o in self.row(text, lang)[0]['answer']['offs'] if o['kind'] == 'text' and o['line'] is None]

    def test_whose_damage_the_row_lacks(self):
        """Герой бьёт больше всего чарами — вещи ему меряет прежний счёт, а он приручённых зверей не видит: строка «Урон героя» говорит,
        без кого она. Зверя нет — строка прежняя."""
        self.assertNotIn('sub', self.row(self.gloves(*self.NEW, es=50))[1])
        self.assertTrue(self.app.mark('skill-beast', 1))
        self.app.counter = FakeKeeper(types.SimpleNamespace(
            model=types.SimpleNamespace(by='spell', aims=()), damage0=1e9, sign='spell', attacks=list, fights={}, rules=pobcount.Rules(RULES),
            strikes=lambda _gem: True, without=()), ['attack', 'minion'])
        for lang, words in self.MEASURED.items():
            got = self.row(self.gloves(*self.NEW, es=50), lang)[1]['sub']
            if '%s' in words:                   # имя зверя — словами клиента: латиница или своя письменность, но не русская
                head, tail = words.split('%s')
                self.assertTrue(got.startswith(head) and got.endswith(tail) and not re.search('[А-Яа-я]', got), got)
            else:
                self.assertEqual(got, words)

    def test_why_there_is_no_row(self):
        """Урона героя из-за зверя нет вовсе — почему, сказано под сравнением, и только у вещи, что меняет урон хоть какого-то героя.
        Причина другая — ни слова."""
        self.assertTrue(self.app.mark('skill-beast', 1))
        self.app.counter = keeper = FakeKeeper(False, ['attack', 'minion'])
        new, plain = self.gloves(*self.NEW, es=50), self.gloves(es=50)
        self.assertEqual(self.said(new), [])
        keeper.lost = [n for n, s in enumerate(keeper.asked['skills']) if 'monster' in s]
        self.assertEqual(len(keeper.lost), 1)
        for lang, words in self.REFUSED.items():
            self.assertEqual((self.said(new, lang), self.row(new, lang)[1]), ([words], None))
        self.assertEqual(self.said(plain), [self.REFUSED['ru']])        # урон был на надетом
        self.wear(plain)
        self.assertEqual(self.said(self.gloves('IncreasedLife5', es=60)), [])       # его нет ни там, ни тут: урон героя здесь ни при чём
        self.assertEqual(self.said(new), [self.REFUSED['ru']])

    def test_what_changes_the_damage(self):
        """Оружие меняет урон любое; вещь — свойством, что знает счёт: своим, базы или вставки."""
        with self.app.cond:
            for text, touches in ((self.dagger('LocalIncreasedPhysicalDamagePercent5'), True), (self.gloves(*self.NEW), True), (self.gloves('IncreasedLife5'), False)):
                self.assertTrue(self.app.take_copy(text, ts=400.0))
                self.assertEqual(geardmg.touches(self.app.catalog, self.app.copied), touches, text)


class EarlyTest(GearCase):
    """Счёт урона ответил, а его толчок (Keeper.ready) ещё ждёт замка программы."""

    def told(self):
        """Ответ окна о скопированных перчатках: слово сравнения и ответ с причиной."""
        cp = self.app.view('ru')['copy']
        return cp.get('pending'), [(r['verdict'], (r['answer'] or {}).get('kind'), str((r['answer'] or {}).get('why'))) for r in cp['rows']]

    def test_the_word_and_its_reason_are_of_one_hero(self):
        """Окно спросили между ответом счёта и его толчком: слово и причина — те же, что после толчка. Без этого слово было бы с уроном
        («хуже»), а причина под ним — от «Крафта», посчитанного, пока урона не знали («лучше надетого»)."""
        self.wear(self.gloves(*self.WORN))
        self.app.counter = keeper = FakeKeeper(None, ['attack'])
        with self.app.cond:
            self.assertTrue(self.app.take_copy(self.gloves(es=90), ts=300.0))
            self.assertTrue(self.told()[0])                 # счёт ещё открывает героя
            keeper.rules.heroes = frozenset()               # ответил: урон этого героя известен
            state, early = self.app.state_version, self.told()
            again, more = self.told(), self.app.state_version - state
            self.app._bump()
            last = self.told()
        self.assertEqual(last[1][0][0], 'worse')
        self.assertTrue(last[1][0][2].startswith('хуже'), last)
        self.assertEqual((early, again), (last, last))
        self.assertEqual(more, 1)           # состояние новое — один раз: дальше «Крафт» помнит посчитанное, как всегда


class AdviceTest(GearCase):
    """Совет о ресурсах: урон в нём считан сам, строка сравнения к нему не прибавляется."""

    def test_the_row_is_not_added_again(self):
        """Перчатки с уроном вместо перчаток без него: прочих прибавок (Hero.other) нет, весь выигрыш — урон."""
        self.wear(self.gloves(es=40))
        self.assertTrue(self.app.take_copy(self.gloves(*self.WORN, es=40), ts=300.0))
        new = self.app.copied
        h, _v = self.hero()
        got = h.effect('gloves', h.d.keys['gloves'], new)
        self.assertEqual(got['other'], 0)
        self.assertAlmostEqual(got['damage'], self.factor(flat=11, speed=10) / self.factor(), places=3)


class CraftTest(GearCase):
    """«Крафт» меряет вещи той же строкой, а в словах зовёт её свойством, что прибавляет урон."""

    def test_a_line_of_damage_is_worth_its_place(self):
        """Строка надетых перчаток, что даёт только урон и в списке не названа (крит), — нужная и зовётся собой; мана — нет."""
        self.wear(self.gloves(*(self.NEW + (('IncreasedMana5', 60),))))
        d = self.desk()
        key = next(k for k in d.worn if k.startswith('gloves'))
        got = {'крит' if 'крит' in m['lines'][0] else 'мана': (g['cls'], sid and str(d.stat_name(sid)))
               for _i, m, _side, g, sid, _t in d.core.line_places('gloves', key, d.worn[key]['item'])}
        self.assertEqual((got['крит'][0], got['мана']), (1, (0, None)))
        self.assertIn('критического удара', got['крит'][1])

    def test_whose_damage_the_numbers_lack(self):
        """У героя зверь, чьего урона мера не видит: «Что брать» пишет урон героя — и говорит, без кого он; раз, над списком."""
        self.wear(self.gloves('IncreasedLife1'))
        d = self.desk()
        key = next(k for k in d.worn if k.startswith('gloves'))
        item, core = d.worn[key]['item'], d.core
        rec = [r for r in core.pool(item, 'S', 0) if r['st'][0][0] == 'critical_strike_chance_+%' and not core.early(item, r)][-1]
        with mock.patch.object(geardmg.Meter, 'unit', return_value=1.1):
            g = core.line('gloves', key, item, rec)
        said = lambda: i18n.render(d.pick_list('gloves', key, {'act': 'bone', 'aim': [(rec, g)]}, item), 'ru', None, plain=True)     # noqa: E731
        self.assertEqual(said()['head'], 'Что брать из трёх — сверху лучший тип')
        with mock.patch.object(geardmg.Own, 'without', (0,)):
            core.meter._notes.clear()
            got = said()
        self.assertEqual(got['head'], 'Что брать из трёх — сверху лучший тип · урон героя без «Удар гадюки»')
        self.assertEqual(got['rows'], said()['rows'])

    def test_the_way_to_a_line_of_damage(self):
        """Строку урона, которой список не назвал (крит), «Крафт» ищет: и ядро, и путь ценят её, а ряд «что брать» пишет урон героя до
        и после."""
        self.wear(self.gloves('IncreasedLife1'))
        d = self.desk()
        key = next(k for k in d.worn if k.startswith('gloves'))
        item, core = d.worn[key]['item'], d.core
        # старшая ступень крита, до которой герой дорос: 20–24%; мера взята мелкой, чтобы 3% урона были заметны
        rec = [r for r in core.pool(item, 'S', 0) if r['st'][0][0] == 'critical_strike_chance_+%' and not core.early(item, r)][-1]
        with mock.patch.object(geardmg.Meter, 'unit', return_value=1.1):
            g = core.line('gloves', key, item, rec)
            way = craftpath._gain(core, 'gloves', key, item, rec, g['new'])
        self.assertEqual((g['cls'], g['stats'], way['cls']), (1, [DAMAGE], 1))
        said = str(i18n.render(d.pick_list('gloves', key, {'act': 'exalt', 'aim': [(rec, g)]}, item), 'ru', None, plain=True))
        ln = next(x for x in g['res']['lines'] if x['id'] == DAMAGE)
        self.assertGreater(ln['new'], ln['now'])
        now, new = weapondmg.brief(ln['now'], ln['new'])        # числами строки сравнения
        self.assertIn('(сейчас урон героя %s)' % now, said)
        self.assertIn('→ урон героя %s' % new, said)

    def test_damage_above_spirit(self):
        """«Урон героя» над духом решает «по порядку» своей частью (lead), остальное — в общем счёте; часть мала — решает дух."""
        core = self.desk().core
        lines = lambda lead: [{'id': DAMAGE, 'cls': 'scarce', 'n': 1, 'd': 1.5, 'lead': lead}, {'id': 'spirit', 'cls': 'scarce', 'n': 2, 'd': 0.2}]  # noqa: E731
        with mock.patch.object(herostats, 'order_numbers', return_value={'level': 1, 'spirit': 2}):
            self.assertEqual(core.measure('gloves', lines(0.4), 0), (((0.4, 0.2), 1.1, 0.0, 0), 0, 0.4))
            self.assertEqual(core.measure('gloves', lines(0.05), 0), (((0.0, 0.2), 1.5, 0.0, 0), 1, 0.2))

    def test_the_words_name_the_property(self):
        """Крит на перчатках план не назвал: в «Крафте» он в счёте и зовётся строкой игры, а не «уроном героя»."""
        self.wear(self.gloves(*self.WORN))
        d = self.desk()
        crit = d.core.damage_stat(['critical_strike_chance_+%'])
        self.assertNotEqual(crit, DAMAGE)
        self.assertIn('критического удара', str(d.stat_name(crit)))
        self.assertTrue(d.core.deals(['critical_strike_chance_+%']))
        self.assertFalse(d.core.deals(['base_maximum_life']))
        # такую строку «Крафт» и ищет: на перчатках она нужна, на оружии — нет (его меряет «Урон оружия»)
        self.assertEqual([d.core.reaches({x}, c) for x, c in (('critical_strike_chance_+%', 'Gloves'), ('critical_strike_chance_+%', 'Dagger'),
                                                              ('base_maximum_mana', 'Gloves'))], [True, False, False])
        said = json.dumps(i18n.render(craftdesk.page(d) if hasattr(craftdesk, 'page') else d.slots(d.holders if hasattr(d, 'holders') else []),
                                      'ru', None, plain=True), ensure_ascii=False, default=str)
        self.assertNotIn('урон героя', said.lower())


class PathTest(GearCase):
    """Счёт пути меряет предмет без строк, которых сравнение не слышит (craftcore.Core.rows, bared): «Урон героя» слышит всё, что
    меняет урон, живучесть — здоровье, щит и уклонение вместе."""

    def seen(self, slot):
        """Ядро с мерой окна — каким программа и считает полный крафт белой базы места (Desk.for_white)."""
        d = self.served()
        key = d.keys[slot]
        return d.for_white(slot, key, d.white_of(d.worn[key]['item'].get('base_en'), d.ilvl)).core

    def test_the_answers_are_the_same(self):
        """Каждый четвёртый вопрос счёта белых перчаток — заново ядру, что меряет предметы целиком: с мерой окна и без неё."""
        self.wear(self.gloves(*self.WORN))
        for core in (self.core(), self.seen('gloves')):
            self.assertIsNotNone(core.meter)
            self.assertTrue(core.priced)
            self.check(core, 'gloves', 4)

    def test_the_defence_is_one_measure(self):
        """Доля строки защиты зависит и от здоровья, что есть на обоих предметах: сколько живучести прибавит лучший аффикс места.
        Ищет слот одно уклонение — запаса в его сравнении нет."""
        for find in ((ES, 'evasion'), ('evasion',)):
            with self.subTest(find=find):
                self.app.plan['stages'][0]['slotStats'] = {'gloves': lists(add=find)}
                self.app.state_version += 1
                self.wear(self.gloves(('IncreasedLife1', 15)))
                self.check(self.core(), 'gloves', 2)

    def test_damage_without_the_comparison(self):
        """«Урон героя» счёт пути берёт без остального сравнения (Core._hurt) — та же строка, что в нём."""
        self.wear(self.gloves(*self.WORN))
        core, seen = self.seen('gloves'), {'строк': 0, 'пусто': 0}
        inner = craftcore.Core._hurt

        def both(mine, slot, key, new, ref, gauge):
            got = inner(mine, slot, key, new, ref, gauge)
            if sum(seen.values()) < 300:
                self.assertIsNotNone(got)
                full = mine.cmp(slot, key, new, ref, seen=gauge)['_raw']['lines'].get(DAMAGE)
                quick = got['lines'].get(DAMAGE)
                self.assertEqual(quick and (quick[0], dict(quick[1], parts=dict(quick[1]['parts'].items()))), full,
                                 [m['lines'] for x in (new, ref) for m in x['mods']])
                seen['строк' if full else 'пусто'] += 1
            return got
        with mock.patch.object(craftcore.Core, '_hurt', both):
            self.path(core, 'gloves')
        self.assertGreater(seen['строк'], 50, seen)

    def test_a_share_of_bonuses_is_for_the_comparison(self):
        """У места своя доля бонусов или бонусы его предмета — не герою: строку урона знает только само сравнение."""
        self.wear(self.gloves(*self.WORN))
        core = self.core()
        key, worn, white = self.place(core, 'gloves')
        near = lambda: craftpath._Count(core).core      # noqa: E731
        place, rest = near()._ruler('gloves', key, white, None)
        self.assertEqual((len(place), rest), (6, ({}, {})))
        with mock.patch.object(hands, 'shares', lambda _cat, classes, *_a: [None] * (len(classes) - 1) + [(1.5, 1, None)]):
            mine = near()
            self.assertIsNone(mine._ruler('gloves', key, white, None))
            self.assertIsNone(mine._hurt('gloves', key, white, worn, None))
        with mock.patch.object(hands, 'away', lambda *_a: ['узел']):
            self.assertIsNone(near()._ruler('gloves', key, white, None))

    def test_who_hears_a_line(self):
        """Крит, о котором план молчит, слышит одна строка урона, здоровье — строка щита; маны не слышит никто, и предмет с ней для
        сравнения — тот же, что без неё."""
        self.wear(self.gloves(*self.WORN))
        core = self.core()
        key, _worn, white = self.place(core, 'gloves')
        mine = craftpath._Count(core).core
        recs = {m['id']: m for m in mine.parts(white)[1]['normal']}
        lines = {name: next(m for m in recs.values() if m['st'][0][0] == code)
                 for name, code in (('крит', 'critical_strike_chance_+%'), ('здоровье', 'base_maximum_life'), ('мана', 'base_maximum_mana'))}
        item = {name: mine.put(mine.turn(white, 'magic'), rec) for name, rec in lines.items()}
        heard = {name: {sid for sid, who in mine.rows('gloves', key) if not mine._idle(who, x, x['mods'][-1])} for name, x in item.items()}
        self.assertEqual(heard['крит'], {DAMAGE})
        self.assertTrue({ES, LIFE} <= heard['здоровье'], heard)
        self.assertNotIn(DAMAGE, heard['здоровье'])
        self.assertEqual(heard['мана'], set())
        bare = [mine.bared('gloves', key, item[x]) for x in ('крит', 'мана')]
        self.assertEqual([len(x['mods']) for x in bare], [1, 0])

    def test_the_order_of_lines_is_nothing(self):
        """Две строки, положенные в разном порядке, — один предмет: второе сравнение не считается."""
        self.wear(self.gloves(*self.WORN))
        core = self.core()
        key, worn, white = self.place(core, 'gloves')
        mine = craftpath._Count(core).core
        recs = {m['st'][0][0]: m for m in mine.parts(white)[1]['normal']}
        a, b = recs['critical_strike_chance_+%'], recs['base_maximum_life']
        rare = mine.turn(white, 'rare')
        one, two = mine.put(mine.put(rare, a), b), mine.put(mine.put(rare, b), a)
        self.assertIs(mine.bared('gloves', key, one), mine.bared('gloves', key, two))
        said = mine.versus('gloves', key, one, worn)
        with mock.patch.object(herostats, 'compare', side_effect=AssertionError('сравнение заново')):
            self.assertEqual(mine.versus('gloves', key, two, worn), said)

    def test_a_memory_cleared_half_way(self):
        """Собранные предметы, их номера и ответы о них забывают перед каждым путём (craftpath._bound): шанс, решения и первый шаг —
        те же."""
        self.wear(self.gloves(*self.WORN))
        core, said, names = self.core(), [], ('MADE_MAX', 'NAMES_MAX', 'MEMO_MAX')
        for most in ({k: getattr(craftpath, k) for k in names}, dict.fromkeys(names, 1)):
            with mock.patch.multiple(craftpath, **most):
                got, n = self.path(core, 'gloves')
            first = got.pop('first') or {}
            said.append((got, n['ways'], {k: first.get(k) for k in ('act', 'side', 'tool', 'lvl', 'p', 'pTop')}))
        self.assertEqual(said[0], said[1])


if __name__ == '__main__':
    unittest.main()
