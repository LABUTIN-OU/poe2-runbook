# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Время боя с боссом (bossfight): чьим счётом меряют героя, бой всем уроном сразу и каждой атакой порознь, герой через два уровня и что
видит страница, пока счёт не ответил. Числа учебные, сосчитаны вручную; с самим Path of Building — RealTest, когда рядом лежат его
файлы (папка pob).

Запуск: python -X utf8 -m unittest planner.test_bossfight"""
import contextlib
import copy
import json
import os
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bossdanger  # noqa: E402
import bossfight  # noqa: E402
import herodamage  # noqa: E402
import pobcount  # noqa: E402
import server  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_geardmg as tg  # noqa: E402
import test_invest as ti  # noqa: E402
import test_pobcount as tp  # noqa: E402
from bossfight import SOON  # noqa: E402
from herodamage import WHOLE  # noqa: E402

RULES = pobcount.Rules(tg.RULES)
PLAIN, FIRE = RULES.foe(65, 500, 300, {}), RULES.foe(65, 500, 300, {'fire': 75})
LATER = (2, ('n1',), ((0, 9),))


class Link:
    """Вместо процесса счёта: 100 урона в секунду ударом, 60 — огненными чарами, рядом дерётся волк — 40; герой позже бьёт сильнее на
    десятую за уровень. asked — сколько целей спросили."""
    NAMES = {'strike': 'Strike', 'fire': 'Fireball', 'wolf': 'Wolf'}

    def __init__(self, *more, refuse=()):
        self.more, self.refuse, self.asked, self.said = more, refuse, [], []

    turn = contextlib.nullcontext

    def deals(self, aim, foe=None, later=None):
        grown = 1 + 0.1 * (later or {}).get('levels', 0)
        if aim == 'wolf':
            return dict(tp.got(), minion=tp.got(TotalDPS=40 * grown)['hero'], count=1)
        return tp.got(TotalDPS={'strike': 100, 'fire': 60 * (1 - (foe or {}).get('enemyFireResist', 0) / 100.0)}.get(aim, 0) * grown)

    def ask(self, what, aims=(), variants=(), **_q):
        if what == 'hero':
            told = [tp.skill('strike', self.deals('strike'), key='0'), tp.skill('fire', self.deals('fire'), ('Spell',), key='1'),
                    tp.skill('wolf', self.deals('wolf'), tp.SumTest.BEAST)]
            return {'skills': [dict(s, name=self.NAMES.get(s['aim'], s['aim'])) for s in told + list(self.more)], 'lost': []}
        self.asked += [x['foe'] for x in variants if x.get('foe')]
        return [{'got': None if x.get('foe') in self.refuse else [self.deals(a[0], x.get('foe'), x.get('later')) for a in aims]} for x in variants]

    def say(self, text):
        self.said.append(text)


HERO = dict(tp.HERO, skills=[{'gem': 'G/Strike', 'ids': ['strike'], 'level': 8, 'own': True}, {'gem': 'G/Fire', 'ids': ['fire'], 'level': 8, 'own': True},
                             {'gem': 'G/Wolf', 'ids': ['wolf'], 'level': 8, 'own': True}])


def count(link=None):
    """Счёт героя HERO (pobcount.Count) на учебном процессе."""
    with mock.patch.object(pobcount.Count, 'learn'):
        return pobcount.Count(link or Link(), RULES, HERO, {}, types.SimpleNamespace(tops=lambda _n: {}, keys=dict, group=dict))


class CountTest(unittest.TestCase):
    """Бой глазами счёта: чем герой бьёт порознь и сколько против цели."""

    def test_what_the_hero_strikes_with(self):
        """Сильнейшие — первыми, у умения из частей — сильнейшая часть. Не в счёт: обычная атака, что срабатывает само, часть связки, что без
        неё не бьёт, и то, от чего у героя меньше сотой доли урона."""
        bite, knife = RULES.combos[0], RULES.impale
        hidden = next((sid, int(part)) for sid, parts in knife['parts'].items() for part, how in parts.items() if how == 'stealth')
        hit = lambda name, dps, types=('Attack',), **more: tp.skill(name, tp.got(TotalDPS=dps), types, **more)          # noqa: E731
        more = (hit('Default', 9, source='Default Attack'), hit('nova', 9, ('Attack', 'Triggered')), hit('slow', 70, id='fire', part=2, key='1'),
                hit('bite', 8, id=bite['skill'], part=bite['extra']['part']), hit('knife', 8, id=hidden[0], part=hidden[1]), hit('crumb', 0.5))
        got = count(Link(*more))
        self.assertEqual([(s['aim'], s['part']) for s in got.attacks()], [('strike', 1), ('slow', 2), ('wolf', 1)])
        self.assertEqual([got.skill_no(s) for s in got.attacks()], [0, 1, 2])           # волка узнают по его умению: ключа у него нет
        self.assertEqual(got.mine(), {0, 2})                                            # бьёт сильнейшим, а волк — рядом с ним
        many = count(Link(*[hit('a%d' % n, 50 + n) for n in range(9)]))
        self.assertEqual([s['aim'] for s in many.attacks()], ['strike', 'fire', 'a8', 'a7'])
        self.assertIsNone(many.skill_no(many.attacks()[2]))                             # такого умения у героя программы нет

    def test_the_target(self):
        self.assertEqual(dict(RULES.foe(400, 10.6, 3.2, {'fire': 45, 'cold': -15})),
                         {'enemyLevel': 100, 'enemyArmour': 11, 'enemyEvasion': 3, 'enemyFireResist': 45, 'enemyColdResist': -15,
                          'enemyLightningResist': 0, 'enemyChaosResist': 0, 'enemyPhysicalReduction': 0})
        self.assertEqual(RULES.foe(65, 1, 1, {'fire': 5}), RULES.foe(65, 1, 1, {'cold': 0, 'fire': 5}))

    def test_the_damage_of_a_fight(self):
        """Удар и волк — вместе, чары — отдельно; огню мешает сопротивление цели, герой на два уровня старше бьёт на пятую часть сильнее. Одно
        и то же дважды не спрашивают; о чём счёт отказался говорить, того нет."""
        link = Link(refuse=[dict(RULES.foe(70, 0, 0, {}))])
        got = count(link)
        asks = [(PLAIN, None), (FIRE, None), (PLAIN, LATER), (PLAIN, None), (RULES.foe(70, 0, 0, {}), None)]
        for _ in got.meet(asks):
            pass
        want = {asks[0]: (140, [100, 60, 40]), asks[1]: (140, [100, 15, 40]), asks[2]: (168, [120, 72, 48])}
        for a, (whole, each) in want.items():
            self.assertAlmostEqual(got.fights[a][0], whole)
            self.assertEqual([round(x, 6) for x in got.fights[a][1]], each)
        self.assertIsNone(got.fights[asks[4]])
        self.assertEqual(len(link.asked), 4)
        self.assertEqual(list(got.meet(asks)), [])
        self.assertAlmostEqual(got.damage0, 140)


class KeeperTest(unittest.TestCase):
    """Бои спрашивает фоном тот же поток, что держит счёт."""

    def setUp(self):
        tp.KeeperTest.setUp(self)
        self.assertTrue(tp.KeeperTest.got(self, {'n': 1}))          # герой открыт — поток счёта уже идёт
        self.ready.clear()
        self.door, self.met = threading.Event(), []

    def hero(self, name, fail=None):
        def meet(asks):
            self.met.append((name, list(asks)))
            for _ in asks:
                self.door.wait(20)
                yield
            if fail:
                raise fail
        return types.SimpleNamespace(sign=name, meet=meet)

    def test_questions_of_one_hero_go_together(self):
        """Пока счёт занят, вопросы страницы копятся — об одном герое вместе и по разу; сменился герой — о прежнем больше не спрашивают."""
        self.keeper.fights(self.hero('первый'), [1])
        while not self.met:
            time.sleep(0.002)
        for name, asks in (('первый', [2, 3]), ('первый', [3, 4]), ('второй', [5]), ('второй', [6, 5])):
            self.keeper.fights(self.hero(name), asks)
        self.door.set()
        until = time.monotonic() + 20
        while (len(self.met) < 2 or self.keeper.busy) and time.monotonic() < until:
            time.sleep(0.002)
        self.assertTrue(self.ready.is_set())            # страница узнала
        self.assertEqual(self.met, [('первый', [1]), ('второй', [5, 6])])
        self.assertEqual(self.said, [])

    def test_another_hero_is_wanted(self):
        """Программе понадобился другой герой: бои прежнего не досчитывают."""
        self.door.set()
        opened, passed = threading.Event(), []

        def meet(asks):
            for n in asks:
                passed.append(n)
                self.keeper.want = ('x', {}, {}, ())
                yield
        with mock.patch.object(self.keeper, '_open', lambda *_a: (setattr(self.keeper, 'want', None), opened.set())):
            self.keeper.fights(types.SimpleNamespace(sign='a', meet=meet), [1, 2, 3])
            until = time.monotonic() + 20
            while not passed and time.monotonic() < until:
                time.sleep(0.002)
            self.keeper.wake.set()
            self.assertTrue(opened.wait(20))
        self.assertEqual(passed, [1])

    def test_the_count_is_lost(self):
        """Счёт пропал посреди боёв: героя откроют заново, а программа живёт дальше; о неожиданной ошибке журнал говорит раз."""
        self.door.set()
        for fail, again in ((pobcount.Gone('fell'), True), (AssertionError('no'), False), (AssertionError('no'), False)):
            self.keeper.fights(self.hero('a', fail), [1])
            self.assertEqual(self.ready.wait(20 if again else 0.3), again, str(fail))
            self.ready.clear()
        self.assertEqual([x for x in self.said if 'AssertionError' in x], ['damage count: AssertionError: no'])
        self.assertTrue(self.keeper.thread.is_alive())


POOL = {'life': 1000.0, 'es': 400.0, 'armour': 500, 'evasion': 300}


def skills(level=8):
    """Умения учебного героя у программы (heroinput): удар с камнем, чары — камень вырос, волк — от вещи."""
    made = [('G/Strike', 'Удар (Strike)', 'gem', level), ('G/Fire', 'Огненный шар (Fireball)', 'gem', 8), ('G/Wolf', 'Волк (Wolf)', 'item', None)]
    return [{'gem': g, 'title': t, 'how': how, 'levels': {'own': lv}} for g, t, how, lv in made]


def prep(**more):
    return dict({'hk': 'hero', 'hin': {'heroLevel': 60, 'skills': skills()}}, **more)


class CountedTest(unittest.TestCase):
    """Бой счётом Path of Building: запас босса — 1400, на урон в секунду."""

    def setUp(self):
        self.resist = {}
        for name, answer in (('boss_pool', lambda *_a: POOL), ('boss_resist', lambda *_a: self.resist)):
            what = mock.patch.object(bossfight, name, answer)
            what.start()
            self.addCleanup(what.stop)

    def seconds(self, h, level=65):
        """{умение: секунд} боя h, счёт уже ответил."""
        if h.attacks('boss', level) == SOON:
            for _ in h.count.meet(list(h.wishes)):
                pass
            h.wishes.clear()
        rows = h.attacks('boss', level)
        self.assertEqual([r['fast']['seconds'] for r in rows], sorted(r['fast']['seconds'] for r in rows))
        self.assertTrue(all(r['fast'] == r['slow'] for r in rows))
        return {r['skill']: round(r['fast']['seconds'], 2) for r in rows}

    def test_all_at_once_and_one_by_one(self):
        """Герой бьёт, волк — рядом: 1400 / 140 = 10 с; одним ударом — 14, одними чарами — 23,3, одним волком — 35."""
        h = bossfight.Counted(None, count(), prep())
        self.assertEqual(h.attacks('boss', 65), SOON)
        self.assertEqual(list(h.wishes), [(PLAIN, None)])
        self.assertEqual(self.seconds(h), {WHOLE: 10, 'strike': 14, 'fire': 23.33, 'wolf': 35})
        self.resist = {'fire': 75}
        self.assertEqual(self.seconds(h), {WHOLE: 10, 'strike': 14, 'wolf': 35, 'fire': 93.33})
        whole, strike, wolf = h.attacks('boss', 65)[:3]
        self.assertEqual([(a['gem'], a.get('title'), a['name']) for a in (whole, strike, wolf)],
                         [(None, None, None), ('G/Strike', 'Удар (Strike)', 'Strike'), ('G/Wolf', 'Волк (Wolf)', 'Wolf')])
        self.assertEqual([h.gems(a) for a in (whole, strike)], [{'G/Strike', 'G/Wolf'}, {'G/Strike'}])

    def test_the_hero_strikes_with_one_skill(self):
        """Урон героя — одна его атака: своей строки «всем уроном» нет, а у атаки — всё, что прибавляет ей бой (засада: 1,25 урона)."""
        got = count()
        got.model = types.SimpleNamespace(aims=[('strike', ())], value=lambda outs: outs[0].total * 1.25, by='attack', casts=False)
        self.assertEqual(self.seconds(bossfight.Counted(None, got, prep())), {'strike': 11.2, 'fire': 23.33, 'wolf': 35})

    def test_no_time_is_made_up(self):
        """Счёт отказался или урона нет — нет и времени."""
        refused = count(Link(refuse=[dict(PLAIN)]))
        self.assertEqual(self.seconds(bossfight.Counted(None, refused, prep())), {})
        with mock.patch.dict(POOL, life=0.0, es=0.0):
            self.assertEqual(self.seconds(bossfight.Counted(None, count(), prep())), {})

    def test_two_levels_later(self):
        """Тот же герой позже: +2 уровня, узел дерева и выросший камень — счёту, а камень от вещи и прочее, что план прибавит, — нет."""
        what = [{'kind': 'node', 'id': 'n1'}, {'kind': 'gem', 'gem': 'G/Strike', 'level': 9}]
        then = {'hk': 'hero+2', 'hin': {'heroLevel': 62, 'skills': skills(9)}}
        h = bossfight.Counted(None, count(), prep(ahead=then, what=what))
        self.assertEqual((h.ahead.late, h.what, h.ahead.ahead), (LATER, what, None))
        self.assertIs(h.ahead.wishes, h.wishes)                     # о нём спрашивают тем же разом
        self.assertEqual(self.seconds(h.ahead), {WHOLE: 8.33, 'strike': 11.67, 'fire': 19.44, 'wolf': 29.17})
        self.assertNotEqual(h.ahead.sign, h.sign)
        self.assertIsNone(bossfight.Counted(None, count(), prep()).ahead)

    def test_the_rows_of_the_page(self):
        """Бой всем уроном — без имени и среди «одной атакой» его нет; атаки с одним именем — одной строкой."""
        h = bossfight.Counted(None, count(Link(tp.skill('again', tp.got(TotalDPS=30), key='0'))), prep())
        self.seconds(h)
        got = herodamage.fight_time(h.attacks('boss', 65), lambda a: a['gem'])
        self.assertEqual(got['best'], {'name': None, 'seconds': 10.0, 'from': False})
        self.assertEqual([(r['name'], round(r['seconds'])) for r in got['top']], [('G/Strike', 14), ('G/Fire', 23), ('G/Wolf', 35)])
        one = herodamage.fight_time(h.attacks('boss', 65)[1:], lambda a: a['gem'])
        self.assertEqual((one['best'], one['best']['name']), (one['top'][0], 'G/Strike'))
        self.assertIsNone(herodamage.fight_time([], str))


class FakeCount:
    """Герой у счёта: whole — весь его урон в секунду, each — порознь; о каждом бое отвечает, когда скажут (tell). Второе умение счёт
    добавил сам — у героя программы его нет."""
    rules = RULES

    def __init__(self, sign, whole=1e5, each=(6e4, 4e4), by='minion', gems=(0, 1)):
        self.sign, self.whole, self.each, self.damage0, self.fights, self.gem, self.without = sign, whole, list(each), whole, {}, gems, ()
        self.model = types.SimpleNamespace(by=by, aims=[('a', ()), ('b', ())])
        self.beside = mock.Mock(side_effect=ValueError('вещи здесь не меряют'))

    def strikes(self, _gem):
        return True

    def attacks(self):
        return [{'aim': 'ab'[n], 'name': 'Attack %d' % n} for n in range(len(self.each))]

    def skill_no(self, skill):
        return self.gem['ab'.index(skill['aim'])]

    def mine(self):
        return set(self.gem)

    def meet(self, asks):
        self.fights.update({(foe, late): (self.whole * (1.2 if late else 1), self.each) for foe, late in asks})
        return ()


class Keeper(tg.FakeKeeper):
    """tg.FakeKeeper, у которого страница спрашивает о боях: asks — о чём спросила; tell — ответить на всё спрошенное."""

    def __init__(self, answer=False, heroes=('attack', 'minion')):
        super().__init__(answer, heroes)
        self.asks = []

    def fights(self, count, asks):
        self.asks += [(count, a) for a in asks]

    def tell(self):
        for count_, a in self.asks:
            count_.meet([a])
        self.asks = []


BOSS = 'boss-armando-the-showman'


class PageTest(tg.GearCase):
    """Программа: босс кампании впереди и карты. Герой бьёт кинжалом — прежний счёт такого удара в бою не видит."""
    goals = ti.GOALS + [{'id': BOSS, 'kind': 'boss', 'need': 'den', 'title': 'Армандо, хозяин балагана (Armando, the Showman)'}] + [
        {'id': 'skill-' + who, 'kind': 'skill', 'group': 'Навыки', 'gemFrom': 5, 'title': ti.MONSTERS[gem]}
        for who, gem in (('beast', 'Companion: {0}'), ('ghost', 'Spectre: {0}'))]
    STEPS = [{'id': 'den', 'zone': 'G5_4', 'name': 'Притон удовольствий'}, {'id': 'maps-65', 'level': 65, 'name': 'Карты'}]

    def setUp(self):
        with mock.patch.object(tc, 'STEPS', tc.STEPS + self.STEPS):
            super().setUp()
        self.keeper = self.app.counter = Keeper(None)

    def see(self, lang='ru'):
        """Время боя с Армандо в новом состоянии."""
        self.app._bump()
        with self.app.cond:
            return self.app.view(lang)['bz']['goals'][BOSS]['time']

    def life(self):
        """Запас Армандо: он один."""
        data, bzd = herodamage.load_cat(self.app.catalog), bossdanger.load(self.app.catalog)
        f = self.app.view()['bz']['goals'][BOSS]
        slots = self.app._zone_slots(data, bzd, [bzd.by_key[BOSS]], 'G5_4')
        pools = [herodamage.boss_pool(data, m, f['level']) for slot in slots for name in slot for m in data['bosses'][name]]
        return sum(p['life'] + p['es'] for p in pools)

    def test_the_time_comes_when_the_count_answers(self):
        """Счёт открывает героя, потом считает бой — времени ещё нет, и страница не ждёт; сменился герой — стоит прежнее, пока не
        готово новое. «Через 2 уровня» — у босса кампании впереди."""
        self.assertEqual((self.see(), self.app._fighter), (None, SOON))
        self.keeper.answer = one = FakeCount('one')
        self.assertIsNone(self.see())
        self.assertTrue(self.keeper.asks)
        self.keeper.tell()
        got = self.see()
        self.assertEqual(self.keeper.asks, [])
        self.assertIsNone(got['best']['name'])
        self.assertAlmostEqual(got['best']['seconds'], self.life() / 1e5)
        self.assertEqual([(str(r['name']), round(r['seconds'] / got['best']['seconds'], 2)) for r in got['top']], [('Удар гадюки', 1.67), ('Attack 1', 2.5)])
        ahead = got['ahead']
        self.assertEqual((ahead['levels'], ahead['name']), (2, None))
        self.assertAlmostEqual(ahead['seconds'], got['best']['seconds'] / 1.2)
        self.keeper.answer = None                       # надел вещь: героя открывают заново
        self.assertEqual(self.see(), got)
        self.keeper.answer = FakeCount('two', whole=2e5)
        self.assertEqual(self.see(), got)
        self.keeper.tell()
        self.assertAlmostEqual(self.see()['best']['seconds'], self.life() / 2e5)
        for answer in (one, None):                      # вернул прежнюю вещь, взялся за новую: стоит то, что видел последним
            self.keeper.answer = answer
            self.assertEqual(self.see(), got)

    def test_the_craft_page_does_not_start_again(self):
        """Страница «Крафт» считает десять секунд, а счёт урона тем временем шлёт толчки. Время боёв и ответ, который состояние уже взяло (его
        спросили раньше, чем толчок дождался замка), посчитанного не сбрасывают; ответ, которого оно не видело, сбрасывает: без урона всё иначе."""
        app, keeper = self.app, self.keeper
        keeper.newest = lambda: keeper.answer

        def push(call):
            was = app.state_version, app.version
            call()
            return app.state_version - was[0], app.version - was[1]
        with app.cond:
            app.view('ru')                                      # счёт ещё открывает героя
            keeper.answer = FakeCount('one')
            self.assertEqual(push(app._count_ready), (1, 1))
            app.view('ru')
            desk = app.desk_for('ru')
            self.assertEqual(push(app._count_ready), (0, 1))
            keeper.answer = None                                # надел вещь: героя открывают заново
            app._bump()
            app.view('ru')
            keeper.answer = FakeCount('two')
            self.assertEqual((push(lambda: app.view('ru')), push(app._count_ready)), ((1, 0), (0, 1)))
            self.assertIsNot(app.desk_for('ru'), desk)
            keeper.answer = None                                # счёт пропал
            self.assertEqual(push(app._count_ready), (1, 1))
            keeper.answer = False                               # и другого нет: ответы без него
            app.view('ru')
            self.assertEqual(push(app._count_ready), (1, 1))
            with mock.patch.object(pobcount, 'Keeper') as made, mock.patch.object(type(app.know_path), 'exists', lambda _p: True):
                app.count_on('.')
            app.counter = keeper
            self.assertEqual(push(made.call_args.kwargs['fought']), (0, 1))
            self.assertEqual(made.call_args.args[2], app._count_ready)

    def test_whose_time_it_is(self):
        """Кинжал и зверей прежний счёт в бою не видит: нет Path of Building — нет и времени, а не «59 минут» тем, что видно. Чары он знает."""
        for answer, by, time_ in ((False, 'attack', False), (False, None, False), (False, 'spell', True), (FakeCount('c'), 'attack', True)):
            with self.subTest(answer=bool(answer), by=by), mock.patch.object(tg.geardmg, 'main_skill', return_value=('SkillGemViperStrike', by)):
                self.app._meters = (None, {}, None, (None, None))
                self.keeper.answer = answer
                self.see()
                self.keeper.tell()
                self.see()
                self.assertEqual(type(self.app._fighter).__name__, 'NoneType' if not time_ else 'Counted' if answer else 'Old')
        self.app.counter = None
        self.app._meters = (None, {}, None, (None, None))
        self.assertIsNone(self.see())

    def test_whose_damage_is_not_in_the_time(self):
        """Чьего урона программа не знает, сказано и у боя: во времени его нет — «Не в счёте», а нет самого времени — почему. Счёт
        открывает героя — стоят прежние слова, как и прежнее время."""
        def words(lang='ru'):
            self.see(lang)
            self.keeper.tell()
            self.see(lang)
            bz = json.loads(self.told(lang))['bz']
            return bz['without'], bz['uncounted']
        self.keeper.answer = FakeCount('whole')
        self.assertEqual(words(), (None, None))
        self.keeper.answer = short = FakeCount('short')
        short.without = (0,)
        self.assertEqual(words(), ('программа не знает урона «Удар гадюки»', None))
        self.assertEqual(words('en'), ('the program does not know the damage of “Viper Strike”', None))
        self.keeper.answer = None                       # надел вещь: героя открывают заново
        self.assertEqual(words(), ('программа не знает урона «Удар гадюки»', None))
        self.keeper.answer = False                      # счёт героя не взял: причина другая — и из-за зверя
        self.assertEqual(words(), (None, None))
        self.keeper.lost = (0,)
        self.assertEqual(words(), (None, 'Урон героя не посчитан: программа не знает урона «Удар гадюки»'))
        self.assertIsNone(self.see())
        with mock.patch.object(tg.geardmg, 'main_skill', return_value=('SkillGemViperStrike', 'spell')):     # чары меряет прежний счёт
            self.app._meters = (None, {}, None, (None, None))
            self.assertEqual((words(), type(self.app._fighter).__name__), ((None, None), 'Old'))

    def test_the_points_of_a_quest(self):
        """Очки дерева, что дало задание, — тоже повод пересчитать «через 2 уровня»: лог о них узлом не говорит."""
        data = herodamage.load_cat(self.app.catalog)
        with self.app.cond:
            v = self.app.view()
            one, two = (self.app._damage_prep(dict(v, tree=dict(v.get('tree') or {}, free=n)), data)['hk'] for n in (0, 2))
        self.assertNotEqual(one, two)

    def test_every_language(self):
        """Имена атак — словами игры на языке страницы, у боя всем уроном имени нет."""
        self.keeper.answer = FakeCount('one')
        for lang, name in (('ru', 'Удар гадюки'), ('en', 'Viper Strike'), ('de', 'Vipernschlag')):
            self.see(lang)
            self.keeper.tell()
            got = json.loads(self.told(lang))['bz']['goals'][BOSS]['time']
            self.assertIsNone(got['best']['name'])
            self.assertEqual(got['top'][0]['name'], name)

    def test_a_monster_in_every_language(self):
        """Атака приручённого зверя или призрака — его камень с именем монстра, каким его зовёт клиент игры на языке страницы: и в бою, и в том,
        что герой возьмёт через 2 уровня."""
        for goal in ('skill-beast', 'skill-ghost'):
            self.assertTrue(self.app.mark(goal, 1))
        self.keeper.answer = FakeCount('one', gems=(1, 2))
        for lang, *names in (('ru', 'Компаньон: Свирепый хряк', 'Призрак: Заряженный подвижник'), ('en', 'Companion: Diretusk Boar', 'Spectre: Powered Zealot'),
                             ('de', 'Gefährte: Düsterhauer Eber', 'Schemen: Angetriebener Eiferer'),
                             ('fr', 'Compagnon : Sanglier à grandes défenses', 'Spectre: Zélote chargé'),
                             ('th', 'สหาย: Diretusk Boar', 'สเปคเตอร์: Powered Zealot')):
            self.see(lang)
            self.keeper.tell()
            self.assertEqual([r['name'] for r in json.loads(self.told(lang))['bz']['goals'][BOSS]['time']['top']], names)
            what = [{'kind': 'gem', 'name': gem, 'title': ti.MONSTERS[gem], 'level': 7} for gem in ('Companion: {0}', 'Spectre: {0}')]
            self.assertEqual([x['name'] for x in self.app._ahead_what(what, lang)], names)

    def told(self, lang):
        self.app._bump()
        with self.app.cond:
            return self.app.view_json(lang)


class MapsTest(PageTest):
    """Герой на картах: тиры и бои карт — отдельными запросами страницы."""
    log_text = ti.LOG + '\n'.join(['2026/12/20 21:20:00 1 a [INFO Client 1] : Проба (Тень) достигает 66 уровня',
                                   '2026/12/20 21:20:55 1 a [DEBUG Client 1] Generating level 65 area "MapOvergrown" with seed 5',
                                   '2026/12/20 21:20:56 1 a [INFO Client 1] [SCENE] Set Source [Заросли]']) + '\n'

    # проверки кампании — у PageTest
    test_the_time_comes_when_the_count_answers = test_whose_time_it_is = test_the_points_of_a_quest = test_every_language = None
    test_whose_damage_is_not_in_the_time = test_a_monster_in_every_language = None

    def test_a_request_of_the_page_waits(self):
        """Бои карт (/api/bz) и тиры (/api/bzt) — отдельным запросом: он ждёт счёт, отпустив программу, а дольше FIGHTS — отвечает тем, что есть."""
        self.keeper.answer = FakeCount('one')
        self.app._bump()
        with self.app.cond:
            sig = self.app.view('ru')['bz']['timeSig']
        self.assertIsNotNone(sig)
        views = ((self.app.bz_view, ('ru', 65)), (self.app.bzt_view, ('ru', sig)))
        with self.app.cond:
            self.assertEqual([view(*args, last=False) for view, args in views], [None, None])
            with mock.patch.object(server, 'FIGHTS', 0.05):
                maps, tiers = (self.app.waited(view, *args) for view, args in views)
        self.assertTrue(maps['maps'])
        self.assertEqual({str(m['fight']['time']) for m in maps['maps']}, {'None'})
        self.assertIsNone(tiers['sig'])                 # страница спросит ещё раз

        def answer():
            time.sleep(0.05)
            with self.app.cond:
                self.keeper.tell()
                self.app._bump()
        with self.app.cond:
            threading.Thread(target=answer, daemon=True).start()
            maps, tiers = (self.app.waited(view, *args) for view, args in views)
        self.assertEqual((tiers['sig'], tiers['whole'], [t['tier'] for t in tiers['tiers']]), (sig, True, [1]))
        usual = tiers['tiers'][0]
        self.assertEqual([str(r['name']) for r in usual['top']], ['Удар гадюки', 'Attack 1'])
        times = [m['fight']['time'] for m in maps['maps'] if m['fight']['time']]
        self.assertEqual({t['best']['name'] for t in times}, {None})
        self.assertAlmostEqual(min(t['usual'] for t in times), usual['seconds'])
        self.assertTrue(all(abs(t['ratio'] * t['usual'] - t['best']['seconds']) < 1e-6 for t in times))


@unittest.skipUnless(tp.FILES, tp.NO_FILES)
class RealTest(tp.RealCase):
    """Сам Path of Building: герой с кинжалом и «Ударом гадюки» против целей с разной защитой."""

    def hero(self):
        """Счёт нынешнего героя — и поток его в покое: герой у процесса открыт один."""
        self.wear(self.gloves(*self.WORN))
        got = self.meter().dmg
        until = time.monotonic() + 90
        while (self.keeper.busy or self.keeper.next or self.keeper.fight) and time.monotonic() < until:
            time.sleep(0.02)
        return got

    def fight(self, count_, *asks):
        asks = [(foe, late) for foe, late in asks]
        for _ in count_.meet(asks):
            pass
        return [count_.fights[a][0] for a in asks]

    def test_the_target_and_the_hero_later(self):
        got = self.hero()
        target = lambda armour=0, resist=(), evasion=0: got.rules.foe(33, armour, evasion, dict(resist))                 # noqa: E731
        bare, armoured, poisoned, quick = self.fight(got, (target(), None), (target(5000), None), (target(0, {'chaos': 75}), None),
                                                     (target(0, (), 100000), None))
        # броня режет удары, но не яд; сопротивление хаосу — яд, но не удары; уклонение — и то и другое
        self.assertLess(armoured, bare)
        self.assertLess(poisoned, bare)
        self.assertLess(quick, 0.7 * bare)
        self.assertAlmostEqual(got.damage(), got.damage0, delta=1e-6 * got.damage0)         # у нынешнего героя цель прежняя
        # герой позже — тот же, кого открыли заново с этим узлом (урон атак), уровнем и камнем; узла, какого счёт не знает, — нет у обоих
        n = next(i for i, x in enumerate(got.hero['skills']) if x['gem'] == 'SkillGemViperStrike')
        node = next(k for k, rows in sorted(self.app.tree_values().items()) if [c for c, _v in rows] == ['attack_damage_+%'])
        late = (2, (node, 'no such node'), ((n, got.hero['skills'][n]['level'] + 3),))
        then, now, older = self.fight(got, (target(500), late), (target(500), None), (target(500), (2, (), late[2])))
        self.assertGreater(then, 1.1 * now)
        self.assertGreater(then, 1.005 * older)         # и узел прибавил своё
        about = copy.deepcopy(got.hero)
        about.update(level=about['level'] + 2, nodes=about['nodes'] + [node])
        about['skills'][n]['level'] += 3
        new = pobcount.Count(got.link, got.rules, about, got.cat, got.speech)
        self.assertAlmostEqual(self.fight(new, (target(500), None))[0], then, delta=1e-6 * then)


if __name__ == '__main__':
    unittest.main()
