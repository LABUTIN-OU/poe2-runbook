# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Урон героя счётом Path of Building: правила поверх него (pobcount), его процесс (Link, Keeper), перевод героя и песочница
(pobhost). Числа правил сосчитаны вручную. Проверки с самим счётом идут, когда рядом с программой лежат его файлы (папка pob).

Запуск: python -X utf8 -m unittest planner.test_pobcount"""
import collections
import contextlib
import gc
import gzip
import json
import math
import os
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
import weakref
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import datafile  # noqa: E402
import gamedata  # noqa: E402
import geardmg  # noqa: E402
import herodamage  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import pobcount  # noqa: E402
import pobhost  # noqa: E402
import test_craftdesk as tc  # noqa: E402
import test_geardmg as tg  # noqa: E402
import weapondmg  # noqa: E402
from test_refusals import held  # noqa: E402

ROOT = Path(HERE).parent
RULES = ROOT / 'knowledge' / 'damage-rules.json'
KINDS = {'attack', 'minion', 'spell', 'command'}        # чем бьёт герой, которого считает Path of Building (Rules.heroes)
HOME = ROOT / pobcount.HOME
FILES = all((HOME / n).is_file() for n in (pobcount.CORE, pobcount.SUMS) + pobhost.DLLS)
NO_FILES = 'нет файлов счёта (папка pob: packaging/pobcore.py)'


def got(**nums):
    """Ответ счёта об одном умении; «taken:Physical» пишется taken_Physical, чего нет — ноль."""
    row = [float(nums.pop(name.replace(':', '_'), 0.0)) for name in pobcount.FIELDS]
    assert not nums, nums
    return {'hero': row}


def blow(speed, hit, poison=0.0, lasts=0.0, **more):
    """Удар оружием: speed раз в секунду по hit урона, у яда от удара — poison в секунду lasts секунд."""
    dps = poison * speed * lasts
    return got(**dict({'TotalDPS': speed * hit, 'AverageDamage': hit, 'Speed': speed, 'CastRate': speed, 'HitChance': 100, 'PoisonDPS': dps,
                       'PoisonDuration': lasts, 'TotalDotDPS': dps, 'PhysicalStoredCombinedAvg': hit, 'taken_Physical': 0.8, 'taken_Chaos': 1.0}, **more))


def skill(aim, answer, types=('Attack',), **more):
    return dict({'aim': aim, 'id': aim, 'part': 1, 'types': list(types), 'got': answer, 'traits': {}, 'source': None}, **more)


class SumTest(unittest.TestCase):
    """Одно число из чисел счёта."""

    def test_one_skill(self):
        """Удары, урон со временем и добивание — вместе; приспешники умножены на их число."""
        out = pobcount.Out(got(TotalDPS=100, TotalDotDPS=50, CullMultiplier=1.1))
        self.assertAlmostEqual(out.total, 165)
        minions = pobcount.Out(dict(got(), minion=got(TotalDPS=20, TotalDotDPS=5)['hero'], count=4))
        self.assertAlmostEqual(minions.total, 100)
        self.assertEqual(pobcount.Out(None).total, 0)

    def test_hits_and_poison(self):
        """Два оружия — два удара за применение; яд одного удара — весь яд, делённый на удары, что накладывают его за срок."""
        out = pobcount.Out(got(TotalDPS=400, AverageDamage=100, Speed=2, PoisonDPS=240, PoisonDuration=3))
        self.assertEqual((out.hits, out.poison, out.time), (2, 20, 0.5))

    def test_the_converting_pair(self):
        """«Удар» кладёт яд, «Укус» превращает его: за круг в секунду — удары 100 + 200 + 2 × 50, яд первого 30/с на 4 + 0,5 с, яд
        второй части 2 × 10/с на 5 с. 400 + 135 + 100."""
        combo = pobcount.PoisonToNecrotic({'skill': 'bite', 'part': 1, 'extra': {'part': 2, 'times': 2}, 'line': 'many poisons'})
        outs = [pobcount.Out(x) for x in (blow(2, 100, 30, 4), blow(2, 200), blow(2, 50, 10, 5))]
        self.assertAlmostEqual(combo.value(outs), 635)
        self.assertAlmostEqual(combo.pace(outs), 4)             # за секунду: удар, укус и два удара второй части
        self.assertEqual(combo.value([pobcount.Out(None)] * 3), 0)

    def test_who_makes_the_pair(self):
        """Яды кладёт любое другое умение оружием, что травит; чары, взрыв по случаю и само умение — нет."""
        combo = pobcount.PoisonToNecrotic({'skill': 'bite', 'part': 1, 'extra': {'part': 2, 'times': 2}, 'line': 'many poisons'})
        bite = [skill('bite', blow(2, 200, 5, 1)), skill('bite-2', blow(2, 50), id='bite', part=2)]
        others = [skill('strike', blow(2, 100, 30, 4)), skill('clean', blow(2, 900)), skill('spell', blow(2, 100, 30, 4), ('Spell',)),
                  skill('nova', blow(2, 100, 30, 4), ('Attack', 'Triggered'))]
        self.assertEqual(combo.pairs(bite + others), [[('strike', ('many poisons',)), ('bite', ()), ('bite-2', ('many poisons',))]])
        self.assertEqual(combo.pairs(others), [])               # превращать нечем

    def test_the_best_of_the_hero(self):
        """Урон героя — лучшее умение; обычная атака не в счёт. Связка берётся, когда она сильнее обоих."""
        rules = pobcount.Rules(RULES)
        skills = [skill('Default', blow(9, 900), source='Default Attack'), skill('strike', blow(2, 100, 30, 4)), skill('smite', blow(1, 150))]
        ask = lambda aims: [next(s['got'] for s in skills if s['aim'] == a[0]) for a in aims]       # noqa: E731
        model = pobcount.Model.best(skills, rules, ask)
        self.assertEqual((model.names, model.kind, model.by), (['strike'], 'skill', 'attack'))
        bite = rules.combos[0]['skill']
        skills += [skill('bite', blow(2, 200), id=bite), skill('bite-2', blow(2, 50, 10, 5), id=bite, part=2)]
        self.assertEqual(pobcount.Model.best(skills, rules, ask).names, ['strike', bite, bite])
        self.assertIsNone(pobcount.Model.best([skill('none', got())], rules, ask))

    # постоянные приспешники дерутся сами — и те, кому можно приказать; джинн без приказа не бьёт, поднятые на время — тоже дело героя
    BEAST, SKELETON, DJINN = ('Minion', 'Persistent'), ('Minion', 'Persistent', 'CommandableMinion'), ('Minion', 'Persistent', 'CommandableMinion', 'MinionsAreUndamagable')
    ZOMBIE = ('Minion', 'Duration')

    def test_what_a_skill_deals_with(self):
        summon = dict(got(), minion=got()['hero'])
        self.assertEqual([pobcount.deals(s) for s in (skill('a', got()), skill('b', got(), ('Spell',)), *(skill('c', summon, types) for types in (
            self.BEAST, self.SKELETON, self.DJINN, self.ZOMBIE)))], ['attack', 'spell', 'minion', 'minion', 'command', 'command'])

    def test_minions_fight_beside_the_hero(self):
        """Урон героя — его лучший удар и рядом все приспешники, что дерутся сами: 200 + 300 + 2 × 50. Чем он бьёт — по большей части."""
        rules = pobcount.Rules(RULES)
        summon = lambda aim, dps, types, count=1, **more: skill(aim, dict(got(), minion=got(TotalDPS=dps)['hero'], count=count), types, **more)     # noqa: E731
        strike, big = skill('strike', blow(2, 100)), skill('big', blow(2, 1000))
        beasts = [summon('beast', 300, self.BEAST), summon('beast-2', 90, self.BEAST, id='beast', part=2), summon('bones', 50, self.SKELETON, 2)]

        def best(*skills):
            ask = lambda aims: [next(s['got'] for s in skills if s['aim'] == a[0]) for a in aims]       # noqa: E731
            model = pobcount.Model.best(list(skills), rules, ask)
            return model and (model.names, model.by, round(model.value([pobcount.Out(x) for x in ask(model.aims)])))
        self.assertEqual(best(strike, *beasts), (['strike', 'beast', 'bones'], 'minion', 600))      # из двух частей призыва — одна, сильнейшая
        self.assertEqual(best(big, *beasts), (['big', 'beast', 'bones'], 'attack', 2400))
        self.assertEqual(best(*beasts), (['beast', 'bones'], 'minion', 400))
        self.assertEqual(best(strike, summon('fly', 1, self.BEAST)), (['strike'], 'attack', 200))   # доля процента: ответа не меняет
        self.assertEqual(best(skill('weak', blow(1, 1)), *beasts), (['beast', 'bones'], 'minion', 400))
        # два одинаковых зверя — двое; поднятые на время — удар самого героя, один из всех; приказ джинну — рядом с ним
        self.assertEqual(best(*(summon('beast%d' % n, 300, self.BEAST, id='beast', key=str(n)) for n in (1, 2)))[2], 600)
        self.assertEqual(best(strike, summon('zombie', 500, self.ZOMBIE), beasts[0]), (['zombie', 'beast'], 'command', 800))
        self.assertEqual(best(strike, summon('djinn', 900, self.DJINN), beasts[0]), (['strike', 'djinn', 'beast'], 'command', 1400))
        self.assertIsNone(best(summon('idle', 0, self.BEAST)))
        # own — чем герой бьёт сам, каким бы малым рядом с приспешниками ни был его удар (charmuse: свирепость — только его атакам)
        ask = lambda skills: lambda aims: [next(s['got'] for s in skills if s['aim'] == a[0]) for a in aims]       # noqa: E731
        own = lambda *skills: pobcount.Model.best(list(skills), rules, ask(skills)).own       # noqa: E731
        self.assertEqual([own(strike, *beasts), own(strike), own(*beasts), own(skill('weak', blow(1, 1)), *beasts)], ['attack', 'attack', None, None])


class CastTest(unittest.TestCase):
    """Чародей и его джинны: чем он бьёт и что ему даёт другой предмет."""

    @staticmethod
    def spell(aim, dps, *types, **more):
        return skill(aim, got(TotalDPS=dps), ('Spell', *types), **more)

    @staticmethod
    def best(*skills):
        ask = lambda aims: [next(s['got'] for s in skills if s['aim'] == a[0]) for a in aims]           # noqa: E731
        model = pobcount.Model.best(list(skills), pobcount.Rules(RULES), ask)
        return model, model.value([pobcount.Out(x) for x in ask(model.aims)])

    def test_an_order_takes_the_time_of_the_hero(self):
        """Приказ — 0,4 с героя: полраза в секунду и четверть раза — 0,3 его времени, чарами он бьёт остальные 0,7. 1000 × 0,7 + 600 + 300."""
        order = lambda aim, dps, speed: skill(aim, dict(got(), minion=got(TotalDPS=dps, Speed=speed)['hero']), SumTest.DJINN, time=0.4)      # noqa: E731
        model, damage = self.best(self.spell('bolt', 1000), order('slam', 600, 0.5), order('bomb', 300, 0.25))
        self.assertEqual((model.names, model.by, model.casts), (['bolt', 'slam', 'bomb'], 'spell', True))
        self.assertAlmostEqual(damage, 1600)
        model, damage = self.best(self.spell('bolt', 100), order('slam', 600, 0.5))
        self.assertEqual((model.by, model.casts), ('command', True))
        self.assertAlmostEqual(damage, 680)
        beast = skill('beast', dict(got(), minion=got(TotalDPS=900)['hero']), SumTest.BEAST)
        self.assertEqual([(m.by, m.casts) for m, _d in (self.best(beast, self.spell('bolt', 100)), self.best(beast, skill('strike', blow(1, 100))), self.best(beast))],
                         [('minion', True), ('minion', False), ('minion', False)])

    def test_which_part_of_a_spell(self):
        """Часть, которой нужен заряд стихии, — не в счёт, как и на poe.ninja; чары, что срабатывают сами, — когда больше бить нечем."""
        rules = pobcount.Rules(RULES)
        self.assertIn('Fire-Infused', rules.charged)
        plain, full = self.spell('plain', 100, label='Explosion'), self.spell('full', 900, label='Fire-Infused')
        scream = self.spell('scream', 5000, 'Triggered')
        self.assertEqual([self.best(*x)[0].names for x in ((plain, full, scream), (scream, full), (self.spell('weak', 1), scream))],
                         [['plain'], ['scream'], ['weak']])

    def test_the_second_spell(self):
        """Главные чары — от предмета: с другим их не станет, и нужны следующие по силе, какими бы слабыми ни были. Главные — камнем: обгонят их
        только близкие, от половины. Бьёт оружием — второго не спрашивают."""
        item, stone = (self.spell('main', 1000, source=x) for x in ('Item:1:Ashen Staff', None))
        near, far = self.spell('near', 600), self.spell('far', 200)
        self.assertEqual([list(self.best(*x)[0].spare) for x in ((item, far), (stone, near, far), (stone, far), (skill('strike', blow(1, 1000)), near))],
                         [[('far', ())], [('near', ())], [], []])

    def test_whose_level_is_damage(self):
        """Уровень умений план назвал первым: у героя, чей урон — приспешники, хоть сами, хоть по приказу, решает этот урон, у прочих — сам
        уровень."""
        def meter(by, live=1):
            return types.SimpleNamespace(level=lambda sid: sid == 'minion_level', dmg=types.SimpleNamespace(by=by), _given=lambda sid: False, live=lambda sid: live)
        self.assertEqual([geardmg.Meter.alone(meter(by), 'minion_level') for by in ('attack', 'spell', None, 'minion', 'command')], [True, True, True, False, False])
        self.assertEqual([geardmg.Meter.alone(meter('command', 0), 'minion_level'), geardmg.Meter.alone(meter('attack'), 'spirit')], [True, False])

    def test_what_is_told_in_words(self):
        """Чары, что срабатывают сами, в урон чародея не вошли: заметные (от десятой доли) герой называет словами, как и чары найденного предмета."""
        big, small, own = self.spell('scream', 300, 'Triggered'), self.spell('spark', 50, 'Triggered'), self.spell('own', 900, label='Fire-Infused')
        numbers = {'scream': 3, 'spark': 4, 'own': 5}

        def told(*skills, without=()):
            model, damage = self.best(*skills)
            hero = pobcount.Count.__new__(pobcount.Count)
            hero.__dict__.update(model=model, damage0=damage, seen={'skills': [dict(s, name=s['aim']) for s in skills]}, rules=pobcount.Rules(RULES), without=without,
                                 skill_no=lambda s: numbers.get(s['aim']))
            return hero._idle()
        bolt = self.spell('bolt', 1000)
        self.assertEqual([told(bolt, big, small, own), told(bolt, big, without=(3,)), told(big), told(skill('strike', blow(1, 1000)), big)], [(3,), (), (), ()])
        speech = pobcount.Speech(tc.current())
        gives = lambda name: {'grants': [{'skill': name, 'level': 9}]}                                      # noqa: E731
        ids = [[g for g, _n in speech.gives(gives(x))] for x in ('Eternal Screams', 'Firebolt')]
        self.assertEqual(ids, [['EternalScreamsPlayer'], ['FireboltPlayer']])

    def test_the_outcome_is_certain(self):
        """Чары предмета срабатывают сами, и как часто — счёт не знает: прибавку меряют против наибольшего урона с прежним предметом, убыль —
        наибольшим с новым. Зависит исход от частоты — числа нет. Такие чары с обоими предметами разницы не делают."""
        with_ = lambda hits, **loose: pobcount.Dealt(hits, loose) if loose else hits                          # noqa: E731
        rows = {'обычные': (100.0, 120.0), 'хуже': (100.0, with_(0.0, a=60.0)), 'как повезёт': (100.0, with_(0.0, a=160.0)), 'и без них лучше': (100.0, with_(130.0, a=60.0)),
                'сняли — хуже': (with_(100.0, a=60.0), 90.0), 'сняли — как повезёт': (with_(100.0, a=60.0), 130.0), 'сняли — лучше': (with_(100.0, a=60.0), 200.0),
                'те же': (with_(100.0, a=60.0), with_(130.0, a=70.0)), 'свои у каждого': (with_(100.0, a=60.0), with_(130.0, b=10.0)),
                'свои, и лучше': (with_(100.0, a=60.0), with_(170.0, b=10.0))}
        self.assertEqual({k: geardmg.Meter.sure(*x) for k, x in rows.items()},
                         {'обычные': (100, 120, {}), 'хуже': (100, 60, {}), 'как повезёт': None, 'и без них лучше': (100, 130, {'a': 60}),
                          'сняли — хуже': (100, 90, {'a': 60}), 'сняли — как повезёт': None, 'сняли — лучше': (160, 200, {}),
                          'те же': (100, 130, {'a': 70}), 'свои у каждого': None, 'свои, и лучше': (160, 170, {'b': 10})})

    def test_what_another_item_gives(self):
        """Числа целей, за ними — второе умение, more — умения нового предмета: из чар герой берёт сильнейшие, приспешники дерутся рядом, кроме тех,
        чей урон — доли процента."""
        model, _d = self.best(self.spell('main', 1000, source='Item:1:Ashen Staff'), self.spell('far', 200))
        out = lambda *dps: [pobcount.Out(got(TotalDPS=x) if x else None) for x in dps]                      # noqa: E731
        bones = lambda dps: skill('bones', dict(got(), minion=got(TotalDPS=dps)['hero'], count=2), SumTest.SKELETON)         # noqa: E731
        for outs, more, want in (((1000,), (), 1000), ((0, 200), (), 200), ((0, 200), (self.spell('new', 500), self.spell('new-2', 300)), 500),
                                 ((900, 200), (self.spell('new', 500),), 900), ((0, 200), (bones(150),), 500), ((1000,), (bones(4),), 1000)):
            self.assertEqual(model.value(out(*outs), list(more)), want, (outs, len(more)))


class ImpaleTest(unittest.TestCase):
    """Проколы: их накладывают, потом выбивают ударами. Нож запасает 30% физического урона удара — 30 из 100."""
    RULE = pobcount.Rules(RULES).impale

    def impale(self, hit, knife, shade=False, **traits):
        traits = dict({pobcount.Impale.TIMES: 1}, **traits)
        mine = pobcount.Impale(self.RULE, pobcount.Blow(), 1, skill('knife', knife, traits=traits), (0,), shade)
        return mine, [pobcount.Out(hit), pobcount.Out(knife)]

    def knife(self, use=0.5, hit=100, **more):
        return got(**dict({'PhysicalStoredCombinedAvg': hit, 'ProjectileCount': 5, 'CastRate': 1 / use}, **more))

    def test_a_cycle_by_hand(self):
        """Пять проколов за полсекунды, выбиты за 2,5 с: каждый удар сильнее на 30 до защиты цели, то есть на 24. 124 × 5 за 3 с вместо
        200 в секунду."""
        rule, outs = self.impale(blow(2, 100), self.knife())
        self.assertAlmostEqual(rule.value(outs), 124 * 5 / 3.0)
        self.assertAlmostEqual(rule.plan(outs)[0][2], 3.0)

    def test_a_slow_knife_is_left_out(self):
        """На накладывание уходит секунда — без проколов выходит больше: герой бьёт без них."""
        rule, outs = self.impale(blow(2, 100), self.knife(use=1.0))
        self.assertAlmostEqual(rule.value(outs), 200)

    def test_only_from_stealth(self):
        """Нож из скрытности ждёт её перезарядки (8 с): секунда на неё и на нож, 2,5 с ударов с проколами (по 100 + 96), остальные 4,5 с —
        без них."""
        rule, outs = self.impale(blow(2, 100), self.knife(hit=400, beside_Cooldown=8), shade=True)
        one = next(x for x in rule.plan(outs) if x[1] == 5)
        self.assertAlmostEqual(one[0], (196 * 5 + 200 * 4.5) / 8)

    def test_a_poisoned_target(self):
        """Из отравленной цели прокол вырывается вспышкой (20% запаса: 4,8), а раны усиливают яд: 5 проколов за 3 с — 13,3 раны по 2%.
        Яд сильнее и оттого, что в ударе больше урона."""
        rule, outs = self.impale(blow(2, 100, 25, 2), self.knife())
        poison = 100 * (1 + 0.02 * 8 * 5 / 3.0) * 1.3
        self.assertAlmostEqual(rule.plan(outs)[0][0], ((100 + 24 + 4.8) * 2 + poison) * 2.5 / 3)

    def test_who_throws_and_who_takes(self):
        """Прокол извлекает удар оружием, что сам его не наносит и кому это не запрещено."""
        T = pobcount.Impale
        takes = lambda types=('Attack',), **traits: T.takes(skill('x', got(), types, traits=traits))      # noqa: E731
        self.assertEqual([takes(), takes(('Spell',)), takes(**{T.TIMES: 1}), takes(**{T.CANNOT[0]: 1})], [True, False, False, False])
        shroud = skill('shade', got(Cooldown=8), id=self.RULE['stealth'][0])
        knife = skill('knife', self.knife(), id='EtherealKnivesPlayer', part=2, traits={T.TIMES: 1})
        self.assertEqual(T.knives(self.RULE, [knife]), [])                      # из скрытности, а её взять негде
        self.assertEqual(T.knives(self.RULE, [knife, shroud]), [(knife, shroud)])
        self.assertEqual(T.knives(self.RULE, [dict(knife, part=1)]), [(dict(knife, part=1), None)])


class RulesTest(unittest.TestCase):
    """Правила — данные: файла нет или он испорчен, и счёт не берёт ни одного героя."""

    def test_the_file(self):
        rules = pobcount.Rules(RULES)
        self.assertEqual(rules.heroes, KINDS)
        self.assertEqual(rules.config(65), {'enemyIsBoss': 'Boss', 'enemyLevel': 65, 'flameWallAddedDamage': True, 'multiplierMinionRage': 30})
        self.assertEqual((rules.config(0)['enemyLevel'], rules.config(120)['enemyLevel']), (1, 100))
        self.assertTrue(rules.combos and rules.impale and rules.ambush and rules.charged and rules.lasting and rules.raw['lines'])

    def test_no_file(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(pobcount.i18n, 'say'):
            broken = Path(tmp) / 'x.json'
            broken.write_text('{', encoding='utf-8')
            for path in (None, broken, Path(tmp) / 'none.json'):
                rules = pobcount.Rules(path)
                self.assertEqual((rules.heroes, rules.combos, rules.impale, rules.charged, rules.lasting), (frozenset(), [], None, frozenset(), []))
                self.assertEqual(pobhost.own_lines(str(path or '')), [])

    @unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
    def test_a_busy_file(self):
        """Файл правил держит другая программа: это не «правил нет» — его дочитает цикл программы, а счёт без своих строк не начнёт."""
        self.addCleanup(datafile._waits.clear)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(pobcount.i18n, 'say'), mock.patch.object(datafile, 'sleep', lambda s: time.sleep(0.001)):
            path = Path(shutil.copyfile(RULES, Path(tmp) / 'rules.json'))
            with held(path):
                self.assertEqual(pobcount.Rules(path).heroes, frozenset())
                self.assertTrue(datafile.waits(path))
                with self.assertRaises(PermissionError):
                    pobhost.own_lines(str(path))
            freed = len(datafile.freed)
            with mock.patch.object(datafile, 'clock', lambda: time.monotonic() + 60):
                datafile.again()
            self.assertEqual(datafile.freed[freed:], [str(path)])
            self.assertEqual(pobcount.Rules(path).heroes, KINDS)
            self.assertTrue(pobhost.own_lines(str(path)))


class SpeechTest(unittest.TestCase):
    """Предметы игрока — английскими строками игры, на каком бы языке ни был клиент."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(ROOT / 'catalog' / 'data')
        if not cls.cat or 'ja' not in cls.cat['lang']:
            raise unittest.SkipTest('в каталоге нет языков клиента')
        itemcopy.use_catalog(cls.cat)

    @classmethod
    def tearDownClass(cls):
        itemcopy.use_catalog(None)

    MODS = [('prefix', 'attack_minimum_added_physical_damage attack_maximum_added_physical_damage', ('8', '14')),
            ('suffix', 'attack_speed_+%', ('10',)), ('suffix', 'critical_strike_chance_+%', ('34',))]

    def gloves(self, lang):
        """Редкие перчатки копией клиента на языке lang."""
        pack, c = self.cat['lang'][lang], self.cat['lang'][lang]['copy']
        out = ['%s: %s' % (c['class'], next(w for w, cid in pack['classes'].items() if cid == 'Gloves')),
               '%s: %s' % (c['rarity'], next(w for w, k in c['rarities'].items() if k == 'rare')), 'Name', pack['bases']['Spiral Wraps'],
               '--------', '%s: %d' % (c['ilvl'], 60), '--------']
        for side, key, nums in self.MODS:
            out.append('{ %s }' % c[side].replace('{0}', 'X'))
            line = pack['stats'][key]
            line = line[0] if isinstance(line, list) else line
            for n in nums:
                line = line.replace('#', n, 1)
            out.append(line)
        return itemcopy.identify(self.cat, itemcopy.parse('\n'.join(out)))

    def test_every_client_language(self):
        said = {lang: pobcount.Speech(self.cat).item(self.gloves(lang)) for lang in self.cat['lang']}
        self.assertEqual(said['en']['lines'], ['Adds 8 to 14 Physical Damage to Attacks', '10% increased Attack Speed', '34% increased Critical Hit Chance'])
        self.assertEqual((said['en']['base'], said['en']['rarity'], said['en']['ilvl']), ('Spiral Wraps', 'rare', 60))
        self.assertGreater(len(said), 9)
        for lang, one in said.items():
            self.assertEqual(one, said['en'], lang)

    def test_a_skill_of_the_item(self):
        """Умение, что даёт предмет, — его id и уровнем; обычный удар щита (без уровня) счёт знает по базе."""
        item = dict(self.gloves('ru'), grants=[{'skill': 'Skeletal Warrior', 'title': 'Приспешник скелет-воин (Skeletal Warrior)', 'level': 14},
                                               {'skill': 'Raise Shield', 'title': 'Поднять щит (Raise Shield)', 'level': None}])
        said = pobcount.Speech(self.cat).item(item)
        self.assertEqual(said.pop('gives'), [['SummonSkeletalWarriorsPlayer', 14]])
        self.assertEqual(said, pobcount.Speech(self.cat).item(self.gloves('en')))
        self.assertTrue(pobhost.item_text(dict(said, gives=[['Some_Skill', 3]])).split('Implicits: 1\n')[1].startswith('Runbook: grants Some_Skill 3\n'))

    def test_the_numbers_of_the_roll(self):
        """Строка копии с пределами броска «34(30-34)%» — одним числом; строка базы, руны и зачарования — отдельно от аффиксов."""
        text = tc.item_text('Кольца', 'Редкий', 'Проба', 'Рубиновое кольцо', ilvl=60, extra=[['{ Собственное свойство — Огонь }', '+25(20-30)% к сопротивлению огню']],
                            mods=[tc.mod_text(self.cat, 'CriticalStrikeChance5', 34)])
        got_ = pobcount.Speech(self.cat).item(itemcopy.identify(self.cat, itemcopy.parse(text)))
        self.assertEqual((got_['fixed'], got_['lines']), ([['implicit', '+25% to Fire Resistance']], ['34% increased Critical Hit Chance']))

    def test_damage_that_minions_take(self):
        """Руна в броне, с которой приспешники получают урон иначе, — не об уроне, который они наносят: такой строки счёт не видит, а соседние
        видит. Та же руна в оружии («… Gain 10% of their Physical Damage as Extra Lightning Damage») — видит."""
        rune = lambda *lines: dict(self.gloves('en'), mods=[{'kind': 'rune', 'fam': None, 'lines': [x], 'shapes': [x], 'values': [[10.0]]} for x in lines])     # noqa: E731
        take, gain = 'Minions take 10% of Physical Damage as Lightning Damage', 'Minions Gain 10% of their Physical Damage as Extra Lightning Damage'
        said = pobcount.Speech(self.cat).item(rune(take, gain, '+18% to Fire Resistance'))
        self.assertEqual(said['fixed'], [['rune', gain], ['rune', '+18% to Fire Resistance']])
        texts = {t for a in self.cat['augments'].values() for on in (a.get('on') or {}).values() for t in on.get('text') or ()}
        self.assertEqual({t for t in texts if pobcount.RE_TAKEN.match(t)}, {take})          # среди вставок игры такая строка одна

    def test_an_anointed_amulet(self):
        """Узел, что дало зачарование амулета, — у самого героя: предмет его не меняет, на новом игрок зачарует тот же."""
        line = self.cat['lang']['ru']['anoint']['line'].replace('{0}', 'Проба')
        item = itemcopy.identify(self.cat, itemcopy.parse(tc.item_text('Амулеты', 'Редкий', 'Проба', 'Лунный амулет', ilvl=60, extra=[['%s (enchant)' % line]],
                                                                       mods=[tc.mod_text(self.cat, 'CriticalStrikeChance5', 34)])))
        for m in item['mods']:
            if line in m['lines']:
                m['kind'] = 'enchant'
        self.assertNotIn('Проба', json.dumps(pobcount.Speech(self.cat).item(item), ensure_ascii=False))

    def test_a_unique_by_its_name(self):
        """Часть уникальных предметов счёт узнаёт по имени — имя идёт английским с любого клиента."""
        speech = pobcount.Speech(self.cat)
        own = next(w for w, en in self.cat['lang']['ru']['uniques'].items() if en == "Meginord's Girdle")
        self.assertEqual([speech.item({'rarity': r, 'name': own, 'base_en': 'Rawhide Belt', 'lang': 'ru', 'mods': []}).get('name')
                          for r in ('unique', 'rare')], ["Meginord's Girdle", None])

    def test_rewards_of_the_campaign(self):
        """Награда кампании — строкой игры: из лога (свойства и число) и закрытая рукой (стат плана и число)."""
        speech = pobcount.Speech(self.cat)
        events = [{'type': 'reward', 'keys': ['base_maximum_life'], 'text': '+20 к максимуму здоровья'}, {'type': 'level', 'level': 5},
                  {'type': 'reward', 'keys': [], 'text': 'Книга умений'}]
        self.assertEqual(speech.gifts(events), ['+20 to maximum Life'])
        self.assertEqual(speech.gifts([], {'life': 15}), ['+15 to maximum Life'])

    def test_a_gem_inside_a_meta_skill(self):
        """Уровень камня в гнезде мета-умения — слово игрока, а не сказал — тот, с какого камень огранивают."""
        view = {'holders': [{'base': {'have': {'id': 'meta'}}, 'parts': [{'have': {'id': 'curse', 'title': 'Удар гадюки (Viper Strike)'}}]}]}
        plan = {'goals': [{'id': 'curse', 'skillGem': 7}, {'id': 'meta'}]}
        self.assertEqual([pobcount.inner_gems(self.cat, view, plan, x) for x in (None, {'curse': 12})],
                         [{'meta': {'SkillGemViperStrike': 7}}, {'meta': {'SkillGemViperStrike': 12}}])
        self.assertEqual(pobcount.inner_gems(self.cat, view, {'goals': [{'id': 'curse'}]}, None), {})        # обычный камень поддержки

    def test_the_hero(self):
        """Герой для счёта: только те вещи, что прежний счёт видит (rows), камень — с его умениями игры, умение вещи — не своё."""
        hin = {'heroLevel': 31, 'nodes': ['a', 'b'], 'rows': {'gloves/': 1}, 'gear': {'attack_speed_+%': 10},
               'skills': [{'goal': 'g', 'gem': 'SkillGemViperStrike', 'how': 'gem', 'levels': {'own': 9}, 'supports': ['SupportGemSwiftAffliction']},
                          {'goal': None, 'gem': 'SkillGemShroud', 'how': 'item', 'level': 3},
                          {'goal': 'b', 'gem': 'SkillGemSummonBeast', 'how': 'gem', 'level': 1, 'levels': {'own': None, 'plan': 7}, 'monster': 'Diretusk Boar',
                           'count': 2}]}
        worn = {k: {'item': self.gloves('ru')} for k in ('gloves/', 'belt/')}
        got_ = pobcount.describe(self.cat, hin, worn, {'class': 'Shadow', 'ascendancy': 'Shadow1'}, {'x': 'dex', 'y': '?'}, ['b'], main='SkillGemViperStrike',
                                 inner={'g': {'SupportGemSwiftAffliction': 4}})
        self.assertEqual((got_['level'], got_['class'], got_['nodes'], got_['anoint'], got_['attrs'], sorted(got_['items']), got_['main']),
                         (31, 'Shadow', ['a'], ['b'], {'x': 'dexterity'}, ['gloves/'], 0))
        self.assertEqual([(s['level'], s['own'], [(x['gem'], x['level'], x['ids']) for x in s['supports']]) for s in got_['skills']],
                         [(9, True, [('SupportGemSwiftAffliction', 4, ['SupportSwiftAfflictionPlayer'])]), (3, False, []), (7, True, [])])
        self.assertEqual([(s.get('monster'), s['count']) for s in got_['skills']], [(None, 1), (None, 1), ('Diretusk Boar', 2)])
        self.assertIsNone(pobcount.describe(self.cat, hin, worn, {}))           # класса героя не сказал и лог

    def test_the_monster_of_the_hero(self):
        """С монстром, которого связал герой, идут его числа из таблиц игры: у призрака — любого вида, у спутника — только зверя."""
        data = herodamage.load_cat(self.cat)
        boar, zealot, gems = 'Diretusk Boar', 'Powered Zealot', ('SkillGemSummonSpectre', 'SkillGemSummonBeast', 'SkillGemSoulCrystal')
        hin = {'skills': [{'gem': gem, 'how': 'gem', 'monster': name} for gem in gems for name in (boar, zealot, 'No Such Monster')]}
        seen = lambda: [s['bound'] for s in pobcount.describe(self.cat, hin, {}, {'class': 'Shadow'})['skills']]            # noqa: E731
        beast, ghost = data['beasts'][boar], data['spectres'][zealot]
        self.assertEqual((beast['name'], ghost['name']), (boar, zealot))
        self.assertEqual(seen(), [beast, ghost, None] + [beast, None, None] * 2)
        with mock.patch.dict(data, spectres={boar: ghost}):         # одним именем зовут и зверя, и монстра другого вида
            self.assertEqual(seen(), [ghost, None, None] + [beast, None, None] * 2)
        with mock.patch.dict(data):                                 # каталог прежней версии игры
            del data['beasts'], data['spectres']
            self.assertEqual(seen(), [None] * 9)


class FilesTest(unittest.TestCase):
    """Файлы счёта: с чужими суммами он не запускается."""

    def test_sums(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertTrue(pobcount.files(home))                               # ничего нет
            (home / pobcount.CORE).write_bytes(b'core')
            import hashlib
            (home / pobcount.SUMS).write_text('%s  %s\n' % (hashlib.sha256(b'core').hexdigest(), pobcount.CORE), encoding='utf-8')
            self.assertEqual(pobcount.files(home), '')
            (home / pobcount.CORE).write_bytes(b'cope')
            self.assertIn('other content', pobcount.files(home))
            for damaged in ('', '0123\n', '%s\n' % ('0' * 64)):
                (home / pobcount.SUMS).write_text(damaged, encoding='utf-8')
                self.assertTrue(pobcount.files(home))

    @unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')
    def test_a_busy_file(self):
        """Сразу после обновления файл держит антивирус: счёт из-за этого не отключается, попытка не тратится — он спросит снова."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(datafile, 'sleep', lambda s: time.sleep(0.001)):
            home = Path(tmp)
            import hashlib
            (home / pobcount.CORE).write_bytes(b'core')
            (home / pobcount.SUMS).write_text('%s  %s\n' % (hashlib.sha256(b'core').hexdigest(), pobcount.CORE), encoding='utf-8')
            link = FakeLink(home)
            self.addCleanup(link.close)
            for name in (pobcount.CORE, pobcount.SUMS):
                with held(home / name), self.assertRaises(pobcount.Gone):
                    link.ask('ask')
                self.assertEqual((link.dead, link.tries, link.checked), (False, 0, None))
            self.assertEqual((link.ask('ask')['do'], link.tries), ('ask', 1))

    @unittest.skipUnless(FILES, NO_FILES)
    def test_the_files_of_the_program(self):
        self.assertEqual(pobcount.files(HOME), '')


# Чужой процесс вместо счёта: готов сразу, отвечает словом вопроса; die — падает, hang — молчит, sorry — не смог, over — сломался и кончается
CHILD = r'''
import json, os, sys, time
from multiprocessing.connection import PipeConnection
conn = PipeConnection(int(sys.argv[1]))
conn.send_bytes(b'{"ok": true}')
while True:
    q = json.loads(conn.recv_bytes().decode('utf-8'))
    if q['do'] == 'die': os._exit(3)
    if q['do'] == 'hang': time.sleep(60)
    got = {'ok': False, 'why': 'no', 'over': 'over' in q} if 'sorry' in q or 'over' in q else {'ok': True, 'got': q}
    conn.send_bytes(json.dumps(got).encode('utf-8'))
    if 'over' in q: break
'''


class FakeLink(pobcount.Link):
    def command(self, handle):
        return [sys.executable, '-c', CHILD, str(handle)]


class LinkTest(unittest.TestCase):
    """Разговор с процессом счёта: он падает, молчит и не понимает — программа от этого не ждёт и не падает."""

    def setUp(self):
        self.link = FakeLink('.')
        self.link.checked = ''
        self.addCleanup(self.link.close)

    def test_a_question_and_a_hero(self):
        """Вопрос о герое, которого у счёта нет, — сперва открыть этого: и после падения тоже."""
        self.assertEqual(self.link.ask('ask', hero=('h1', {'about': 1}), x=5), {'do': 'ask', 'x': 5})
        self.assertEqual(self.link.opened, 'h1')
        with self.assertRaises(pobcount.Gone):
            self.link.ask('die')
        self.assertIsNone(self.link.opened)
        self.assertEqual(self.link.ask('ask', hero=('h2', {'about': 2}))['do'], 'ask')
        self.assertEqual((self.link.opened, self.link.tries), ('h2', 2))

    def test_the_log_says_it_is_ready(self):
        """Журнал говорит раз, что счёт поднялся и какой он."""
        said = []
        self.link.say = said.append
        with tempfile.TemporaryDirectory() as tmp:
            self.link.home = Path(tmp)
            (self.link.home / pobcount.SUMS).write_text('0123456789abcdef  %s\n' % pobcount.CORE, encoding='utf-8')
            self.link.ask('ask')
            self.link.ask('ask')
        self.assertRegex('\n'.join(said), r'\Adamage count: ready in [\d.]+ s, 01234567\Z')

    def test_who_is_started(self):
        """Счёт программа запускает собой: установленная — своим exe, исходники — своим Питоном."""
        link = pobcount.Link('pob', rules='r.json')
        self.assertEqual(link.command(7)[4:], [os.path.join(HERE, 'pobhost.py'), '--damage-count', '7', 'pob', 'r.json'])
        with mock.patch.object(sys, 'frozen', True, create=True):
            self.assertEqual(link.command(7), [sys.executable, '--damage-count', '7', 'pob', 'r.json'])

    def test_no_answer_in_time(self):
        with mock.patch.object(pobcount, 'ANSWER', 0.2):
            started = time.monotonic()
            with self.assertRaises(pobcount.Gone):
                self.link.ask('hang')
        self.assertIsNone(self.link.proc)                   # зависший не остаётся
        self.assertLess(time.monotonic() - started, 30)

    def test_a_long_question_may_take_longer(self):
        """На медленной машине 64 варианта считаются долго: это ещё не «завис»."""
        self.link.ask('ask')
        waits, read = [], self.link._read
        with mock.patch.object(self.link, '_read', lambda wait: waits.append(wait) or read(wait)):
            self.link.ask('ask', variants=[])
            self.link.ask('ask', variants=[{}] * 64)
        self.assertEqual(waits, [pobcount.ANSWER, pobcount.ANSWER + 64 * pobcount.EACH])

    def test_it_could_not(self):
        """Не смог открыть героя или посчитать вещи — это ответ, а не падение: процесс тот же."""
        for what in ('hero', 'ask'):
            with self.assertRaises(pobcount.Refused):
                self.link.ask(what, sorry=True)
        self.assertEqual((self.link.ask('ask')['do'], self.link.tries), ('ask', 1))

    def test_it_is_broken(self):
        """Не смог того, что обязан (прочесть строки, открыть героя, которого уже открывал), или сам говорит, что сломался, — счёта нет."""
        for what, hero, more in (('read', None, {'sorry': True}), ('scan', None, {'sorry': True}), ('ask', None, {'over': True}), ('ask', ('h', {'sorry': True}), {})):
            self.link.tries = 0
            self.link.ask('ask')
            with self.assertRaises(pobcount.Gone, msg=what):
                self.link.ask(what, hero=hero, **more)
            self.assertIsNone(self.link.proc)

    def test_who_raises_it(self):
        """Процесс поднимает поток счёта: окно держит общий замок и запуска не ждёт."""
        self.link.starter = -1
        with self.assertRaises(pobcount.Gone):
            self.link.ask('ask')
        self.assertEqual((self.link.proc, self.link.tries), (None, 0))
        self.link.starter = threading.get_ident()
        self.link.ask('ask')
        self.link.starter = -1
        self.assertEqual((self.link.ask('ask')['do'], self.link.tries), ('ask', 1))         # уже поднят — отвечает любому

    def test_it_is_not_raised_forever(self):
        for _ in range(pobcount.TRIES):
            with self.assertRaises(pobcount.Gone):
                self.link.ask('die')
        with self.assertRaises(pobcount.Gone):
            self.link.ask('ask')
        self.assertEqual(self.link.tries, pobcount.TRIES)

    def test_other_files(self):
        self.link.checked = 'core.zip: other content'
        with self.assertRaises(pobcount.Gone):
            self.link.ask('ask')
        self.assertEqual((self.link.dead, self.link.tries), (True, 0))

    def test_a_late_background_question(self):
        """Фоновый вопрос о прежнем герое нынешнего не закрывает; фоновым он приходит и к счёту: игре тот уступает."""
        self.link.ask('ask', hero=('new', {}))
        self.link.newest = 'new'
        with pobcount.quiet():
            self.assertTrue(self.link.ask('ask', hero=('new', {}))['calm'])
            with self.assertRaises(pobcount.Old):
                self.link.ask('ask', hero=('old', {}))
        self.assertEqual(self.link.opened, 'new')

    def test_an_opening_nobody_waits_for(self):
        """Пока герой открывался, программе понадобился другой: этого бросают на первом же вопросе."""
        with pobcount.quiet('open'):
            self.link.newest = 'new'
            self.assertNotIn('calm', self.link.ask('hero', sign='new'))         # открывает в полную силу: его ждут
            self.link.ask('ask', hero=('new', {}))
            self.link.newest = 'other'
            for what, more in (('ask', {'hero': ('new', {})}), ('hero', {'sign': 'new'})):
                with self.assertRaises(pobcount.Old):
                    self.link.ask(what, **more)
            self.assertEqual(self.link.ask('hero', sign='other')['do'], 'hero')

    def test_who_goes_first(self):
        """Очередь к счёту: фоновый поток пропускает всех, кому ответ нужен сейчас; внутри своей очереди не ждут."""
        order = []

        def background():
            with pobcount.quiet(), self.link.turn():
                order.append('фон')
        self.link.waiting.add(-1)           # кто-то ждёт ответа сейчас
        late = threading.Thread(target=background, daemon=True)
        late.start()
        with self.link.turn(), self.link.turn():
            order.append('окно')
        self.link.waiting.discard(-1)
        late.join(20)
        self.assertEqual((order, self.link.waiting, self.link.owner), (['окно', 'фон'], set(), None))


class KeeperTest(unittest.TestCase):
    """Кто держит счёт: программа его не ждёт, а о неудаче журнал говорит раз."""

    def setUp(self):
        self.ready, self.said, self.gate = threading.Event(), [], threading.Event()
        self.gate.set()
        self.keeper = pobcount.Keeper('.', pobcount.Rules(RULES), self.ready.set, self.said.append)
        self.addCleanup(self.keeper.close)
        self.fails, self.forgotten = [], []
        case = self

        class Fake:
            def __init__(self, link, rules, hero, cat, speech, codes, live):
                case.gate.wait(20)
                if link.newest != pobcount.sign([hero, rules.raw]):         # следующий вопрос счёту о нём был бы уже ненужным (Link.ask)
                    raise pobcount.Old('another hero')
                if case.fails:
                    raise case.fails.pop(0)
                self.hero, self._ways, self.near = hero, {'a': 1, 'b': 0, 'c': 0}, {'c'}

            def forget(self):
                case.forgotten.append(self.hero['n'])
        for what in (mock.patch.object(pobcount, 'Count', Fake), mock.patch.object(pobcount, 'Speech', lambda cat: types.SimpleNamespace(cat=cat))):
            what.start()
            self.addCleanup(what.stop)

    def got(self, hero, wait=True):
        """Ответ о герое — первый и когда счёт готов."""
        self.ready.clear()
        first = self.keeper.get({}, hero)
        if wait and first is None:
            self.assertTrue(self.ready.wait(20))
            return self.keeper.get({}, hero)
        return first

    def test_the_first_answer_waits(self):
        self.gate.clear()
        self.assertIsNone(self.got({'n': 1}, wait=False))
        self.assertIsNone(self.keeper.get({}, {'n': 1}))
        self.ready.clear()
        self.gate.set()
        self.assertTrue(self.ready.wait(20))
        self.assertEqual(self.keeper.get({}, {'n': 1}).hero, {'n': 1})
        self.assertEqual(set(self.keeper.live), {'a', 'c'})
        self.assertIs(self.keeper.get({}, None), False)

    def test_whom_the_fights_are_told_to(self):
        """Время боёв — не новый герой: зовут fought, а не ready — страница «Крафт» из-за него не начинает сначала. Нет fought — ready."""
        self.assertEqual(self.keeper.fought, self.keeper.ready)
        hero, told = self.got({'n': 1}), threading.Event()
        hero.sign, hero.meet, self.keeper.fought = 's', lambda asks: iter(()), told.set
        self.ready.clear()
        self.keeper.fights(hero, ['бой'])
        self.assertTrue(told.wait(20))
        self.assertFalse(self.ready.is_set())

    def test_the_newest_answer(self):
        """newest — ответ о герое, о котором спросили последним: ещё открывается — None, пропал счёт — тоже."""
        hero = self.got({'n': 1})
        self.assertIs(self.keeper.newest(), hero)
        self.gate.clear()
        self.assertIsNone(self.got({'n': 2}, wait=False))
        self.assertIsNone(self.keeper.newest())
        self.ready.clear()
        self.gate.set()
        self.assertTrue(self.ready.wait(20))
        self.assertEqual(self.keeper.newest().hero, {'n': 2})
        self.keeper.link.dead = True
        self.assertIsNone(self.keeper.newest())
        self.keeper.link.dead = False
        self.keeper.lost()
        self.assertIsNone(self.keeper.newest())

    def test_what_the_damage_is_made_of(self):
        """О строках предмета, что в окне, спрашивают фоном — раньше боёв и таблиц; ответил — зовут того, кто спросил."""
        hero, done, order = self.got({'n': 1}), threading.Event(), []
        hero.many = lambda asks: order.append((asks, getattr(pobcount._QUIET, 'on', False)))
        hero.sign, hero.meet = 's', lambda asks: iter(order.append(('бои', asks)) or ())
        self.keeper.part = (hero, ['строка', 'другая'], lambda: order.append('готово'))      # оба дела — к одному пробуждению
        self.ready.clear()
        self.keeper.fights(hero, ['бой'])
        self.assertTrue(self.ready.wait(20))
        # по одной: окну, которому нужен свой ответ, ждать не дольше одного вопроса
        self.assertEqual(order, [(['строка'], 'soon'), (['другая'], 'soon'), 'готово', ('бои', ['бой'])])
        self.keeper.tell(hero, ['ещё'], done.set)
        self.assertTrue(done.wait(20))
        hero.many = mock.Mock(side_effect=pobcount.Old('another hero'))            # герой сменился — о своём окно спросит само
        self.keeper.tell(hero, ['ещё'], self.fail)
        self.assertEqual(self.got({'n': 2}).hero, {'n': 2})

    def test_a_long_wait(self):
        """Дольше WAIT окно не ждёт: отвечает без счёта, а о том, что пора, слышит раз."""
        self.gate.clear()
        self.got({'n': 1}, wait=False)
        self.assertFalse(self.keeper.late())
        with mock.patch.object(pobcount, 'WAIT', 0.0):
            self.assertIs(self.keeper.get({}, {'n': 1}), False)
            self.assertEqual([self.keeper.late(), self.keeper.late()], [True, False])
        self.gate.set()

    def test_a_hero_it_cannot_count(self):
        self.fails = [ValueError('no skill deals damage')]
        self.assertIs(self.got({'n': 1}), False)
        self.fails = [ValueError('no skill deals damage')]
        self.assertIs(self.got({'n': 2}), False)
        self.assertEqual(self.said, ['damage count: ValueError: no skill deals damage'])
        self.fails = [pobcount.Unmeasured('no skill of the hero deals damage')]         # это не сбой: слов об ошибке в журнале нет
        self.assertIs(self.got({'n': 3}), False)
        self.assertEqual(self.said[1:], ['damage count: no skill of the hero deals damage'])
        self.fails = [pobcount.Unmeasured('a minion of the hero is not known to it', [2])]      # из-за чьего приспешника — помнит о каждом герое
        self.assertIs(self.got({'n': 4}), False)
        self.assertEqual([self.keeper.without({'n': n}) for n in (1, 3, 4, 5)], [(), (), (2,), ()])
        self.keeper.use(self.keeper.rules)
        self.assertEqual(self.keeper.without({'n': 4}), ())

    def test_it_fell_and_was_raised(self):
        self.fails = [pobcount.Gone('fell')]
        self.assertEqual(self.got({'n': 1}).hero, {'n': 1})
        self.assertEqual(len(self.said), 1)

    def test_it_falls_every_time(self):
        self.keeper.link.tries = pobcount.TRIES
        self.fails = [pobcount.Gone('fell')] * 9
        self.assertIs(self.got({'n': 1}), False)
        self.assertTrue(self.keeper.link.dead)
        self.assertIs(self.got({'n': 2}), False)            # и ждать другого героя незачем

    def test_back_to_the_hero_before(self):
        """Вещь надели и тут же вернули: героя с ней больше никто не ждёт — его не открывают, а прежний отвечает сразу."""
        was = self.got({'n': 1})
        self.gate.clear()
        self.assertIsNone(self.got({'n': 2}, wait=False))
        self.assertIs(self.keeper.get({}, {'n': 1}), was)
        self.assertIsNone(self.keeper.want)
        self.gate.set()
        self.assertEqual(self.got({'n': 3}).hero, {'n': 3})
        self.assertEqual(([c.hero['n'] for c in self.keeper.done.values()], self.said), ([1, 3], []))
        self.assertEqual(self.got({'n': 2}).hero, {'n': 2})

    def test_it_is_gone_while_nobody_asks(self):
        """Счёт пропал на вопросе наперёд: героя открывают заново здесь, а не в ответе окна — и о неожиданной ошибке поток говорит, а живёт дальше."""
        was = self.got({'n': 1})
        for fail, again in ((pobcount.Gone('fell'), True), (pobcount.Old('another hero'), False), (AssertionError('no'), False)):
            self.ready.clear()
            now, over = self.keeper.get({}, {'n': 1}), threading.Event()

            def ahead(fail=fail, over=over):
                over.set()
                raise fail
            self.keeper.ahead(types.SimpleNamespace(ahead=ahead))
            self.assertTrue(over.wait(20))
            self.assertEqual(self.ready.wait(20 if again else 0.3), again, str(fail))
            new = self.got({'n': 1})
            self.assertEqual(new is now, not again, str(fail))
        self.assertIsNot(new, was)
        self.assertEqual(self.said, ['damage count: AssertionError: no'])
        self.assertTrue(self.keeper.thread.is_alive())

    def test_a_pause_before_the_next_try(self):
        """Причина бывает минутной: файлы держит антивирус. Каждая новая попытка — позже, а открыли — счёт неудач с начала."""
        waits = []
        self.fails = [pobcount.Gone('busy') for _ in range(pobcount.PAUSE + 2)]
        with mock.patch.object(pobcount.time, 'sleep', waits.append):
            self.assertEqual(self.got({'n': 1}).hero, {'n': 1})
        self.assertEqual(waits, list(range(1, pobcount.PAUSE + 1)) + [pobcount.PAUSE] * 2)
        self.assertEqual((self.keeper.fails, len(self.said)), (0, 1))

    def test_the_rules_are_read_at_last(self):
        """Файл правил дочитали: прежние ответы — по другим правилам."""
        was = self.got({'n': 1})
        self.keeper.use(pobcount.Rules(RULES))
        self.assertIsNot(self.got({'n': 1}), was)

    def test_a_copy_goes_before_the_tables(self):
        """О скопированной вещи счёт спрашивают раньше таблиц цен и посреди них; не вышло — таблицы идут дальше."""
        self.got({'n': 1})
        done, over = [], threading.Event()

        def warm(spots):
            for n in spots:
                yield
                done.append(n)
                if n == 1:
                    self.keeper.ahead(count, 'вещь')
            over.set()

        def ahead(what):
            done.append(what)
            raise pobcount.Old('another hero')
        count = types.SimpleNamespace(warm=warm, ahead=ahead)
        self.keeper.warm(count, [1, 2, 3])
        self.assertTrue(over.wait(20))
        self.assertEqual((done, self.said), ([1, 'вещь', 2, 3], []))

    def test_the_last_heroes_are_kept(self):
        for n in range(pobcount.KEPT + 2):
            self.got({'n': n})
        self.assertEqual([c.hero['n'] for c in self.keeper.done.values()], list(range(2, pobcount.KEPT + 2)))
        self.assertEqual(self.forgotten, [0, 1])
        self.keeper.lost()
        self.assertEqual(self.keeper.done, collections.OrderedDict())
        self.assertEqual(self.forgotten, list(range(pobcount.KEPT + 2)))
        self.fails = [pobcount.Unmeasured('no', [n]) for n in range(pobcount.KEPT + 2)]
        for n in range(pobcount.KEPT + 2):
            self.got({'n': n})
        self.assertEqual(sorted(self.keeper.refused.values()), [(n,) for n in range(2, pobcount.KEPT + 2)])      # причин — столько же
        self.keeper.lost()
        self.assertEqual(self.keeper.refused, {})


HERO = {'level': 65, 'class': 'Shadow', 'ascendancy': '', 'nodes': [], 'anoint': [], 'attrs': {}, 'lines': [], 'main': 0, 'gear': {},
        'config': {'enemyIsBoss': 'Boss', 'enemyLevel': 65},
        'items': {'weapon/': {'rarity': 'rare', 'base': 'Simple Dagger', 'fixed': [], 'lines': ['Adds 20 to 40 Physical Damage']},
                  'gloves/': {'rarity': 'rare', 'base': 'Spiral Wraps', 'fixed': [], 'lines': ['Adds 8 to 14 Physical Damage to Attacks']}},
        'skills': [{'gem': 'SkillGemViperStrike', 'ids': ['ViperStrikePlayer'], 'level': 9, 'count': 1, 'own': True,
                    'supports': [{'gem': 'SupportGemSwiftAffliction', 'ids': ['SupportSwiftAfflictionPlayer'], 'level': 1}]}]}


@unittest.skipUnless(FILES, NO_FILES)
class HostTest(unittest.TestCase):
    """Сам счёт — в процессе проверки: что ему можно, как он понимает героя и чужие строки."""

    @classmethod
    def setUpClass(cls):
        cls.host = pobhost.Host(str(HOME), str(HOME / pobcount.CORE), pobhost.own_lines(str(RULES)))

    @classmethod
    def tearDownClass(cls):
        del cls.host

    def lua(self, code):
        return self.host.lua.run('return tostring(%s)' % code)

    def open(self, **more):
        """Открыть героя; ответ счёта и вопрос о его умении."""
        hero = dict(HERO, **more)
        got_ = self.host.hero({'about': hero, 'fields': pobcount.FIELDS, 'stats': pobcount.STATS, 'traits': [*pobcount.Impale.TRAITS, pobcount.MUTE]})
        aim = next(s['aim'] for s in got_['skills'] if s['id'] == 'ViperStrikePlayer')
        ask = lambda *variants: [pobcount.Out(x['got'][0]).total for x in                                          # noqa: E731
                                 self.host.ask({'aims': [(aim, ())], 'fields': pobcount.FIELDS, 'variants': list(variants)})]
        return got_, ask

    def test_the_fence(self):
        """Читать — только свой архив; писать, запускать, ходить в память и библиотеки Windows — нечем."""
        for code in ('io.popen', 'os.execute', 'os.remove', 'os.rename', 'os.exit', 'os.getenv("PATH")', 'package.loadlib', 'io.write', 'debug.getregistry',
                     'io.open("C:/Windows/win.ini")', 'io.open("../../planner/server.py")', 'io.open("x.txt", "w")', '__read', '__utf8'):
            self.assertEqual(self.lua('(%s)' % code), 'nil', code)
        for name in ('ffi', 'lcurl.safe', 'socket', 'string.buffer', 'jit.util'):
            self.assertEqual(self.lua('(function() local _, got = pcall(require, "%s"); return type(got) == "table" end)()' % name), 'false', name)
        self.assertEqual(self.lua('io.open("GameVersions.lua") ~= nil'), 'true')

    def test_questions_in_a_row_do_not_pile_up_garbage(self):
        """Вопросы подряд пауз не оставляют, а уборка их ждала: у чародея, чей вариант даёт десять мегабайт мусора, счёт дорастал до 20 ГБ. Теперь
        перед фоновым вопросом он убирает шагами, и мусора не больше двух SPARE; вопрос окна уборки не ждёт, пока его не стало MOST; что счёт
        держит на самом деле, от этого не меняется."""
        host, heap = self.host, lambda: float(self.lua('__collect("count")')) / 1024
        # мегабайт десять мусора на вопрос — вместо самого счёта
        litter = lambda *_a: host.lua.run('for _ = 1, 30 do local t = {} for k = 1, 4000 do t[k] = {k} end end')        # noqa: E731

        class Conn:
            def __init__(self, calm):
                self.question = json.dumps({'do': 'ask', 'aims': [], 'fields': [], 'variants': [{}], 'calm': calm}).encode('utf-8')
                self.left, self.heaps = 90, []

            def poll(self, _wait=0):
                return True                     # следующий вопрос уже ждёт

            def recv_bytes(self):
                if not self.left:
                    raise EOFError
                self.left -= 1
                return self.question

            def send_bytes(self, got_):
                assert json.loads(got_)['ok'], got_
                self.heaps.append(heap())
        host.lua.run('__collect("collect")')
        live = heap()
        for calm in (True, False):
            conn = Conn(calm)
            with mock.patch.object(host.lua, 'call', litter), self.assertRaises(EOFError):
                pobhost.serve(conn, host)
            self.assertEqual(len(conn.heaps), 90)
            self.assertLess(max(conn.heaps), live + (2 * pobhost.SPARE if calm else pobhost.MOST) + 50, calm)
        host.lua.run('__collect("collect")')
        self.assertLess(abs(heap() - live), 5)

    def test_the_program_itself_counts(self):
        """desktop.py с первым параметром --damage-count — счёт, а не окно программы: так его запускает установленная."""
        link = pobcount.Link(HOME, rules=RULES)
        link.command = lambda handle: [sys.executable, '-B', '-X', 'utf8', os.path.join(HERE, 'desktop.py'), '--damage-count', str(handle), str(HOME), str(RULES)]
        self.addCleanup(link.close)
        self.assertEqual(link.ask('read', lines=['+10% to Fire Resistance', 'a line of nobody'])['lines'], [True, False])

    def test_the_code_of_the_program(self):
        """Код Lua программы — свой файл; в ошибке счёт называет его настоящую строку."""
        with open(os.path.join(HERE, 'pobhost.lua'), encoding='utf-8') as f:
            lines = f.read().split('\n')
        code = pobhost.blocks()
        self.assertEqual(list(code), ['FENCE', 'OWN', 'SPARE', 'ASK'])
        for name, text in code.items():
            rows = text.split('\n')
            n = next(i for i, row in enumerate(rows) if row)
            self.assertEqual((rows[n:-1], lines[n - 1]), (lines[n:len(rows) - 1], '--== ' + name))

    def test_own_lines(self):
        """Строки, которым программа учит счёт, он понимает; похожей на них — нет."""
        lines = [x['line'].replace('#', '12') for x in pobhost.own_lines(str(RULES)) if x.get('line')]
        self.assertEqual(self.host.read({'lines': lines + ['30% increased Damage with Ambushing Skills']})['lines'], [True] * (len(lines) + 1))
        self.assertEqual(self.host.read({'lines': ['12% increased Impale Magnitude on Sundays', 'Runbook: ImpalesOnTarget']})['lines'], [False, False])

    def test_a_wall_on_the_way_of_projectiles(self):
        """Огонь «Стены пламени (Flame Wall)» несут снаряды сквозь неё — и героя, и его союзников: ровно столько, сколько строка с теми же
        числами, и один раз. Кто бьёт в упор, тот не получает ничего."""
        gem = lambda key, sid: {'gem': 'SkillGem' + key, 'ids': [sid + 'Player'], 'level': 5, 'own': True, 'supports': []}      # noqa: E731
        bow = {'weapon/': {'rarity': 'normal', 'base': 'Crude Bow', 'fixed': [], 'lines': []}}

        def total(one, *more, plus=()):
            hero = dict(HERO, level=14, config=pobcount.Rules(RULES).config(14), items=bow, lines=['+200 to all Attributes'], skills=[one, *more])
            got_ = self.host.hero({'about': hero, 'fields': pobcount.FIELDS, 'stats': pobcount.STATS, 'traits': pobcount.Impale.TRAITS})
            self.assertEqual(got_['lost'], [])
            aim = next(s['aim'] for s in got_['skills'] if s['id'] == one['ids'][0])
            got_ = self.host.ask({'aims': [(aim, ())], 'fields': pobcount.FIELDS, 'variants': [{'plus': list(plus)}]})[0]
            self.assertIsNone(got_.get('lost'))
            return round(pobcount.Out(got_['got'][0]).total, 3)
        wall = gem('FlameWall', 'FlameWall')
        for one, line in ((gem('LightningArrow', 'LightningArrow'), 'Adds 5 to 7 Fire Damage to Attacks'),
                          (gem('SkeletalSniper', 'SummonSkeletalSnipers'), 'Allies in your Presence deal 5 to 7 added Attack Fire Damage')):
            self.assertEqual(total(one, wall), total(one, plus=[line]))
            self.assertGreater(total(one, wall), total(one))
        self.assertGreater(*(total(gem('SkeletalFrostMage', 'SummonSkeletalFrostMages'), *x) for x in ([wall], [])))
        bones = gem('SkeletalWarrior', 'SummonSkeletalWarriors')
        self.assertEqual(total(bones, wall), total(bones))

    def test_the_hero_is_understood(self):
        got_, ask = self.open()
        self.assertEqual((got_['lost'], got_['strange'], got_['unknown']), ([], {}, []))
        self.assertGreater(ask({})[0], 0)
        # чего счёт не знает, он называет, а не пропускает молча
        got_, _ask = self.open(nodes=['no_such_node'], skills=HERO['skills'] + [{'gem': 'SkillGemNoSuch', 'ids': [], 'level': 1}],
                               items=dict(HERO['items'], **{'belt/': {'rarity': 'magic', 'base': 'No Such Belt', 'lines': []},
                                                            'ring1/': {'rarity': 'magic', 'base': 'Ruby Ring', 'lines': ['Grants a Pony']}}))
        self.assertEqual((sorted(got_['lost']), got_['strange'], got_['unknown']),
                         ([['gem', 'SkillGemNoSuch'], ['node', 'no_such_node']], {'ring1/': ['Grants a Pony']}, ['belt/']))

    def test_what_an_item_gives(self):
        """Вещь меняется — урон меняется на неё, а вопрос героя не трогает: спросили снова — прежнее."""
        _got, ask = self.open()
        was, none, speed, same, back = ask({}, {'swap': {'gloves/': None}}, {'plus': ['10% increased Attack Speed']}, {'swap': {'gloves/': HERO['items']['gloves/']}}, {})
        self.assertGreater(was, none)
        self.assertGreater(speed, was)
        self.assertEqual((same, back), (was, was))
        self.assertIsNone(self.host.ask({'aims': [], 'fields': [], 'variants': [{'swap': {'gloves/': {'rarity': 'rare', 'base': 'No Such', 'lines': []}}}]})[0].get('got'))

    def test_poison_of_both_hands(self):
        """Два разных кинжала, и ядам на цели есть место: яд — от ударов обоих. Он ровно между ядом двух слабых и двух сильных, а поменять их руками —
        тот же. Одно число счёта (PoisonDPS) держит почти одну слабую руку."""
        knife = lambda n: {'rarity': 'rare', 'base': 'Simple Dagger', 'fixed': [], 'lines': ['Adds %d to %d Physical Damage' % (n, 2 * n)]}     # noqa: E731
        def poison(one, two):
            got_, _ask = self.open(items=dict(HERO['items'], **{'weapon/': knife(one), 'offhand/': knife(two)}),
                                   lines=['Targets can be affected by +9 of your Poisons at the same time'])
            return next(s for s in got_['skills'] if s['id'] == 'ViperStrikePlayer')['got']['hero'][pobcount.FIELDS.index('PoisonDPS')]
        weak, mixed, turned, strong = poison(10, 10), poison(40, 10), poison(10, 40), poison(40, 40)
        self.assertAlmostEqual(mixed / turned, 1.0, delta=0.05)
        self.assertAlmostEqual(mixed / ((weak + strong) / 2), 1.0, delta=0.15)

    def test_bases_of_one_name(self):
        """Одним названием игра зовёт разные базы («Runeforged Shortsword» — два меча с разным уроном): счёт берёт ту, чей номер у предмета, а
        без номера — первую."""
        cat = gamedata.load(ROOT / 'catalog' / 'data')
        speech, table = pobcount.Speech(cat), cat['bases']
        same = lambda rid: rid.lower().replace(pobhost.BASES.lower(), '')          # noqa: E731
        text = lambda b, **more: pobhost.item_text(dict({'rarity': 'rare', 'base': b['name'], 'lines': []}, **more))       # noqa: E731
        base = lambda said: self.lua('(function() local i = new("Item"); i = i:Item([==[%s]==]) or i; return i.base and i.base.id end)()' % said)     # noqa: E731
        mine = {same(rid): b for rid, b in table.items() if speech.number(b) and not rid.startswith('Metadata')      # запись с полным путём — из прежней игры
                and any(((weapondmg.white_of(b) or {}).get('dmg') or {}).get('phys') or ())}
        self.assertGreater(len(mine), 15)
        self.assertEqual({rid: same(base(text(b, **speech.number(b)))) for rid, b in mine.items()}, {rid: rid for rid in mine})
        self.assertLess(len({base(text(b)) for b in mine.values()}), len(mine))
        self.assertEqual(speech.number(next(b for b in table.values() if b['name'] == 'Simple Dagger')), {})

    def test_a_jewel_in_the_tree(self):
        """Самоцвет гнезда: снять и сменить вопросом — то же, что открыть героя без него и с другим. И когда он меняет узлы вокруг себя:
        вневременной даёт им свойства, исторический — сами узлы."""
        socket = 'jewel_slot1960'
        self.open()
        # гнездо, узлы в самом большом радиусе вокруг него и пути к ним от начала дерева
        near = self.lua('''(function()
            local spec, seen, out = build.spec, {}, {}
            local function add(node)
                for _, x in ipairs(node.path or {}) do if not seen[x.id] then seen[x.id] = true; out[#out + 1] = x.id end end
            end
            add(spec.nodes[%s])
            for id, n in pairs(spec.nodes[%s].nodesInRadius[4]) do if n.type == "Normal" or n.type == "Notable" then add(spec.nodes[id]) end end
            table.sort(out)
            return table.concat(out, " ") end)()''' % ((self.host.table['nodes'][socket],) * 2))
        radius = lambda grows, speed: {'rarity': 'rare', 'base': 'Time-Lost Emerald', 'radius': 'Small', 'lines': [                             # noqa: E731
            'Small Passive Skills in Radius also grant %d%% increased Attack Damage' % grows, 'Notable Passive Skills in Radius also grant %d%% increased Attack Speed' % speed]}
        jewels = [None, {'rarity': 'rare', 'base': 'Emerald', 'lines': ['12% increased Attack Speed']}, radius(3, 2), radius(20, 9),
                  {'rarity': 'unique', 'name': 'Undying Hate', 'base': 'Timeless Jewel', 'radius': 'Very Large',
                   'lines': ['Glorifying the defilement of 25039 souls in tribute to Amanamu', 'Passives in radius are Conquered by the Abyssals', 'Historic']}]
        hero = lambda one: {'nodes': near.split(), 'items': dict(HERO['items'], **({'jewels/' + socket: one} if one else {}))}       # noqa: E731
        want = [self.open(**hero(one))[1]({})[0] for one in jewels]
        self.assertEqual(len({round(x, 3) for x in want}), len(want), want)
        for one, was in zip(jewels, want):
            _got, ask = self.open(**hero(one))
            for x, y in zip(ask(*({'swap': {'jewels/' + socket: other}} for other in jewels), {}), want + [was]):
                self.assertAlmostEqual(x / y, 1.0, places=9)
        self.assertIsNone(self.host.ask({'aims': [], 'fields': [], 'variants': [{'swap': {'jewels/no_such_socket': None}}]})[0].get('got'))

    def test_a_failure_in_the_middle(self):
        """Сбой счёта на одном варианте — отказ ему одному: вещи героя вернулись на места."""
        _got, ask = self.open()
        was = ask({})[0]
        self.lua('(function() __item = build.itemsTab.slots["Ring 1"]; build.itemsTab.slots["Ring 1"] = setmetatable({}, {__index = function() error("no") end}); return 1 end)()')
        try:
            said = self.host.ask({'aims': [], 'fields': [], 'variants': [{'swap': {'gloves/': None, 'ring1/': None}}, {}]})
        finally:
            self.lua('(function() build.itemsTab.slots["Ring 1"] = __item; __item = nil; return 1 end)()')
        self.assertIn('no', said[0]['why'])
        self.assertNotIn('why', said[1])
        self.assertEqual(ask({})[0], was)

    def test_a_failure_inside_a_skill(self):
        """Сбой посреди счёта умения: какое умение и какая его часть выбраны у героя — прежние."""
        got, _ask = self.open()
        look = ('(function() local out = {}; for _, g in ipairs(build.skillsTab.socketGroupList) do out[#out + 1] = tostring(g.mainActiveSkill); '
                'for _, x in ipairs(g.gemList) do for k, v in pairs(x.statSet or {}) do out[#out + 1] = tostring(k) .. "=" .. tostring(v) end end end; '
                'return table.concat(out, " ") end)()')
        was = self.lua(look)
        self.lua('(function() local c = build.calcsTab.calcs; __perform = c.perform; c.perform = function() error("no") end; return 1 end)()')
        try:
            said = [self.host.ask({'aims': [[s['aim'], []]], 'fields': ['TotalDPS'], 'variants': [{}]})[0] for s in got['skills']]
        finally:
            self.lua('(function() build.calcsTab.calcs.perform = __perform; __perform = nil; return 1 end)()')
        self.assertTrue(all('no' in x['why'] for x in said))
        self.assertEqual(self.lua(look), was)

    def test_strange_words_stay_words(self):
        """Имя и строки чужого плана — только текст: ни разметкой, ни кодом, ни новой строкой предмета они не станут."""
        life = self.open()[0]['stats'][0]
        evil = ['</Item></Items><Items><Item id="1">', "]] os.exit() --[[", '{tags:life}+5000 to maximum Life\n+5000 to maximum Life', '"/><Skill enabled="true">', '\x00\x1f']
        item = {'rarity': 'rare', 'name': '+5000 to maximum Life\nUnique ID: 5', 'base': 'Ruby Ring', 'fixed': [['rune', evil[2]]], 'lines': evil}
        self.assertEqual(len(pobhost.item_text(item).split('\n')), 3 + 1 + 1 + len(evil))
        got_, _ask = self.open(items=dict(HERO['items'], **{'ring1/': item}), lines=evil, ascendancy=evil[0], config={'enemyIsBoss': evil[3], evil[0]: 1})
        self.assertEqual((got_['stats'][0], got_['unknown']), (life, []))
        self.assertEqual(self.lua('os.exit'), 'nil')
        with self.assertRaises(pobhost.Broken):
            self.open(**{'class': evil[0]})

    def test_a_node_without_a_way(self):
        """Узел, до которого у счёта нет пути (амулет, самоцвет), взят всё равно."""
        nodes = self.host.table['nodes']
        far = next(n for n in sorted(nodes) if self.lua('(function() local n = build.spec.nodes[%s]; return n and n.type == "Notable" and not n.ascendancyName '
                                                       'and table.concat(n.sd or {}, " "):find("maximum Energy Shield", 1, true) ~= nil end)()' % nodes[n]) == 'true')
        self.open(nodes=[far])
        self.assertEqual(self.lua('build.spec.allocNodes[%s] ~= nil' % nodes[far]), 'true')
        self.open(anoint=[far])
        self.assertEqual(self.lua('build.spec.allocNodes[%s] ~= nil' % nodes[far]), 'true')
        self.open()
        self.assertEqual(self.lua('build.spec.allocNodes[%s] ~= nil' % nodes[far]), 'false')

    @staticmethod
    def beast(name, gem='SummonBeast', **more):
        return dict({'gem': 'SkillGem' + gem, 'ids': [gem + 'Player'], 'level': 12, 'count': 1, 'own': True, 'supports': [], 'monster': name}, **more)

    def test_a_beast_the_player_chose(self):
        """Зверь и призрак — те, кого выбрал игрок: каждый бьёт своим уроном, и двоих сразу счёт не путает. Уровень камня — сильнее зверь."""
        def seen(*skills):
            got_ = self.open(skills=HERO['skills'] + list(skills))[0]
            return got_['lost'], [round(pobcount.Out(s['got']).total, 3) for s in got_['skills'] if s['got'].get('minion')]
        ape, plague = self.beast('Mighty Silverfist'), self.beast('Plague Harvester')
        (lost, one), (_lost, two), (_lost, both) = seen(ape), seen(plague), seen(plague, ape)
        self.assertEqual((lost, len(one), len(two), sorted(both)), ([], 1, 1, sorted(one + two)))
        self.assertGreater(min(one + two), 0)
        self.assertNotEqual(one, two)
        self.assertGreater(seen(dict(ape, level=18))[1][0], one[0])
        lost, zealots = seen(self.beast('Powered Zealot', 'SummonSpectre', count=3))
        (_lost, single), = [seen(self.beast('Powered Zealot', 'SummonSpectre'))]
        self.assertEqual((lost, len(zealots)), ([], 1))
        self.assertGreater(single[0], 0)
        self.assertAlmostEqual(zealots[0], 3 * single[0], places=1)

    def test_a_beast_it_does_not_know(self):
        """Не выбран, назван чужим именем, не зверь, а призрак — чужим монстром его не заменить: счёт говорит, кого он не знает."""
        for name in ('', 'No Such Beast', 'Powered Zealot', '"/><Gem '):
            got_, ask = self.open(skills=HERO['skills'] + [self.beast(name)])
            self.assertEqual((got_['lost'], [s['id'] for s in got_['skills'] if s['got'].get('minion')]), ([['monster', name]], []))
            self.assertGreater(ask({})[0], 0)

    # числа монстров из таблиц игры — той же её версии, по которой собраны записи этого Path of Building: пришёл новый его архив — сменить и её
    TABLES = ROOT / 'catalog' / 'data' / '1.0.1.2.2-early' / 'damage.json.gz'
    # по монстру на каждый вид записи: чем бьёт первым, оружие в руке, энергощит, урон без разброса, свойства. У последних двух зверей и у
    # «Faithful Archer» ни одного своего удара Path of Building не знает
    TWINS = {'SummonBeast': ('Alpha Primate', 'Bahlak, the Sky Seer', 'Black Strider', 'Fungal Artillery', 'Giant Maw', 'Gorian, the Moving Earth',
                             'Great White One', 'Guardian Turtle', 'Krell Fleshgouger', 'Mighty Silverfist', 'Morvak, the Infernal', 'Plague Harvester',
                             'Porcupine Crab', 'Quill Crab', 'Skittering Jellycrab', 'Sun Clan Scavenger', 'Venomous Crab', 'The Crowbell', 'Viper Servant'),
             'SummonSpectre': ('Ancestral Headtaker', 'Ancestral Warrior', 'Azak Brute', 'Azak Mauler', 'Azak Spearthrower', 'Bladelash Transcendent',
                               'Demon Beast', 'Demon Imp', 'Faithful Archer', 'Faridun Butcher', 'Fettered Hook', 'Fused Swordsman', 'It That Stalks',
                               'Powered Zealot', 'Shaman Kin', 'Shielded Transcendent', 'The Punished')}
    # звери героев ладдера и монстры новых актов, которых Path of Building не знает; и те, чьих ударов нет и в его данных
    NEW = {'SummonBeast': {'Bleating Smasher', 'Chained Chimera', 'Eridon, Champion of Sand', 'Netor, the Gem-Crusted', 'Radafilk, Champion of Bone',
                           'Rootmaw Mangler', 'Siro, the Tortured Beast'},
           'SummonSpectre': {'Execratus Executioner', 'Forgotten Mauler', 'Gemling Pikeman', 'Maraketh Blade', 'Twilight Order Arbalest'}}
    NO_HITS = ('Corpse Beetle', 'Parasitic Monstrosity', 'Stag Spirit', 'Gemling Sniper', 'Maraketh Marksman')

    def hits(self, *skills):
        """(кого счёт не знает, {монстр: Out его удара}) у героя с умениями skills."""
        skills = HERO['skills'] + list(skills)
        got_ = self.open(skills=skills)[0]
        return [name for _what, name in got_['lost']], {skills[int(s['key'])]['monster']: pobcount.Out(s['got'])
                                                        for s in got_['skills'] if s['got'].get('minion')}

    @unittest.skipUnless(TABLES.is_file(), 'нет каталога той версии игры')
    def test_a_monster_from_the_tables(self):
        """Зверя или призрака, которого у счёта нет, он собирает из таблиц игры — как собраны его собственные: свой монстр под чужим именем из
        таблиц даёт то же число."""
        data = json.loads(gzip.decompress(self.TABLES.read_bytes()))
        for gem, twins in self.TWINS.items():
            rows = data['beasts'] if gem == 'SummonBeast' else dict(data['beasts'], **data['spectres'])
            for name in twins:
                twin = name + '?'
                lost, hits = self.hits(self.beast(name, gem), self.beast(twin, gem, bound=dict(rows[name], id=rows[name]['id'] + '?')))
                self.assertEqual((lost, sorted(hits)), ([], [name, twin]))
                self.assertGreater(hits[name].total, 0, name)
                self.assertEqual(hits[twin].total, hits[name].total, name)
            known = {name for name, l in self.host.table['monsters'].items() if gem == 'SummonSpectre' or any(r[2] == 'Beast' for r in l)}
            new = sorted(set(rows) - known)[::1 if gem == 'SummonBeast' else 5]
            self.assertEqual((self.hits(*(self.beast(x, gem) for x in new)), self.NEW[gem] - set(rows) | self.NEW[gem] & known), ((new, {}), set()))
            lost, hits = self.hits(*(self.beast(x, gem, bound=rows[x]) for x in new))
            self.assertEqual((lost, sorted(hits), [x for x, hit in hits.items() if hit.total <= 0]), ([], new, []))
        name = min(self.NEW['SummonBeast'])             # числа зверя сменились — прежних счёт не помнит
        strong, same = (self.hits(self.beast(name, bound=x))[1][name].total for x in (dict(data['beasts'][name], dmg=2 * data['beasts'][name]['dmg']),
                                                                                       data['beasts'][name]))
        self.assertGreater(strong, 1.2 * same)
        self.assertEqual(same, self.hits(self.beast(name, bound=data['beasts'][name]))[1][name].total)

    @unittest.skipUnless(TABLES.is_file(), 'нет каталога той версии игры')
    def test_a_monster_whose_hits_it_does_not_know(self):
        """Ни одного умения монстра счёт не знает — бьёт за него обычным ударом монстра (MeleeAtAnimationSpeed), как и за своих таких же."""
        data = json.loads(gzip.decompress(self.TABLES.read_bytes()))
        rows = dict(data['beasts'], **data['spectres'])
        known = set(self.lua('(function() local o = {}; for k in pairs(data.skills) do o[#o + 1] = k end; return table.concat(o, "~") end)()').split('~'))
        for name in self.NO_HITS:
            one = rows[name]
            self.assertEqual((name in self.host.table['monsters'], known & set(one['skills'])), (False, set()))
            lost, hits = self.hits(self.beast(name, 'SummonSpectre', bound=one),
                                   self.beast('plain', 'SummonSpectre', bound=dict(one, id=one['id'] + '?', skills=['MeleeAtAnimationSpeed'])))
            self.assertEqual((lost, sorted(hits)), ([], sorted([name, 'plain'])))
            self.assertGreater(hits[name].total, 0)
            self.assertEqual(hits[name].total, hits['plain'].total)

    @unittest.skipUnless(TABLES.is_file(), 'нет каталога той версии игры')
    def test_a_monster_without_an_attack_time(self):
        """Время атаки монстра 0 — в таблицах игры его нет, и счёт бил бы за него 30 раз в секунду: такого он не знает, хотя запись у него есть.
        Появится время в таблицах — появится и число, каким бьёт любой монстр с такими числами."""
        zero = dict(x.split('=') for x in self.lua('(function() local o = {}; for id, m in pairs(data.spectres) do if m.attackTime == 0 then o[#o + 1] = '
                                                   'm.name .. "=" .. id end end; return table.concat(o, "~") end)()').split('~'))
        self.assertIn('Firebreather', zero)
        known = {r[0] for l in self.host.table['monsters'].values() for r in l}
        self.assertEqual((known & set(zero.values()), len(known) > 500), (set(), True))         # и только их
        self.assertEqual(self.hits(*(self.beast(x, 'SummonSpectre') for x in sorted(zero))), (sorted(zero), {}))
        plain = json.loads(gzip.decompress(self.TABLES.read_bytes()))['spectres']['Forgotten Mauler']
        lost, hits = self.hits(self.beast('Firebreather', 'SummonSpectre', bound=dict(plain, id=zero['Firebreather'])),
                               self.beast('Forgotten Mauler', 'SummonSpectre', bound=plain))
        self.assertEqual((lost, sorted(hits)), ([], ['Firebreather', 'Forgotten Mauler']))
        self.assertGreater(hits['Firebreather'].total, 0)
        self.assertEqual(hits['Firebreather'].total, hits['Forgotten Mauler'].total)

    def test_a_beast_forbidden_to_hit(self):
        """«Мозг Изувера» (Brutus' Brain) бить приспешникам не даёт: урон зверя — ноль, и счёт говорит, что это камень, а не пробел в данных."""
        brain = [{'gem': 'SupportGemBrutusBrain', 'ids': ['SupportBrutusBrainPlayer'], 'level': 1}]
        for supports, hits, mute in (([], True, None), (brain, False, 1)):
            got_ = self.open(skills=HERO['skills'] + [self.beast('Mighty Silverfist', supports=supports)])[0]
            one, = [s for s in got_['skills'] if s['got'].get('minion')]
            self.assertEqual((got_['lost'], pobcount.Out(one['got']).total > 0, dict(one['traits']).get(pobcount.MUTE)), ([], hits, mute))

    def test_minions_of_an_item(self):
        """Приспешников предмета счёт зовёт сам — столько, сколько ставит игра. Предмет другой — и они другие: с уровнем его умения; умение не то
        или место пусто — их нет. Не было их, а новый предмет их зовёт — приходят (more). Вернули предмет — всё прежнее."""
        staff = lambda sid, n, base: {'rarity': 'normal', 'base': base, 'fixed': [], 'lines': [], 'gives': [[sid, n]]}        # noqa: E731
        mine, more = (staff('SummonSkeletalWarriorsPlayer', n, 'Rattling Sceptre') for n in (9, 14))
        bones = {'gem': 'SkillGemSkeletalWarriorWeaponSkill', 'ids': ['SummonSkeletalWarriorsPlayer'], 'level': 9, 'own': False, 'supports': []}

        def seen(item, minion=True):
            # уровень умения предмета не выше того, на какой хватает характеристик
            got_ = self.open(items=dict(HERO['items'], **{'offhand/': item}), skills=HERO['skills'] + [bones], lines=['+200 to all Attributes'])[0]
            self.assertEqual((got_['lost'], got_['strange']), ([], {}))
            return next((s['aim'], pobcount.Out(s['got'])) for s in got_['skills'] if bool(s['got'].get('minion')) == minion)

        def asked(aim, items):
            asks = [{}] + [{'swap': {'offhand/': x}} for x in items] + [{}]
            return self.host.ask({'aims': [(aim, ())], 'fields': pobcount.FIELDS, 'variants': asks})
        aura = staff('DisciplinePlayer', 14, 'Stoic Sceptre')
        want = seen(more)[1].total
        aim, one = seen(mine)
        self.assertEqual(one.count, 2)
        self.assertGreater(want, one.total)
        got_ = asked(aim, (more, aura, None))
        for x, y in zip(got_, (one.total, want, 0, 0, one.total)):
            self.assertAlmostEqual(pobcount.Out(x['got'][0] or None).total, y, places=3)
        self.assertEqual([len(x.get('more') or ()) for x in got_], [0, 0, 0, 0, 0])
        aim, hit = seen(aura, False)
        got_ = asked(aim, (mine, more, None))
        self.assertEqual([[s['id'] for s in x.get('more') or ()] for x in got_], [[], bones['ids'], bones['ids'], [], []])
        for x, y in zip(got_[1:3], (one.total, want)):
            self.assertAlmostEqual(pobcount.Out(x['more'][0]['got']).total, y, places=3)
            self.assertTrue(pobcount.alone(x['more'][0]))
        self.assertAlmostEqual(pobcount.Out(got_[-1]['got'][0]).total, hit.total, places=3)

    def test_the_commands_of_a_djinn(self):
        """Приказы Келари 19-го уровня — против окна умений игры (автор, 4.12.2026): 12 чисел урона, шанс крита и перезарядка. Прибавки героя
        — те же, что у проверки прежнего счёта (test_herodamage: test_kelari_window), цель — без брони: окно её не знает."""
        fields = ['PhysicalMin', 'PhysicalMax', 'ChaosMin', 'ChaosMax', 'CritChance', 'Cooldown']
        minions = ['deal 567% increased Damage', 'have 100% increased Critical Hit Chance', 'have 72% increased Cooldown Recovery Rate for Command Skills',
                   'have 20% increased Cooldown Recovery Rate', 'gain 10% of Physical Damage as extra Chaos Damage']
        support = lambda gem, sid: {'gem': 'SupportGem' + gem, 'ids': ['Support%s' % sid], 'level': 1}          # noqa: E731
        told = lambda gem, ids, call, *more: {'gem': 'SkillGemAscendancy' + gem, 'ids': ids, 'level': 16, 'count': 1, 'own': False,         # noqa: E731
                                              'call': call, 'time': 0.4, 'supports': list(more)}
        got_ = self.host.hero({'fields': fields, 'stats': [], 'traits': [], 'about': dict(
            HERO, level=68, items={}, ascendancy='Sorceress3', nodes=['AscendancySorceress3Notable8', 'AscendancySorceress3Notable13'],
            lines=['+3 to Level of all Minion Skills'] + ['Minions ' + x for x in minions], config={'enemyLevel': 65, 'enemyArmour': 0}, skills=[
                told('SummonSandDjinn', ['SummonSandDjinnPlayer', 'CommandSandDjinnKnifeThrowPlayer'], 'KnifeThrowSandDjinn', support('BiddingTwo', 'BiddingPlayerTwo'),
                     support('ConcentratedEffect', 'ConcentratedAreaPlayer'), support('Heft', 'HeftPlayer')),
                told('CommandSandExplodeTeleport', ['CommandSandDjinnExplosiveTeleportPlayer'], 'ExplosiveTeleportSandDjinn')], **{'class': 'Sorceress'})})
        self.assertEqual((got_['lost'], got_['strange']), ([], {}))
        rows = {s['label']: s for s in got_['skills'] if s['got'].get('minion')}
        for label, window in (('Projectile', (1968, 3832, 197, 295, 30, 2.25)), ('Eruption', (2559, 4982, 256, 383, 30, 2.25)),
                              ("Kelari's Deception", (8105, 15797, 810, 1215, 30, 2.25))):
            with self.subTest(label):
                self.assertTrue(pobcount.ordered(rows[label]))
                self.assertEqual(rows[label]['time'], 0.4)
                for one, want in zip(rows[label]['got']['minion'], window):
                    self.assertAlmostEqual(one, want, delta=1.01 if want > 100 else 0.01)

    FIRE = {'gem': 'SkillGemFirebolt', 'ids': ['FireboltPlayer'], 'level': 5, 'own': False, 'supports': []}
    FROST = {'gem': 'SkillGemFrostbolt', 'ids': ['FrostboltPlayer'], 'level': 5, 'count': 1, 'own': True, 'supports': []}

    @staticmethod
    def staff(sid, level, base):
        return {'rarity': 'normal', 'base': base, 'fixed': [], 'lines': [], 'gives': [[sid, level]]}

    def caster(self, item, given, *skills):
        """Чародейка с посохом item, что даёт умение given: {умение: (цель, урон сильнейшей части)}."""
        got_ = self.open_(items={'weapon/': item}, skills=[given, *skills], lines=['+200 to all Attributes'], **{'class': 'Sorceress'})
        self.assertEqual((got_['lost'], got_['strange']), ([], {}))
        return {s['id']: (s['aim'], pobcount.Out(s['got']).total) for s in sorted(got_['skills'], key=lambda s: pobcount.Out(s['got']).total)}

    def open_(self, **more):
        return self.host.hero({'about': dict(HERO, **more), 'fields': pobcount.FIELDS, 'stats': pobcount.STATS, 'traits': []})

    def test_the_spell_of_a_weapon(self):
        """Чары посоха уходят вместе с ним, а новый посох приносит свои — тому, кто бьёт чарами (spells): урон у них тот же, что у героя с этим
        посохом в руках. Камни поддержки прежнего умения встают в новое, второе своё умение отвечает только на вопрос о нём (spare)."""
        fire, volt = (lambda n: self.staff('FireboltPlayer', n, 'Ashen Staff')), self.staff('LightningBoltPlayer', 5, 'Voltaic Staff')
        more = [{'gem': 'SupportGemControlledDestruction', 'ids': ['SupportControlledDestructionPlayer'], 'level': 1}]
        total = lambda x: pobcount.Out(x['got'][0] or None).total                                                            # noqa: E731
        for sups in ([], more):
            given = dict(self.FIRE, supports=sups)
            strong = self.caster(fire(9), dict(given, level=9), self.FROST)['FireboltPlayer'][1]
            other = self.caster(volt, dict(given, gem='SkillGemLightningBolt', ids=['LightningBoltPlayer']), self.FROST)['LightningBoltPlayer'][1]
            now = self.caster(fire(5), given, self.FROST)
            aim, was = now['FireboltPlayer']
            ask = lambda aims, **q: self.host.ask(dict(q, aims=aims, fields=pobcount.FIELDS, variants=[              # noqa: E731
                {'swap': {'weapon/': x}, 'spare': True} if x else {} for x in (None, fire(9), volt)] + [{'swap': {'weapon/': None}}, {}]))
            got_ = ask([(aim, ())], spells=True, spare=[(now['FrostboltPlayer'][0], ())])
            with self.subTest(sups=len(sups)):
                self.assertGreater(strong, was)
                for x, want in zip(got_, (was, strong, 0, 0, was)):
                    self.assertAlmostEqual(total(x), want, places=3)
                self.assertEqual([[s['id'] for s in x.get('more') or ()] for x in got_], [[], [], ['LightningBoltPlayer'], [], []])
                self.assertAlmostEqual(pobcount.Out(got_[2]['more'][0]['got']).total, other, places=3)
                self.assertEqual([len(x['got']) for x in got_], [1, 2, 2, 1, 1])
                self.assertAlmostEqual(pobcount.Out(got_[2]['got'][1]).total, now['FrostboltPlayer'][1], places=3)
                self.assertFalse(any(x.get('more') for x in ask([(aim, ())])))          # не чародей: чужие чары ему не нужны

    def test_a_hit_and_what_it_leaves(self):
        """«Разрыв души» (Soulrend) бьёт и оставляет урон со временем: применение одно, и числа складываются; длится он меньше, чем до следующего
        применения, — идёт столько, сколько длится. Так же и у нового посоха. Не названо правилами — части порознь, как у самого счёта."""
        labels = pobcount.Rules(RULES).lasting
        soul = {'gem': 'SkillGemSoulrend', 'ids': ['SoulrendPlayer'], 'level': 9, 'own': False, 'supports': []}
        staff, fields = self.staff('SoulrendPlayer', 9, 'Rending Staff'), list(pobcount.FIELDS) + ['TotalDot', 'Duration']
        num = lambda part, name: part['got']['hero'][fields.index(name)] or 0                                               # noqa: E731

        def parts(lasting, *lines, weapon=staff, skills=(soul,)):
            got_ = self.host.hero({'about': dict(HERO, items={'weapon/': weapon}, skills=list(skills), lines=['+200 to all Attributes', *lines], **{'class': 'Sorceress'}),
                                   'fields': fields, 'stats': [], 'traits': [], 'lasting': lasting})
            self.assertEqual((got_['lost'], got_['strange']), ([], {}))
            return {(s['id'], s['label']): s for s in got_['skills']}
        hit, dot = ('SoulrendPlayer', 'Projectile'), ('SoulrendPlayer', 'Damage over Time')
        for lines, full in (((), True), (('90% reduced Skill Effect Duration',), False)):
            apart, whole = parts([], *lines), parts(labels, *lines)
            on = num(apart[dot], 'Duration') * num(apart[hit], 'Speed')
            with self.subTest(lines=lines):
                self.assertEqual((num(apart[hit], 'TotalDotDPS'), on >= 1), (0, full))
                self.assertGreater(num(apart[dot], 'TotalDot'), 0)
                self.assertAlmostEqual(num(whole[hit], 'TotalDotDPS'), num(apart[dot], 'TotalDot') * min(1, on), places=3)
                self.assertEqual([num(whole[hit], 'TotalDPS'), whole[dot]['got']], [num(apart[hit], 'TotalDPS'), apart[dot]['got']])
        want = pobcount.Out(parts(labels)[hit]['got']).total
        now = parts(labels, weapon=self.staff('FireboltPlayer', 5, 'Ashen Staff'), skills=[self.FIRE])
        got_, = self.host.ask({'aims': [(now['FireboltPlayer', 'Projectile']['aim'], ())], 'fields': pobcount.FIELDS, 'spells': True, 'variants': [{'swap': {'weapon/': staff}}]})
        self.assertAlmostEqual(max(pobcount.Out(s['got']).total for s in got_['more']), want, places=3)

    def test_supports_stay_with_their_skill(self):
        """Умение в игре хранит свои камни поддержки: другая база даёт то же умение — они при нём; скипетр переложили во вторую руку — и при нём."""
        more = [{'gem': 'SupportGemControlledDestruction', 'ids': ['SupportControlledDestructionPlayer'], 'level': 1}]
        near, given = self.staff('FireboltPlayer', 5, 'Icicle Staff'), dict(self.FIRE, supports=more)
        aim, _was = self.caster(self.staff('FireboltPlayer', 5, 'Ashen Staff'), given)['FireboltPlayer']
        got_, = self.host.ask({'aims': [(aim, ())], 'fields': pobcount.FIELDS, 'spells': True, 'variants': [{'swap': {'weapon/': near}}]})
        totals = [pobcount.Out(got_['got'][0] or None).total] + [pobcount.Out(s['got']).total for s in got_.get('more') or ()]
        want, bare = (self.caster(near, x)['FireboltPlayer'][1] for x in (given, self.FIRE))
        self.assertGreater(want, bare)
        self.assertAlmostEqual(max(totals), want, places=3)
        # скелеты скипетра: герой взял в главную руку кинжал, а скипетр — во вторую
        sceptre, knife = self.staff('SummonSkeletalWarriorsPlayer', 9, 'Rattling Sceptre'), HERO['items']['weapon/']
        brutal = [{'gem': 'SupportGemBrutality', 'ids': ['SupportBrutalityPlayer'], 'level': 1}]

        def bones(sups, **items):
            skills = [{'gem': 'SkillGemSkeletalWarriorWeaponSkill', 'ids': ['SummonSkeletalWarriorsPlayer'], 'level': 9, 'own': False, 'supports': sups}]
            got_ = self.open_(items={k + '/': x for k, x in items.items()}, skills=skills, lines=['+200 to all Attributes'])
            self.assertEqual((got_['lost'], got_['strange']), ([], {}))
            return next((s['aim'], pobcount.Out(s['got']).total) for s in got_['skills'] if s['got'].get('minion'))
        want, bare = (bones(x, weapon=knife, offhand=sceptre)[1] for x in (brutal, []))
        self.assertGreater(want, bare)
        aim, _was = bones(brutal, weapon=sceptre)
        got_, = self.host.ask({'aims': [(aim, ())], 'fields': pobcount.FIELDS, 'variants': [{'swap': {'weapon/': knife, 'offhand/': sceptre}}]})
        self.assertAlmostEqual(pobcount.Out(got_['got'][0] or None).total + sum(pobcount.Out(s['got']).total for s in got_.get('more') or ()), want, places=3)

    def test_a_support_with_another_key(self):
        """Ключ камня у программы и у счёта бывает разным, id его умения — один."""
        names = pobhost.Names(self.host.table)
        want = names.gem('SupportGemSwiftAffliction', ['SupportSwiftAfflictionPlayer'])
        self.assertEqual(names.gem('SupportGemOtherKey', ['SupportSwiftAfflictionPlayer']), want)
        self.assertEqual(names.lost, [])
        self.assertIsNone(names.gem('SupportGemOtherKey', []))
        self.assertEqual(names.lost, [['gem', 'SupportGemOtherKey']])


# Настоящий процесс счёта (pobhost.main) с подставным Path of Building: fall — упала библиотека Lua, wait — считает, пока программа не закроет канал
END = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
import pobhost
class Host:
    live = 0.0
    def __init__(self, *_a): self.lua = self
    def tidy(self):
        time.sleep(0.05)
        return False
    def waste(self): return 1000.0
    def ask(self, q):
        if q.get('fall'): raise OSError('exception: access violation reading 0x0')
        return 'got'
    hero = read = scan = ask
pobhost.Host = Host
pobhost.main([sys.argv[2], '.', ''])
print('end')
"""


@unittest.skipUnless(os.name == 'nt', 'процесс Windows')
class EndTest(unittest.TestCase):
    """Процесс счёта кончается молча: в установленной программе неизвестная ошибка — это окно поверх игры."""

    def child(self):
        """Процесс, канал к нему — уже готовому."""
        import subprocess
        from multiprocessing.connection import Pipe
        mine, other = Pipe(duplex=True)
        os.set_handle_inheritable(other.fileno(), True)
        info = subprocess.STARTUPINFO(lpAttributeList={'handle_list': [other.fileno()]})
        proc = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', '-c', END, HERE, str(other.fileno())], startupinfo=info, close_fds=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        other.close()
        self.addCleanup(proc.kill)
        self.addCleanup(mine.close)
        self.assertTrue(mine.poll(30))
        self.assertEqual(json.loads(mine.recv_bytes()), {'ok': True})
        return proc, mine

    def over(self, proc):
        out, err = proc.communicate(timeout=30)
        self.assertEqual((proc.returncode, out.split(), err), (0, [b'end'], b''))

    def test_the_program_closed_the_channel(self):
        """Канал закрыли, пока счёт ждёт вопроса, и пока он убирает память после ответа."""
        for asked in (False, True):
            proc, conn = self.child()
            if asked:
                conn.send_bytes(b'{"do": "ask"}')
                self.assertTrue(conn.poll(30))
                self.assertEqual(json.loads(conn.recv_bytes()), {'ok': True, 'got': 'got'})
            conn.close()
            self.over(proc)

    def test_the_library_fell(self):
        """Упала сама Lua: счёт говорит, что сломался, и кончается — а не отвечает дальше чем попало."""
        proc, conn = self.child()
        conn.send_bytes(b'{"do": "ask", "fall": 1}')
        self.assertTrue(conn.poll(30))
        said = json.loads(conn.recv_bytes())
        self.assertEqual((said['ok'], said['over']), (False, True))
        self.assertIn('access violation', said['why'])
        self.over(proc)


class CountTest(unittest.TestCase):
    """Герой у счёта — без самого счёта: что ответил бы процесс, сказано здесь."""

    def count(self, hero, lost=()):
        link = types.SimpleNamespace(ask=lambda what, **_q: {'skills': [skill('a', blow(2, 100))], 'lost': list(lost)} if what == 'hero' else [{'got': [blow(2, 100)]}],
                                     turn=contextlib.nullcontext)
        with mock.patch.object(pobcount.Count, 'learn'):
            return pobcount.Count(link, pobcount.Rules(RULES), hero, {}, types.SimpleNamespace(tops=lambda _n: {}, keys=dict, group=dict))

    def test_a_forgotten_hero_goes_at_once(self):
        """Помнит программа последних героев (KEPT), а забытый уходит сразу, не дожидаясь уборки памяти: он и его таблицы цен держали друг друга."""
        count = self.count(dict(HERO))
        table = count.table_at({})
        self.assertIs(count.table_at({}), table)
        on = gc.isenabled()
        gc.disable()
        try:
            seen = [weakref.ref(x) for x in (count, table)]
            count.forget()
            self.assertIsNot(count.table_at({}), table)         # кто им ещё меряет, получит таблицу заново
            count.forget()
            del count, table
            self.assertEqual([r() for r in seen], [None, None])
        finally:
            if on:
                gc.enable()

    def test_the_main_skill_is_not_known(self):
        """Главного умения героя счёт не знает — чужим его не заменяют, и урона героя нет; не знает другого — мерит как мерил."""
        skills = [{'gem': 'SkillGemOther'}, {'gem': 'SkillGemMain'}]
        hero = lambda main: dict(HERO, skills=skills, main=main)                                                    # noqa: E731
        self.assertEqual(self.count(hero(1)).damage0, 200)
        self.assertEqual(self.count(hero(1), [['gem', 'SkillGemOther'], ['node', '1']]).damage0, 200)
        self.assertEqual(self.count(hero(None), [['gem', 'SkillGemMain']]).damage0, 200)
        with self.assertRaises(pobcount.Unmeasured):
            self.count(hero(1), [['gem', 'SkillGemMain']])

    def test_a_beast_it_does_not_know(self):
        """Зверя счёт не знает — может статься, что бьёт больше всего он: урона героя нет. А когда и без него большая часть урона — приспешников,
        меряться есть чем: вещи прибавляют ему то же."""
        lost = [['monster', 'No Such Beast']]
        with self.assertRaises(pobcount.Unmeasured):
            self.count(dict(HERO), lost)
        self.assertEqual(self.count(dict(HERO)).by, 'attack')
        with mock.patch.object(pobcount, 'deals', return_value='minion'):
            count = self.count(dict(HERO), lost)
        self.assertEqual((count.damage0, count.by), (200, 'minion'))

    def test_whose_damage_it_lacks(self):
        """Чьего урона в числе нет: монстра, которого счёт не знает или чей удар у него — ноль. Кому бить не даёт камень поддержки, у кого
        урон есть и чьего умения счёт сейчас не показал — не о них речь."""
        whom = lambda name: {'gem': 'SkillGemSummonBeast', 'ids': ['SummonBeastPlayer'], 'monster': name}                      # noqa: E731
        beast = lambda key, dps, **traits: skill('beast' + key, dict(got(), minion=got(TotalDPS=dps)['hero']), ('Minion', 'Persistent'),      # noqa: E731
                                                 id='SummonBeastPlayer', key=key, traits=traits)
        strike = skill('strike', blow(2, 100), key='0')
        strong, mute, idle = beast('1', 50), beast('2', 0, minions_deal_no_damage=1), beast('3', 0)
        hero = dict(HERO, skills=HERO['skills'] + [whom(x) for x in ('Strong', 'Mute', 'Idle', 'Nobody', 'Not Shown')])

        def count(seen, lost=()):
            by = {s['aim']: s['got'] for s in seen}
            asked = lambda q: [dict(s, traits={k: v for k, v in s['traits'].items() if k in q['traits']}) for s in seen]      # noqa: E731
            link = types.SimpleNamespace(turn=contextlib.nullcontext, ask=lambda what, **q: {'skills': asked(q), 'lost': [['monster', x] for x in lost]}
                                         if what == 'hero' else [{'got': [by[a[0]] for a in q['aims']]} for _v in q['variants']])
            with mock.patch.object(pobcount.Count, 'learn'):
                return pobcount.Count(link, pobcount.Rules(RULES), hero, {}, types.SimpleNamespace(tops=lambda _n: {}, keys=dict, group=dict))
        got_ = count([strike, strong, mute, idle])
        self.assertEqual((got_.without, got_.by, got_.damage0), ((3,), 'attack', 250))       # чей удар — ноль, числа не лишает
        got_ = count([strike, dict(strong, got=beast('1', 5000)['got']), mute, idle], ['Nobody'])
        self.assertEqual((got_.without, got_.by, got_.damage0), ((3, 4), 'minion', 5200))
        for seen, lost, why in (([strike, strong, mute, idle], ['Nobody'], (3, 4)), ([mute, idle], (), (3,)), ([mute], (), ())):
            with self.assertRaises(pobcount.Unmeasured) as said:
                count(seen, lost)
            self.assertEqual(said.exception.without, why)

    def test_what_is_already_answered(self):
        """Есть ли ответы, видно и не спрашивая: окно не ждёт того, о чём счёт ещё не сказал (geardmg.Meter.shares)."""
        count, asks = self.count(dict(HERO)), [(None, None, {'': ('one',)}), (None, None, {'': ('two',)})]
        self.assertTrue(count.has([(None, None, None)]))        # сам герой посчитан
        self.assertFalse(count.has(asks))
        count.many(asks[:1])
        self.assertEqual((count.has(asks[:1]), count.has(asks), count.has([])), (True, False, True))
        count.many(asks)
        self.assertTrue(count.has(asks))

    def test_a_refusal(self):
        """Вещи, которую счёт отказался считать, нет и в сравнении; журнал об этом говорит, а программа не падает."""
        count, said = self.count(dict(HERO)), []

        def ask(what, **_q):
            raise pobcount.Refused('KeyError: x')
        count.link = types.SimpleNamespace(ask=ask, turn=contextlib.nullcontext, say=said.append)
        self.assertEqual(count.many([(None, None, {'': ('one',)}), (None, None, {'': ('two',)}), (None, None, None)]), [None, None, 200])
        self.assertEqual(said, ['damage count: not counted: KeyError: x'])


class BeastTest(tg.GearCase):
    """Герой со зверем: прежний счёт зверя не видит, и чем герой бьёт больше всего, говорит новый."""
    goals = tg.ti.GOALS + [{'id': 'skill-beast', 'kind': 'skill', 'group': 'Навыки', 'gemFrom': 5, 'title': tg.ti.MONSTERS['Companion: {0}']}]

    def test_the_count_is_asked_about_the_beast(self):
        """Герой бьёт сам — его меряет тот счёт, которому это сказано; взял зверя — решать новому, и зверь назван ему по имени. Уровень
        камня — слово игрока, а не сказал — план."""
        self.wear(self.gloves(*self.WORN))
        self.app.counter = keeper = tg.FakeKeeper(None, ['minion'])
        self.assertIsNotNone(self.row(self.gloves(*self.NEW, es=50))[1])
        self.assertIsNone(keeper.asked)
        self.assertTrue(self.app.mark('skill-beast', 1))
        self.assertIsNone(self.row(self.gloves(*self.NEW, es=50))[1])            # счёт героя ещё открывает: окно ждёт
        beast = keeper.asked['skills'][-1]
        self.assertEqual((beast['ids'], beast['monster'], beast['own']), (['SummonBeastPlayer'], 'Diretusk Boar', True))
        self.assertGreaterEqual(beast['level'], 5)
        # со зверем — его числа из таблиц игры; в каталоге их нет — без них
        data = herodamage.load_cat(self.cat)
        self.assertEqual(beast['bound'], data['beasts']['Diretusk Boar'])
        with mock.patch.dict(data):
            del data['beasts']
            self.assertIsNone(self.row(self.gloves(*self.NEW, es=55))[1])
        self.assertEqual([s['bound'] for s in keeper.asked['skills'] if 'monster' in s], [None])

    def test_a_hero_it_cannot_count(self):
        """Зверя не знает и он — строки об уроне героя нет, и ответ — как у программы без счёта."""
        self.wear(self.gloves(*self.WORN))
        self.assertTrue(self.app.mark('skill-beast', 1))
        self.app.counter = tg.FakeKeeper(False, ['attack', 'minion'])
        row, line = self.row(self.gloves(*self.NEW, es=50))
        self.assertIsNone(line)
        self.app.counter = None
        self.assertEqual((row['verdict'], str(row['answer'])), (lambda r: (r['verdict'], str(r['answer'])))(self.row(self.gloves(*self.NEW, es=50))[0]))

    def test_who_measures(self):
        """Прежний счёт меряет героя со зверем, когда новый говорит, что бьёт герой больше всего чарами, или когда не видит того, чем герой по
        прежнему бьёт сильнее всего."""
        self.wear(self.gloves(*self.WORN))
        self.assertTrue(self.app.mark('skill-beast', 1))
        for by, damage, seen, old in (('spell', 1e9, True, True), ('minion', 0.1, False, True), ('minion', 0.1, True, False), ('minion', 1e9, False, False)):
            count = types.SimpleNamespace(model=types.SimpleNamespace(by=by, aims=()), damage0=damage, sign=by, attacks=list, without=(),
                                          fights={}, rules=pobcount.Rules(tg.RULES), strikes=lambda gem, seen=seen: seen)
            count.beside = mock.Mock(side_effect=ValueError('его и спросили'))      # меряет новый — у него и спросят
            self.app.counter = tg.FakeKeeper(count, ['attack', 'minion'])
            with self.subTest(by=by, damage=damage, seen=seen):
                self.assertEqual(self.row(self.gloves(*self.NEW, es=50))[1] is not None, old)
                self.assertEqual(count.beside.called, not old)


class WindowTest(tg.GearCase):
    """Окно F2, пока счёт занят, не смог или пропал."""

    def view_of(self, text):
        self.assertTrue(self.app.take_copy(text, ts=300.0))
        self.app.state_version += 1
        return self.app.view('ru')['copy']

    def without(self):
        """Ответ окна программы без счёта."""
        self.app.counter = None
        return self.view_of(self.gloves(*self.NEW, es=50))

    def test_the_window_waits_for_the_hero(self):
        """Герой у счёта ещё открывается — копия остаётся «СЧИТАЮ», и оружие тоже: его меряет тот же счёт."""
        self.wear(self.gloves(*self.WORN))
        self.app.counter = tg.FakeKeeper(None, ['attack'])
        cp = self.view_of(self.gloves(*self.NEW, es=50))
        self.assertTrue(cp['pending'])
        self.assertTrue(all(r.get('answer') is None for r in cp['rows']))
        self.assertEqual(self.app.counter.asked['class'], 'Shadow')
        self.assertTrue(self.view_of(self.dagger())['pending'])

    def test_the_advice_waits_for_the_hero_too(self):
        """Куда вложить точильный камень — тоже после счёта; и неогранённый камень: его меряет урон самого героя. О том, чего программа не
        считает, — сразу."""
        for cls, name, waits in (('Валюта', 'Точильный камень', True), ('Неогранённые камни умений', 'Неогранённый камень умения (уровень 9)', True),
                                 ('Валюта', 'Божественная сфера', False)):
            self.app.counter = tg.FakeKeeper(None, ['attack'])
            cp = self.view_of(tg.ti.stack(cls, name))
            self.assertEqual((cp['res'], bool(cp.get('pending')), 'verdict' in cp, bool(cp['name'])), (True, waits, not waits, True), name)
            self.app.counter = tg.FakeKeeper()
            self.assertIn(self.view_of(tg.ti.stack(cls, name))['verdict'], tg.ti.VERDICTS, name)

    def test_a_hero_it_cannot_count(self):
        """Не посчитать — ответ тот же, что у программы без счёта."""
        self.wear(self.gloves(*self.WORN))
        want = self.without()
        self.app.counter = tg.FakeKeeper(False, ['attack'])
        cp = self.view_of(self.gloves(*self.NEW, es=50))
        self.assertFalse(cp.get('pending'))
        self.assertEqual([(r['verdict'], str(r['answer'])) for r in cp['rows']], [(r['verdict'], str(r['answer'])) for r in want['rows']])

    def test_the_rules_are_read_later(self):
        """Файл правил держал антивирус: цикл программы его дочитал — счёт берётся за героев по нему."""
        used, self.app.counter = [], tg.FakeKeeper(False)
        self.app.counter.use = used.append
        with self.app.cond:
            self.app._data_back(self.app.base_catalog, [])
        self.assertEqual([r.heroes for r in used], [KINDS])

    def test_it_is_gone_in_the_warm_up(self):
        """Счёт пропал, пока готовилась строка «под крафт»: слот не записан как пустой — об этом узнаёт поток, и строка посчитается снова."""
        job, app = {'fail': ('sig', 'gloves'), 'lang': 'ru', 'at': None}, self.app
        app._warm[('sig', 'ru')] = done = {}
        with mock.patch.multiple(app, _warm_page=mock.DEFAULT, _warm_drop=mock.DEFAULT, _path_live=lambda _job: True,
                                 _warm_line=mock.Mock(side_effect=pobcount.Gone('fell'))), self.assertRaises(pobcount.Gone):
            app._warm_slot(job, None, 'gloves', False, None)
        self.assertEqual(done, {})

    def test_the_warm_up_begins_again(self):
        """Прогрев строк «под крафт» прерван (счёт пропал, или вещь надели и тут же сняли), и героя открывают заново: подпись вернётся та же,
        а прогрев начнётся снова. Строки, что уже стояли, ждут со знаком счёта."""
        app = self.app
        self.assertTrue(app.catalog['craft'])
        # очередь — своя: потоку пути, что уже поднят, этих заданий не видно
        with mock.patch.multiple(app, warm=True, _path_sig=lambda _lang: 'sig', _path_thread=object(), _path_jobs={},
                                 _path_cv=threading.Condition(), _warm={}, _warm_was={}), app.cond:
            app._warm_want('ru')
            app._warm[('sig', 'ru')].update(ring={'p': 0.5}, gloves=None)
            self.assertEqual(len(app._path_jobs), 1)
            app._path_jobs.clear()
            app._warm_want('ru')                                # та же подпись: задание уже было
            self.assertEqual(app._path_jobs, {})
            app._counting = True
            app._warm_want('ru')
            self.assertEqual((app._warm, app._warm_was, app._path_jobs), ({}, {'ru': {'ring'}}, {}))
            app._counting = False
            app._warm_want('ru')
            self.assertEqual((app._warm, app._warm_was, len(app._path_jobs)), ({('sig', 'ru'): {}}, {'ru': {'ring'}}, 1))
            app._path_jobs.clear()


@unittest.skipUnless(FILES, NO_FILES)
class TableTest(unittest.TestCase):
    """Таблица оружия (Arms) против самого счёта: чужой герой любого класса, все базы, что падают, свойства и качество. Урон у героев большой: у
    слабого удара счёт округляет каждую границу, и сравнивать пришлось бы округления."""
    # класс героя, оружие, умение, вторая рука
    HEROES = [('Shadow', 'Simple Dagger', 'ViperStrike', 'Skinning Knife'), ('Ranger', 'Crude Bow', 'GasArrow', None), ('Monk', 'Gothic Quarterstaff', 'IceStrike', None),
              ('Warrior', 'Wooden Club', 'Sunder', None), ('Warrior', 'Felled Greatclub', 'Sunder', None)]
    SETS = [(1.0, {}), (1.2, {weapondmg.PCT: 120}),
            (1.0, {'local_minimum_added_physical_damage': 9, 'local_maximum_added_physical_damage': 16, weapondmg.PCT: 60, weapondmg.SPEED: 15}),
            (1.1, {'local_minimum_added_cold_damage': 10, 'local_maximum_added_cold_damage': 16, weapondmg.CRIT: 38, 'local_critical_strike_multiplier_+': 20}),
            (1.2, {weapondmg.PCT: 170, weapondmg.SPEED: 20, weapondmg.CRIT: 30, 'melee_skill_gem_level_+': 2})]

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(ROOT / 'catalog' / 'data')
        cls.named = {b['name']: b for b in cls.cat['bases'].values()}
        cls.link, cls.rules, cls.speech = pobcount.Link(HOME, rules=RULES), pobcount.Rules(RULES), pobcount.Speech(cls.cat)

    @classmethod
    def tearDownClass(cls):
        cls.link.close()

    def of_class(self, cls):
        return [b for b in self.cat['bases'].values() if b.get('class') == cls]

    def hero(self, who, weapon, gem, off):
        knife = lambda base: {'rarity': 'rare', 'base': base, 'fixed': [], 'lines': ['Adds 20 to 40 Physical Damage']}           # noqa: E731
        return pobcount.Count(self.link, self.rules, dict(
            HERO, **{'class': who, 'lines': ['900% increased Damage'], 'items': dict({'weapon/': knife(weapon)}, **({'offhand/': knife(off)} if off else {})),
                     'skills': [{'gem': 'SkillGem' + gem, 'ids': [gem + 'Player'], 'level': 14, 'count': 1, 'own': True, 'supports': []}]}), self.cat, self.speech)

    def test_the_table_is_the_count(self):
        """Расходится таблица не больше, чем на то, при чём ей ещё верят (ARM_CLOSE), а обычно — меньше чем на процент."""
        for who, weapon, gem, off in self.HEROES:
            hero, cls = self.hero(who, weapon, gem, off), self.named[weapon]['class']
            for key in ('weapon/', 'offhand/')[:2 if off else 1]:
                table, errors = hero.arms_at(key, cls, {}), []
                for b in pobcount.basepick.choice(self.of_class(cls)):
                    for q, sums in self.SETS:
                        made = pobcount.Made(table.made(hero.lines(self.speech.group(sums)), b), quality=int(round(100 * (q - 1))))
                        errors.append((abs(table.worth(b, q, sums) / hero.damage(swap={key: made}) - 1), b['name'], q, sums))
                errors.sort(key=lambda x: x[0])
                self.assertLess(errors[-1][0], geardmg.ARM_CLOSE, (weapon, key, errors[-1]))
                self.assertLess(errors[len(errors) // 2][0], 0.01, (weapon, key))

    def test_bases_of_one_name(self):
        """Кованые базы одного названия — разное оружие: у каждой в таблице свой урон — тот, что у счёта."""
        hero, rows = self.hero('Warrior', 'Wooden Club', 'Sunder', None), pobcount.basepick.rows(self.cat, 'Runeforged Kalguuran Forgehammer')
        table = hero.arms_at('weapon/', 'One Hand Mace', {})
        got = [(table.worth(b, 1.0, {}), hero.damage(swap={'weapon/': table.made((), b)})) for _rid, b in rows]
        for mine, real in got:
            self.assertAlmostEqual(mine / real, 1.0, places=6)
        self.assertGreater(len({round(real, 3) for _mine, real in got}), 1)

    def test_a_two_hander_against_a_pair(self):
        """Двуручная булава снимает вторую руку: мера её аффикса — у героя без второй булавы, а не рядом с ней."""
        two = max((b for b in pobcount.basepick.choice(self.of_class('Two Hand Mace')) if b['level'] <= 65), key=lambda b: (b['level'], b['name']))
        item = lambda b: {'cls_id': b['class'], 'base_en': b['name'], 'tags': b['tags'], 'mods': [], 'lang': 'ru', 'rarity': 'normal'}        # noqa: E731
        club, got = item(self.named['Wooden Club']), []
        for off in ('Wooden Club', None):
            hero = self.hero('Warrior', 'Wooden Club', 'Sunder', off)
            hero.keys, hero.hin, hero.table = {'weapon': 'weapon/', 'offhand': 'offhand/'}, {}, self.cat['stats']['stats']
            hero.worn = {k: {'item': club} for k in ('weapon/', 'offhand/')[:2 if off else 1]}
            m = geardmg.Meter(hero)
            got.append([m.unit((None, item(two)), ('Two Hand Mace',), 65, 'weapon/', gone) for gone in ((), ('offhand/',))])
        (beside, alone), (_same, want) = got
        self.assertAlmostEqual(alone, want, places=2)
        self.assertGreater(want, 1.1 * beside)

    def test_a_base_is_measured_with_its_spell(self):
        """Белый посох в таблице цен — с чарами, которые он даёт, и с героем, у которого есть свои: главные чары дарил прежний посох, с новым их нет, и герой берёт
        те, что сильнее, — нового посоха или из камня. Так же, как у полного счёта."""
        given = {'gem': 'SkillGemFirebolt', 'ids': ['FireboltPlayer'], 'level': 14, 'own': False, 'supports': []}
        own = {'gem': 'SkillGemFrostbolt', 'ids': ['FrostboltPlayer'], 'level': 6, 'count': 1, 'own': True, 'supports': []}
        hero = pobcount.Count(self.link, self.rules, dict(HERO, **{
            'class': 'Sorceress', 'lines': ['+200 to all Attributes', '900% increased Damage'], 'skills': [given, own],
            'items': {'weapon/': {'rarity': 'rare', 'base': 'Ashen Staff', 'fixed': [], 'lines': [], 'gives': [['FireboltPlayer', 14]]}}}), self.cat, self.speech)
        self.assertEqual((hero.model.names, len(hero.model.spare)), (['FireboltPlayer'], 1))
        table, full = {}, {}
        for name in ('Chiming Staff', 'Voltaic Staff', 'Gelid Staff', 'Ashen Staff'):
            b = self.named[name]
            white = {'cls_id': b['class'], 'base_en': name, 'tags': b['tags'], 'mods': [], 'lang': 'en', 'rarity': 'normal', 'ilvl': 40}
            white['grants'] = gamedata.item_grants(self.cat, white)
            table[name], full[name] = hero.guess('weapon/', {}, {}, white), hero.damage(swap={'weapon/': white})
        for name, want in full.items():
            self.assertGreater(want, 0, name)
            self.assertAlmostEqual(table[name] / want, 1, 6, name)
        self.assertGreater(len({round(x, 3) for x in full.values()}), 2)

    def test_another_thread_sees_whole_axes(self):
        """Таблицу меряет поток счёта, а читает и окно. Ось без единого узла значит «урона не меняет» — на полпути её видно не должно быть."""
        table, seen = self.hero(*self.HEROES[0]).arms_at('weapon/', 'Dagger', {}), []
        real = table.measure

        def measure(asks):
            seen.append([k for k, spots in table.points.items() if k.startswith(table.AXIS) and not spots and table.axis(k[1:])])
            return real(asks)
        with mock.patch.object(table, 'measure', measure):
            self.assertTrue(table.moves('phys'))
        self.assertTrue(seen)
        self.assertEqual([x for x in seen if x], [])

    def test_whose_weapon(self):
        """Кинжальным умением лук не бьёт — и таблица лука у такого героя пуста."""
        hero = self.hero(*self.HEROES[0])
        self.assertEqual([hero.arms_at('weapon/', c, {}).wields() for c in ('Dagger', 'Bow')], [True, False])
        self.assertEqual(hero.arms_at('weapon/', 'Bow', {}).worth(self.named['Crude Bow'], 1.0, {}), 0.0)

    def test_the_reference_is_an_ordinary_base(self):
        """Таблицу считают от базы, что падает: кованая или та, которой в игре нет, может быть без физического урона или не знакома счёту."""
        real, made = pobcount.basepick.real, pobcount.basepick.made
        for cls in sorted(weapondmg.classes(self.cat)):
            for level in (1, 4, 20, 45, 66, 100):
                b = pobcount.Count.white(types.SimpleNamespace(cat=self.cat, hero={'level': level}), cls)
                self.assertTrue((real(b) and not made(b)) or not any(map(real, self.of_class(cls))), (cls, level, b['name']))
                self.assertGreater(weapondmg.numbers(b, {})['phys'], 0, (cls, level, b['name']))
            weak = pobcount.Count.white(types.SimpleNamespace(cat=self.cat, hero={'level': 0}), cls)        # герою не по уровню ни одна
            self.assertEqual(weak.get('level') or 1, min((b.get('level') or 1) for b in pobcount.basepick.choice(self.of_class(cls))
                                                         if weapondmg.numbers(b, {})['phys']), cls)


class WholeTest(unittest.TestCase):
    """Середина ступени бывает дробной («65–74%» — 69,5), а в самой игре таких чисел у строки нет, и счёт их не читает: таблица цен спрашивает о соседних
    целых — между ними по прямой."""
    TOPS = {'spell_damage_+%': (40,)}

    def prices(self):
        """(Таблица, о чём она спросила) — у счёта, который дробных чисел не читает: единица строки — процент урона."""
        asked = []

        def many(asks):
            rows = [[nums for nums in (x or {}).values()] for _at, _plus, x in asks]
            asked.extend(nums for row in rows for nums in row)
            return [100.0 + sum(sum(nums) for nums in row if all(v == int(v) for v in nums)) for row in rows]
        return pobcount.Prices(types.SimpleNamespace(tops=self.TOPS, pairs={}, near=frozenset(), way=lambda _key: 1, pair=lambda _duo: None, many=many), {}), asked

    def test_the_middle_is_between_whole_numbers(self):
        for key, nums in (('allies_in_presence_damage_+%', (69.5,)),                # такого аффикса у других вещей нет
                          ('minimum_added_fire maximum_added_fire', (15.0, 23.5)), ('minimum_added_fire maximum_added_fire', (7.5, 13.5)),
                          ('spell_damage_+%', (56.5,)),                             # больше лучшего аффикса других вещей
                          ('minion_skill_gem_level_+', (1.5,)), ('allies_in_presence_damage_+%', (0.5,)), ('allies_in_presence_damage_+%', (-12.5,))):
            table, asked = self.prices()
            self.assertAlmostEqual(table.ratio({key: nums}), 1 + sum(nums) / 100.0, 9, (key, nums))
            self.assertTrue(asked and all(v == int(v) for ask in asked for v in ask), (key, nums, asked))

    def test_a_whole_number_is_asked_itself(self):
        for key, nums, want in (('allies_in_presence_damage_+%', (70,), [(70,)]), ('minion_skill_gem_level_+', (2,), [(2,)]), ('spell_damage_+%', (56,), [(40,), (56,)]),
                                ('spell_damage_+%', (30,), [(20,), (40,)])):
            table, asked = self.prices()
            self.assertAlmostEqual(table.ratio({key: nums}), 1 + sum(nums) / 100.0, 9, key)
            self.assertEqual(asked, want, key)


@unittest.skipUnless(FILES, NO_FILES)
class RealCase(tg.GearCase):
    """Программа с самим счётом: учебный герой с кинжалом и «Ударом гадюки»."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.keeper = pobcount.Keeper(HOME, pobcount.Rules(RULES))

    @classmethod
    def tearDownClass(cls):
        cls.keeper.close()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.app.counter = self.keeper
        self.keeper.ready = self.app._bump
        # на занятой машине счёт открывает героя дольше, чем ждёт окно: здесь ждём, пока откроет, — тесты о самом счёте, не о скорости
        patient = mock.patch.object(pobcount, 'WAIT', 90.0)
        patient.start()
        self.addCleanup(patient.stop)

    def meter_or_none(self):
        """Счёт урона нынешнего героя — когда он готов; None — его нет."""
        until = time.monotonic() + 90
        while time.monotonic() < until:
            with self.app.cond:
                self.app.view('ru')
                if not self.app._counting:
                    return self.app._desk_args['ru'][4].get('meter')
            time.sleep(0.02)
        self.fail('счёт не открыл героя')

    def meter(self):
        m = self.meter_or_none()
        self.assertIsNotNone(m)
        return m


class RealTest(RealCase):
    """Окно F2 и «Крафт» о том, что оружием не бывает."""

    def test_the_row_is_the_answer_of_the_count(self):
        """Перчатки снимают 11 урона и 10% скорости атаки, дают 34% крита — строка окна говорит разницу урона с ними у самого счёта."""
        self.wear(self.gloves(*self.WORN))
        m = self.meter()
        self.assertIsInstance(m.dmg, pobcount.Count)
        row, ln = self.row(self.gloves(*self.NEW, es=50))
        key = next(k for k in m.dmg.worn if k.startswith('gloves'))
        want = m.dmg.damage(swap={key: self.app.copied}) / m.dmg.damage0 - 1
        self.assertEqual(ln['rel'], int(round(100 * want)))
        self.assertLess(want, -0.25)
        self.assertEqual((row['verdict'], [x['id'] for x in row['st']['lines']]), ('worse', [herostats.SURVIVAL, tg.ES, tg.DAMAGE]))

    def test_the_table_of_prices(self):
        """«Крафт» берёт урон вещи из таблицы цен — он тот же, что у счёта, с точностью до процента."""
        self.wear(self.gloves(*self.WORN))
        m = self.meter()
        key = next(k for k in m.dmg.worn if k.startswith('gloves'))
        for mods in (self.NEW, self.WORN[:1], self.WORN + self.NEW, (('IncreasedLife1', 15),)):
            self.assertTrue(self.app.take_copy(self.gloves(*mods), ts=300.0))
            exact, table = m.dps(key, self.app.copied), m.dps(key, self.app.copied, quick=True)
            self.assertAlmostEqual(table / exact, 1.0, delta=0.01, msg=str(mods))

    def test_the_path_hears_what_the_count_hears(self):
        """Счёт пути белых перчаток: о предмете без строк, которых сравнение не слышит, ответы те же, что о нём целиком."""
        self.wear(self.gloves(*self.WORN))
        self.meter()
        core = self.core()
        self.assertIsInstance(core.meter.dmg, pobcount.Count)
        self.check(core, 'gloves', 4)

    def test_a_copy_is_asked_about_beforehand(self):
        """О скопированной вещи счёт спрашивают сразу, пока окно готовит остальное: сравнение берёт готовый ответ о ней, а сам
        ждёт самое большее цену строки — той, что выше лучшего аффикса."""
        self.wear(self.gloves(*self.WORN))
        self.row(self.gloves(('IncreasedLife1', 15)))       # мера этого слота — от прежнего ответа
        self.meter()
        asked, real = [], pobcount.Count._ask

        def ask(count, aims, variants, *more):
            if threading.current_thread() is threading.main_thread():       # из чего урон, счёт спрашивают следом, его потоком (Keeper.tell)
                asked.extend('вещь' for x in variants if any((x.get('swap') or {}).values()))
            return real(count, aims, variants, *more)

        def ahead(count, *what):
            count.ahead(*what)
            asked.append('дальше')
        with mock.patch.object(pobcount.Count, '_ask', ask), mock.patch.object(self.keeper, 'ahead', ahead):
            _row, ln = self.row(self.gloves(*self.NEW, es=50))
        self.assertEqual((asked, ln['delta']), (['вещь', 'дальше'], -1))

    def test_what_the_damage_is_made_of(self):
        """Из чего урон, окно не ждёт: отвечает, а ответит счёт — дорисовывается. Доли — те же, что у прямых вопросов «без одной строки»."""
        self.wear(self.gloves(*self.WORN))
        m = self.meter()
        _row, ln = self.row(self.gloves(('CriticalStrikeChance5', 33), es=55))
        with self.app.cond:
            self.assertTrue(ln.get('of') or self.app._shares_wait)
            self.app.cond.wait_for(lambda: not self.app._shares_wait, 30)
            got = json.loads(self.app.view_json('ru'))['copy']
            worn, new = self.app.run.worn['gloves/']['item'], self.app.copied
        of = next(x for x in got['rows'][0]['st']['lines'] if x['id'] == tg.DAMAGE)['of']
        whole = [m.dps('gloves/', it) for it in (worn, new)]
        less = lambda it, text: m.dps('gloves/', m._less(it, [t for _k, t, _c, _w in m.lines(it) if text in t]))       # noqa: E731
        want = [('Добавляет от 8 до 14 физического урона к атакам', less(worn, 'физического') / whole[0] - 1),
                ('10% повышение скорости атаки', less(worn, 'скорости атаки') / whole[0] - 1),
                ('33% повышение шанса критического удара', whole[1] / less(new, 'критического') - 1)]
        self.assertEqual([(x['text'], x['rel'], x['up']) for x in of], [(t, int(round(100 * x)), x > 0) for t, x in sorted(want, key=lambda x: -abs(x[1]))])

    def test_every_line_that_matters_is_asked(self):
        """Чего счёт не спросил (scan), то урона не меняет — ни одна из строк аффиксов каталога."""
        d = self.meter().dmg
        keys = [k for k in d.reads(sorted(d.tops))]
        asked = d.link.ask('scan', hero=(d.sign, d._question), aims=d.model.aims, fields=pobcount.FIELDS, lines=[list(d.speech.say(k, d.trial(k))) for k in keys])
        asked = {keys[n - 1] for n in asked['hit'] + asked['other']}
        silent = [k for k in keys if k not in asked]
        self.assertGreater(len(silent), 20)
        for k, x in zip(silent, d.many([(None, None, {k: d.trial(k)}) for k in silent])):
            self.assertAlmostEqual(x / d.damage0, 1.0, places=9, msg=k)
        self.assertEqual({k for k in d.tops if d.way(k) > 0} - asked, set())

    def test_what_moves_the_damage(self):
        m = self.meter()
        self.assertEqual([m.live(s) for s in (tg.FLAT, tg.SPEED, tg.LIFE, tg.FIRE)], [1, 1, 0, 0])
        self.assertTrue(m.deals(['critical_strike_chance_+%']))
        self.assertFalse(m.deals(['base_cast_speed_+%']))

    def test_the_count_is_lost_in_the_middle(self):
        """Счёт упал посреди ответа: окно говорит «СЧИТАЮ», процесс поднимается сам, и ответ тот же. Не поднялся — ответ программы без
        счёта: на героя, что меряет упавший, не ссылается ничто."""
        self.wear(self.gloves(*self.WORN))
        self.meter()
        want, _ln = self.row(self.gloves(*self.NEW, es=50))
        self.app.counter = None
        self.app.state_version += 1
        without, _ln = self.row(self.gloves(*self.NEW, es=50))
        self.app.counter = self.keeper

        def fall(times=1):
            """Копия, на первом вопросе о которой процесса счёта уже нет."""
            self.app.state_version += 1
            self.app.view('ru')
            real, left = pobcount.Count.many, [times]

            def many(count, asks):
                if left[0]:
                    left[0] -= 1
                    self.keeper.link.proc.kill()
                    self.keeper.link.proc.wait(5)
                    raise pobcount.Gone('fell')
                return real(count, asks)
            with mock.patch.object(pobcount.Count, 'many', many):
                self.assertTrue(self.app.take_copy(self.gloves(*(self.NEW + (('IncreasedLife1', 10 + times),)), es=50), ts=300.0 + times))
                return self.app.view('ru')['copy']
        tries = self.keeper.link.tries
        self.assertTrue(fall()['pending'])
        self.meter()
        self.assertEqual(self.keeper.link.tries, tries + 1)
        row, ln = self.row(self.gloves(*self.NEW, es=50))
        self.assertEqual((row['verdict'], ln), (want['verdict'], next(x for x in want['st']['lines'] if x['id'] == tg.DAMAGE)))
        try:
            self.keeper.link.tries = pobcount.TRIES
            fall(2)
            self.meter_or_none()
            row, ln = self.row(self.gloves(*self.NEW, es=50))
            self.assertEqual((row['verdict'], ln, str(row['answer'])), (without['verdict'], None, str(without['answer'])))
        finally:
            type(self).keeper = pobcount.Keeper(HOME, pobcount.Rules(RULES))

    def test_an_item_from_another_client(self):
        """Герою всё равно, на каком языке вещь и какой она копией: предмет счёту идёт английскими строками."""
        for look in (tg.short, str):
            self.wear(look(self.gloves(*self.WORN)))
            m = self.meter()
            self.assertEqual(m.dmg.hero['items']['gloves/']['lines'], ['Adds 8 to 14 Physical Damage to Attacks', '10% increased Attack Speed'])
        self.assertIsInstance(geardmg.Meter(m.dmg), geardmg.Meter)


class AdviceTest(RealCase):
    """Куда вложить ресурс (invest): урон героя с улучшенным предметом меряет тот же счёт, что в окне о предмете."""
    CORE, IDOL, POISON = 'Soul Core of Tacati', 'Idol of Thruldana', 'base_poison_effect_+%'

    def advice(self):
        """(счёт урона, герой совета)."""
        m = self.meter()
        return m, self.hero()[0]

    def knife(self, *lines, name='Простой кинжал'):
        """Кинжал с пустым гнездом и строками lines."""
        return tc.item_text('Кинжалы', 'Редкий', 'Проба', name, props=self.DAGGER, ilvl=60, extra=[['Гнезда: S']],
                            mods=['{ Префикс "Проба" (Уровень: 1) }\n' + x for x in lines])

    def test_the_damage_is_that_of_the_window(self):
        """Перчатки снимают 11 урона и 10% скорости атаки, дают 34% крита: урона у совета меньше на столько же, на сколько его
        меньше в окне."""
        self.wear(self.gloves(*self.WORN))
        m, h = self.advice()
        _row, ln = self.row(self.gloves(*self.NEW, es=50))
        key, new = m.dmg.keys['gloves'], self.app.copied
        got = h.effect('gloves', key, new)['damage']
        self.assertAlmostEqual(got, m.dmg.damage(swap={key: new}) / m.dmg.damage0, delta=0.005)
        self.assertAlmostEqual(100 * (got - 1), ln['rel'], delta=1)
        self.assertNotAlmostEqual(got, h.damage({key: new}) / h.damage0, delta=0.01)       # прежний счёт сказал бы своё
        self.assertAlmostEqual(h.effect('gloves', key, m.dmg.item_at(key))['damage'], 1.0)
        self.assertLess(h.effect('gloves', key, None)['damage'], 1.0)

    def test_the_words_of_the_answer(self):
        """Точильный камень: качество кинжала поднимает его урон — в строке места число полного счёта, а не таблицы цен, по
        которой места сравнивают: качества самого предмета та не видит."""
        self.wear(self.knife())
        m, _h = self.advice()
        key = m.dmg.keys['weapon']
        by = 100 * (m.dmg.damage(swap={key: tg.ti.invest.with_quality(self.cat, m.dmg.item_at(key))}) / m.dmg.damage0 - 1)
        got = self.ask("Blacksmith's Whetstone")
        self.assertEqual(got['rows'][0]['value'], 'урон %+d%%' % tg.ti.invest.whole(by))
        self.assertGreater(by, 15)

    def test_the_craft_page_says_the_same(self):
        """«Крафт» судит о надетом тем же числом, что и окно. Таблица цен, по которой он выбирает из всего, что падает, ошиблась в ту
        или другую сторону — слово говорит полный счёт."""
        self.enterContext(mock.patch.object(tg.ti.invest.Invest, 'off', lambda _inv, _o: False))       # «кинжал лучше заменить» — не о том
        self.wear(self.knife())
        m, h = self.advice()
        key, stone, real = m.dmg.keys['weapon'], "Blacksmith's Whetstone", geardmg.Meter.dps
        new = tg.ti.invest.with_quality(self.cat, m.dmg.item_at(key))
        polished = lambda it: (self.props(it).get('quality') or 0) > 0        # noqa: E731
        for table, full in ((1.5, 1.01), (1.01, 1.5)):
            def dps(m_, k, it, cut=None, rest=None, dex=None, plus=None, quick=False):
                return m.dmg.damage0 * (table if quick else full) if polished(it) else real(m_, k, it, cut, rest, dex, plus, quick)       # noqa: B023
            with mock.patch.object(geardmg.Meter, 'dps', dps):
                self.assertAlmostEqual(h.effect('weapon', key, new)['damage'], table)
                measure = tg.ti.invest.Measure(h)
                measure.known = {stone: measure.known[stone]}
                step, why = measure.best(key)
                by = 'урон %+d%%' % tg.ti.invest.whole(100 * (full - 1))
                self.assertEqual((step['uses'], step['label'], bool(why), bool(measure.small(key, stone))), ([stone], by, full < 1.1, full < 1.1))

    def props(self, item):
        return (tg.ti.itemstats.passport(self.cat, item) or {}).get('props') or {}

    def test_what_only_the_count_knows(self):
        """Ядро душ усиливает отравление, а «Удар гадюки» им и бьёт: прежний счёт этой строки не знал. Идол даёт ещё одно
        отравление и замедляет их: чего программа не знала, она не брала, — теперь это посчитано."""
        self.wear(self.knife())
        m, h = self.advice()
        key = m.dmg.keys['weapon']
        item = m.dmg.item_at(key)
        self.assertTrue(h.told(self.POISON) and h.touches({'st': [[self.POISON, 25, 25]]}, 'Dagger'))
        self.assertFalse(h.touches({'st': [['base_bleeding_effect_+%', 25, 25]]}, 'Dagger') or h.touches({'st': [[self.POISON, 25, 25]]}, 'Bow'))
        inv = tg.ti.invest.Invest(h, tg.ti.resource(self.cat, self.CORE))
        self.assertEqual((inv.dark(self.CORE, item), inv.dark(self.IDOL, item)), ([], []))
        o = inv.rune_on('weapon', key, item, item, [self.CORE])
        self.assertAlmostEqual(o['mid']['damage'], m.dmg.damage(swap={key: o['mid']['new']}) / m.dmg.damage0, delta=0.05)
        self.assertGreater(o['mid']['damage'], 1.1)
        h.meter = None                      # прежний счёт
        self.assertEqual((inv.dark(self.CORE, item), min(inv.dark(self.IDOL, item)) < 0), ([25], True))
        self.assertEqual(inv.rune_on('weapon', key, item, item, [self.CORE])['mid']['damage'], 1.0)

    def test_a_place_it_does_not_judge(self):
        """Чем герой не бьёт, о том счёт не судит: урон с другим таким оружием — по прежнему счёту, а не «нет урона»."""
        self.wear(self.knife())
        m, h = self.advice()
        key = m.dmg.keys['weapon']
        new = tg.ti.invest.with_quality(self.cat, m.dmg.item_at(key))
        with mock.patch.object(geardmg.Meter, 'on', lambda _m, k, classes=(): k != key):
            got = h.effect('weapon', key, new)['damage']
        self.assertEqual(got, h.damage({key: new}, dex=h.now['dex']) / h.damage0)
        self.assertGreater(got, 1.0)

    def test_an_item_it_cannot_open(self):
        """Базы предмета счёт не знает — урон с ним по прежнему счёту. Чары предмета срабатывают сами, и больше урона с ним или
        меньше, зависит от того, как часто, — ни прибавки, ни потери."""
        self.wear(self.knife())
        m, h = self.advice()
        key = m.dmg.keys['weapon']
        new, real = tg.ti.invest.with_quality(self.cat, m.dmg.item_at(key)), geardmg.Meter.dps
        for with_new, want in ((None, h.damage({key: new}, dex=h.now['dex']) / h.damage0), (pobcount.Dealt(m.dmg.damage0 * 0.9, {'Spark': m.dmg.damage0}), 1.0)):
            with mock.patch.object(geardmg.Meter, 'dps', lambda m_, k, it, *a, **kw: with_new if it is new else real(m_, k, it, *a, **kw)):     # noqa: B023
                self.assertEqual(h.effect('weapon', key, new)['damage'], want)


class TamedTest(RealCase):
    """Приручённые звери, которых Path of Building не знает, — весь путь: цель плана, каталог, счёт, слова окна."""
    goals = tg.ti.GOALS + [{'id': 'skill-' + key, 'kind': 'skill', 'group': 'Навыки', 'gemFrom': 5, 'title': 'Компаньон: Зверь (Companion: %s)' % name}
                           for key, name in (('siro', 'Siro, the Tortured Beast'), ('rhoa', 'Albino Rhoa'))]

    def test_whom_the_hero_tamed(self):
        """Зверь, чьи числа есть в таблицах игры, — в «Уроне героя»; чьих ударов в данных нет — назван, и число он не меняет."""
        self.wear(self.gloves(*self.WORN))
        m = self.meter()
        alone = m.dmg.damage0
        self.assertEqual((m.dmg.by, m.dmg.without, m.note), ('attack', (), ''))
        self.assertTrue(self.app.mark('skill-siro', 1))
        m = self.meter()
        with_siro = m.dmg.damage0
        self.assertEqual((m.dmg.by, m.dmg.without, m.note), ('minion', (), ''))
        self.assertGreater(with_siro, alone)
        self.assertTrue(self.app.mark('skill-rhoa', 1))
        m = self.meter()
        self.assertEqual((m.dmg.by, m.dmg.damage0, i18n.to(m.note, 'ru', None)), ('minion', with_siro, 'без «Компаньон: Зверь»'))
        self.assertEqual(json.loads(self.app.view_json('ru'))['bz']['without'], 'программа не знает урона «Компаньон: Зверь»')

    def test_a_resource_for_a_hero_of_beasts(self):
        """Урон героя — зверь, и кинжал ему ни к чему: точильный камень ему не нужен. Прежний счёт урона такого героя не видел."""
        self.assertTrue(self.app.mark('skill-viper', 0) and self.app.mark('skill-siro', 1))
        m, (h, _view) = self.meter(), self.hero()
        self.assertEqual((h.damage0, h.hurts, m.dmg.by), (0, True, 'minion'))
        got = self.ask("Blacksmith's Whetstone")
        self.assertEqual((got['verdict'], got['why'], got['rows']), ('needless', 'герою ничего не даёт', []))


class RaisedTest(RealCase):
    """Камень умения другого уровня: на сколько сильнее станет сам герой, а не его умение."""
    goals = tg.ti.GOALS + [{'id': 'skill-' + key, 'kind': 'skill', 'group': 'Навыки', 'gemFrom': 5, 'title': 'Компаньон: Зверь (Companion: %s)' % name}
                           for key, name in (('siro', 'Siro, the Tortured Beast'), ('boar', 'Diretusk Boar'))]

    def setUp(self):
        super().setUp()
        for goal, how in (('skill-siro', 1), ('skill-boar', 1), ('skill-shroud', 2), ('skill-jagged', 2)):
            self.assertTrue(self.app.mark(goal, how))
        self.wear(self.gloves(*self.WORN))
        self.dmg = self.meter().dmg
        self.no = {s.get('monster') or s['gem']: n for n, s in enumerate(self.dmg.hero['skills'])}

    def real(self, no, level):
        """Тот же герой, у которого камень уже такого уровня, — счётом с начала."""
        d, hero = self.dmg, json.loads(json.dumps(self.dmg.hero))
        hero['skills'][no]['level'] = level
        return pobcount.Count(d.link, d.rules, hero, d.cat, d.speech).damage0 / d.damage0

    def test_it_is_the_hero_with_that_gem(self):
        """Два «Компаньона» — один камень «Приручение зверя», и доля у каждого своя: прибавка — та, с какой счёт откроет такого героя."""
        asks = [(self.no[name], 9) for name in ('Siro, the Tortured Beast', 'Diretusk Boar', 'SkillGemViperStrike')]
        got = [x and x[0] for x in self.dmg.raised(asks)]
        self.assertTrue(all(got) and len({round(x, 6) for x in got}) == 3, got)
        for (no, level), k in zip(asks, got):
            self.assertAlmostEqual(k, self.real(no, level), places=5)
        self.assertEqual(self.dmg.raised([(asks[0][0], self.dmg.hero['skills'][asks[0][0]]['level'])]), [None])      # тот же уровень
        parts = [self.dmg.part(no) for no, _level in asks]
        self.assertAlmostEqual(sum(parts), 1.0, places=5)
        self.assertIsNone(self.dmg.part(self.no['SkillGemShroud']))

    def test_a_skill_beside_the_damage_of_the_hero(self):
        """Рой автора даёт полпроцента урона героя и в число окна не входит, а бьёт сам: его уровень — прибавкой к этому числу, на долю роя."""
        d, no = self.dmg, self.no['Diretusk Boar']
        whole = d.raised([(no, 9)])[0][0] - 1
        part, d.model = d.part(no), pobcount.Model.best([s for s in d.seen['skills'] if d.skill_no(s) != no], d.rules, lambda aims: d._ask(aims, [{}])[0]['got'])
        self.assertNotIn(no, d.mine())
        self.assertIsNone(d.part(no))
        self.assertAlmostEqual(d.raised([(no, 9)])[0][0] - 1, whole, places=5)
        self.assertGreater(whole, part)

    def test_the_window_counts_the_hero(self):
        """Окно о неогранённом камне: первым — тот, чей уровень даст герою больше; число — его прибавка, у каждого зверя своя. «Покрова» счёт не
        видит — он ниже и без процента."""
        got = self.ask('Uncut Skill Gem (Level 9)', 9)
        ups = {name: 100 * (self.dmg.raised([(self.no[name], 9)])[0][0] - 1) for name in ('Siro, the Tortured Beast', 'Diretusk Boar', 'SkillGemViperStrike')}
        best = sorted(ups.values(), reverse=True)
        self.assertEqual([r['value'] for r in got['rows']], ['урон %+d%%' % tg.ti.invest.whole(x) for x in best])
        h, view = self.hero()
        inv = tg.ti.invest.Invest(h, tg.ti.resource(self.cat, 'Uncut Skill Gem (Level 9)', 9), view)
        shroud = next(s for s in inv.skills() if s['key'] == 'SkillGemShroud')
        self.assertEqual((inv.level_up(shroud, 9).keys(), h.raised([(shroud, 9)])), ({'grows'}, [None]))

    def test_a_skill_only_the_older_count_knows(self):
        """«Зазубренная кромка» убийцы усиливает атаки, а Path of Building её не знает: прибавку даёт прежний счёт, но только его умениям —
        на долю «Удара гадюки» в уроне героя; зверям она ни к чему."""
        h, view = self.hero()
        inv = tg.ti.invest.Invest(h, tg.ti.resource(self.cat, 'Uncut Spirit Gem (Level 9)', 9), view)
        edge = next(s for s in inv.skills() if s['key'] == 'SkillGemJaggedEdge')
        self.assertEqual(self.dmg.raised([(self.no['SkillGemJaggedEdge'], 9)]), [None])
        got, meter = h.raised([(edge, 9)])[0]['damage'], h.meter
        h.meter = None
        alone = h.raised([(edge, 9)])[0]['damage']
        self.assertGreater(alone[1], alone[0])
        part = meter.dmg.part(self.no['SkillGemViperStrike'])
        for x, y in zip(got, alone):
            self.assertAlmostEqual(x - 1, (y - 1) * part, places=6)

    def test_the_guard_of_the_hero(self):
        """Числа защиты приходят тем же вопросом; их перемена меняет выживаемость героя, а не урон."""
        h = self.hero()[0]
        one = {'Evasion': (100.0, 130.0)}
        self.assertEqual((h.guarded({}), h.guarded({'Life': (500.0, 500.0)})), (1.0, 1.0))
        tot = dict(h.now, evasion=h.now['evasion'] * 1.3)
        self.assertAlmostEqual(h.guarded(one), h.defence(tg.ti.invest.Totals(tot, h.caps)))
        self.assertGreater(h.guarded(one), 1.0)
        self.assertGreater(h.guarded({'FireResistTotal': (10.0, 30.0)}), 1.0)
        ask = self.dmg._ask(self.dmg.model.aims[:1], [{}], more=pobcount.GUARD)[0]['got'][0]['hero']
        self.assertEqual(len(ask), len(pobcount.FIELDS) + len(pobcount.GUARD))
        self.assertGreater(dict(zip(pobcount.GUARD, ask[len(pobcount.FIELDS):]))['Life'], 0)

    def test_a_support_gem_too(self):
        """Камень поддержки усиливает умение, а окно говорит о герое: прибавка — на долю умения в его уроне."""
        h, view = self.hero()
        inv = tg.ti.invest.Invest(h, tg.ti.resource(self.cat, 'Uncut Support Gem (Level 1)', 1), view)
        viper = next(s for s in inv.skills() if s['key'] == 'SkillGemViperStrike')
        meter, h.meter = h.meter, None
        rows = ((k, inv.with_support(viper, k)) for k, g in self.cat['gems'].items() if g.get('type') == 'support')
        new, whole = next((k, x) for k, x in rows if x and x > 0.15)        # самому умению; у прежнего счёта других ударов героя нет
        h.meter = meter
        self.assertAlmostEqual(inv.with_support(viper, new), whole * meter.dmg.part(self.no['SkillGemViperStrike']), places=6)


class ArmsTest(RealCase):
    """Оружие, которым герой бьёт: в окне его меряет сам счёт, в «Крафте» — таблица оружия (pobcount.Arms). В руках — два разных кинжала."""
    ACCURACY, PCT, SPEED = 'local_accuracy_rating', 'local_physical_damage', 'local_attack_speed'
    slots = [dict(tg.SLOTS[0], hand='main'), dict(tg.SLOTS[0], id='offhand', name='Вторая рука', hand='off')] + tg.SLOTS[1:]
    stages = [dict(tg.GearCase.stages[0], stats=tg.lists(add=(tg.LIFE, PCT, SPEED), tie=(ACCURACY,)))]
    MANY = 'LocalIncreasedPhysicalDamagePercent%d'
    WORN = (MANY % 4, ('LocalIncreasedCriticalStrikeChance6', 38), ('LocalCriticalMultiplier6', 25))

    def setUp(self):
        super().setUp()
        self.wear(self.knife(*self.WORN), 'weapon')
        self.wear(self.knife(self.MANY % 3), 'offhand')

    def knife(self, *mods, name='Простой кинжал', rarity='Редкий'):
        """Кинжал с теми числами, какие у него пишет игра: mods — (свойство игры, число), само свойство или готовые строки текста."""
        rows = [tc.mod_text(self.cat, *m) if isinstance(m, tuple) else tc.mod_text(self.cat, m) if m[0] != '{' else m for m in mods]
        text = lambda props: tc.item_text('Кинжалы', rarity, 'Проба', name, props=props, mods=rows, ilvl=60)       # noqa: E731
        item = itemcopy.identify(self.cat, itemcopy.parse(text(self.DAGGER)))
        now = weapondmg.count(weapondmg.white_of(herostats.item_base(self.cat, item)), itemstats.passport(self.cat, item)[weapondmg.KEY]['add'])
        return text(['Физический урон: %d-%d (augmented)' % tuple(now['dmg']['phys']), self.DAGGER[1],
                     ('Атак в секунду: %.2f (augmented)' % now['aps']).replace('.', ',')])

    def swapped(self, m, slot='weapon'):
        """Во сколько раз больше урона у героя, когда на месте слота скопированная вещь, — ответ самого счёта."""
        return m.dmg.damage(swap={m.dmg.keys[slot]: self.app.copied}) / m.dmg.damage0

    def test_the_damage_of_the_hero_is_the_row(self):
        """Строка урона у кинжала одна — «Урон героя», и процент её — у счёта. Урон самого оружия вырос, а герой без крита бьёт слабее — кинжал
        хуже."""
        m = self.meter()
        for slot, mods, verdict in (('weapon', (self.MANY % 8,) + self.WORN[1:], 'better'), ('weapon', (self.MANY % 5,), 'worse'), ('offhand', (self.MANY % 8,), 'better')):
            row, ln = self.row(self.knife(*mods).replace('Проба', 'Находка'), slot=slot)          # с именем надетого была бы им же (itemcopy.reworked)
            self.assertEqual((ln['rel'], row['verdict'], [x['short'] for x in row['st']['lines']]),
                             (int(round(100 * (self.swapped(m, slot) - 1))), verdict, ['Урон героя']), (slot, mods))
        self.assertTrue(self.app.take_copy(self.knife(self.MANY % 5).replace('Проба', 'Находка'), ts=300.0))
        worn, new = ((itemstats.passport(self.cat, x) or {})[weapondmg.KEY] for x in (m.dmg.item_at(m.dmg.keys['weapon']), self.app.copied))
        self.assertGreater(weapondmg.number(new, ('phys',)), weapondmg.number(worn, ('phys',)))

    def test_a_node_from_the_amulet_is_a_node(self):
        """Узел, которым зачаруют амулет (Count.grown): урона герою прибавит столько же, сколько строка узла на самой вещи; узла, что герою ничего не
        даёт, счёт не видит."""
        m = self.meter()
        geo = json.loads((Path(HERE) / 'static' / 'tree.json').read_text(encoding='utf-8'))
        values = json.loads((Path(HERE) / 'static' / 'treevalues.json').read_text(encoding='utf-8'))
        nid = next(n for n in sorted(geo['anoint']['nodes']) if {x[0] for x in values.get(n) or ()} == {'base_critical_strike_multiplier_+', 'critical_strike_chance_+%'})
        plus = {code: v for code, v in values[nid]}
        got, none = m.dmg.grown([(nid,), ('no_such_node',)])
        self.assertAlmostEqual(got[0], m.dmg.damage(plus=plus) / m.dmg.damage0, places=2)
        self.assertNotAlmostEqual(got[0], 1.0, places=2)
        self.assertIsNone(none)

    def test_the_base_and_the_quality_are_parts_too(self):
        """Разницу урона у оружия дают и его база, и качество: в расшифровке они есть — сменили только их и спросили заново. База та же —
        её части нет; у перчаток нет ни той, ни другой."""
        better = lambda text, n: text.replace('Физический урон', 'Качество: +%d%% (augmented)\nФизический урон' % n)                # noqa: E731
        m, worn = self.meter(), self.app.run.worn['weapon/']['item']
        text = better(self.knife(self.MANY % 8, *self.WORN[1:], name='Нож с гравировкой'), 20).replace('Проба', 'Находка')

        def parts(new, slot='weapon'):
            with self.app.cond:
                _row, ln = self.row(new, slot=slot)
                self.app.cond.wait_for(lambda: not self.app._shares_wait, 30)
                got = json.loads(self.app.view_json('ru'))['copy']
            row = next(r for r in got['rows'] if r['slot'] == slot)
            return [(x['text'], x['rel'], x['up']) for x in next(x for x in row['st']['lines'] if x['id'] == tg.DAMAGE)['of']], ln
        of, ln = parts(text)
        new, said = self.app.copied, m.dmg.said
        less = lambda **more: m.dmg.damage(swap={'weapon/': pobcount.Twin(said(worn), **more)}) / m.dmg.damage(swap={'weapon/': worn}) - 1       # noqa: E731
        want = {'база: Простой кинжал → Нож с гравировкой': less(base=said(new)['base']), 'качество 0 → 20%': less(quality=20)}
        self.assertEqual({t: n for t, n, _up in of if t in want}, {t: int(round(100 * x)) for t, x in want.items()})
        self.assertTrue(all(x > .05 for x in want.values()), want)
        self.assertEqual((len(of), all(up for _t, _n, up in of)), (3, True))
        self.assertGreater(ln['rel'], max(n for _t, n, _up in of))
        of, _ln = parts(self.knife(self.MANY % 8, *self.WORN[1:]).replace('Проба', 'Находка'))
        self.assertEqual([t.split(' ', 3)[-1] for t, _n, _up in of], ['увеличение физического урона'])
        of, _ln = parts(self.gloves(*self.NEW, es=50), 'gloves')
        self.assertEqual([t for t, _n, _up in of if 'база' in t or 'качество' in t], [])

    def test_whose_weapon_it_is(self):
        """Главное умение героя бьёт кинжалом. С луком вместо него урона нет — это решает; а когда план в этой руке ждёт уже лук, а не
        кинжал, лук судят своими свойствами: с ним сменится и умение. При прежнем счёте урона так судят любое оружие."""
        m = self.meter()
        key = m.dmg.keys['weapon']
        self.assertEqual([m.wields(key, c) for c in ('Dagger', 'Bow', 'Wand', 'Sceptre')], [True, False, False, False])
        self.assertEqual([m.on(key, (c,)) for c in ('Dagger', 'Bow', 'Shield')], [True, False, True])
        self.assertEqual([m.judges(key, 'Dagger', 'Bow', waits) for waits in ((), {'Bow'}, {'Bow', 'Dagger'}, {'Sceptre'})], [True, False, True, True])
        self.assertEqual([m.judges(key, 'Bow', c) for c in ('Bow', 'Dagger')], [False, False])
        old = geardmg.Meter(self.app._dmg[1] and tg.geardmg.Own(self.app._gear[1]))
        self.assertEqual((old.wields(key, 'Dagger'), old.judges(key, 'Dagger', 'Bow')), (False, False))

    def test_what_a_foreign_weapon_gives(self):
        """Оружие, которым он не бьёт, урону героя не даёт ничего: его строк «Крафт» уроном не считает — ни своих, ни героя."""
        m, crit = self.meter(), 'critical_strike_chance_+%'
        self.assertEqual([m.deals([x], cls) for cls in ('Dagger', 'Bow', 'Ring', None) for x in (self.PCT + '_+%', crit)],
                         [True, True, False, False, False, True, True, True])
        self.assertTrue(self.app.take_copy(self.knife((self.MANY % 5)), ts=300.0))
        mine, line = self.app.copied, self.app.copied['mods'][0]
        self.assertEqual([(m.hears(it, line), m.deals_on(it, line)) for it in (mine, dict(mine, cls_id='Bow'))], [(True, True), (False, False)])

    def test_the_real_item_of_the_table(self):
        """Таблицу поправляют по той настоящей вещи, из которой сделана новая. С другим кинжалом у неё ничего общего — по нему не
        поправляют; кинжал, чей урон — в словах, каких таблица не знает, о ней не говорит ничего."""
        m = self.meter()
        key = m.dmg.keys['weapon']
        worn, other = m.dmg.item_at(key), m.dmg.item_at(m.dmg.keys['offhand'])
        self.assertTrue(self.app.take_copy(self.knife(('LocalIncreasedAccuracy5', 130), *self.WORN), ts=300.0))
        made = self.app.copied
        self.assertTrue(self.app.take_copy(self.knife(('LocalIncreasedAccuracy5', 130)), ts=310.0))
        strange = self.app.copied
        m.pin([worn, other])
        self.assertIs(m._real(key, made, 'bare'), worn)
        twin = dict(worn, base_en='Skinning Knife')     # с теми же строками, но на другой базе
        m.pin([twin, worn])
        self.assertEqual([m._real(key, dict(made, base_en=en), 'bare') is x for en, x in (('Simple Dagger', worn), ('Skinning Knife', twin))], [True, True])
        m.pin([worn, other])
        self.assertIsNone(m._real(key, strange, 'bare'))
        self.assertAlmostEqual(m.dps(key, strange, 'bare', quick=True), m._guess(key, strange, 'bare', {}))
        real = geardmg.Meter._priced
        with mock.patch.object(geardmg.Meter, '_priced', lambda m_, it, cut: it is not worn and real(m_, it, cut)):
            m.pin([worn])
            self.assertIsNone(m._real(key, made, 'bare'))

    def test_a_new_hero_is_not_kept_waiting(self):
        """Герой сменился: таблицы ему меряет поток счёта, а не окно — о настоящих вещах (pin) окно счёт ни о чём не спрашивает."""
        m, asked, real, window = self.meter(), [], pobcount.Count.many, threading.get_ident()
        fresh = geardmg.Meter(m.dmg, m.apart)

        def many(count, asks):
            asked.extend(asks if threading.get_ident() == window else ())
            return real(count, asks)
        m.dmg._tables.clear()           # герой новый: таблиц ему ещё не мерили
        with mock.patch.object(pobcount.Count, 'many', many):
            fresh.pin([e['item'] for e in m.dmg.worn.values() if e.get('item')])
        self.assertEqual((asked, len(fresh._pins) > 1), ([], True))

    def test_accuracy_he_does_not_need(self):
        """Меткости не хватает — она внутри урона героя. Хватает (перчатки) — урона не прибавит, и строка её — мелочь; без этого правила
        была бы заметной: «если остальное равно» у плана — она. Ответа она не меняет: урон героя прежний."""
        new = self.knife(*self.WORN, ('LocalIncreasedAccuracy5', 130)).replace('Проба', 'Находка')
        self.assertEqual([self.meter().idle(s) for s in (self.ACCURACY, self.PCT, self.SPEED, tg.LIFE)], [False] * 4)
        self.assertGreater(self.row(new, slot='weapon')[1]['rel'], 0)
        self.wear(self.gloves(('IncreasedAccuracy5', 4000)), 'gloves')
        m = self.meter()
        self.assertEqual([m.idle(s) for s in (self.ACCURACY, self.PCT, self.SPEED, tg.LIFE)], [True, False, False, False])
        row, ln = self.row(new, slot='weapon')
        seen = lambda r: (r['verdict'], [(x['id'], x['group'], x['delta'] > 0, x['minor']) for x in r['st']['lines']])      # noqa: E731
        self.assertEqual((seen(row), ln), (('same', [(self.ACCURACY, 'tie', True, True)]), None))
        self.assertAlmostEqual(self.swapped(m), 1.0, places=9)
        with mock.patch.object(geardmg.Meter, 'idle', lambda _m, _sid: False):
            self.app.state_version += 1
            self.assertEqual(seen(self.row(new, slot='weapon')[0]), ('same', [(self.ACCURACY, 'tie', True, False)]))

    def test_critical_chance_of_a_unique_weapon(self):
        """«+8% к шансу критического удара» уникального кинжала — свойство самого оружия: оно внутри урона героя, а не «не в счёт»."""
        m = self.meter()
        line = self.cat['lang']['ru']['stats']['local_critical_strike_chance']
        text = (line[0] if isinstance(line, list) else line).replace('#', '8')
        self.assertTrue(self.app.take_copy(self.knife('{ Уникальное свойство }\n' + text, rarity='Уникальный'), ts=300.0))
        self.assertEqual(m.codes(self.app.copied), {weapondmg.CRIT_ADD: 8})
        self.assertEqual(m.told([(self.app.copied, 'bare', m.dmg.keys['weapon'], None)])['lines'], [text])

    def test_the_path_of_a_weapon(self):
        """Счёт пути белого кинжала каждой руки: ответы по строкам — те же, что о предметах целиком, а урон в них — из таблицы."""
        self.meter()
        for slot in ('weapon', 'offhand'):
            core = self.core()
            with mock.patch.object(pobcount.Arms, 'worth', autospec=True, side_effect=pobcount.Arms.worth) as asked:
                self.check(core, slot, 6)
            self.assertGreater(asked.call_count, 100, slot)

    def test_the_record_goes_from_item_to_item(self):
        """Числа оружия «Крафт» передаёт от предмета к предмету (Desk.arm_as) — они те же, что прочитал бы сам предмет."""
        self.meter()
        core, given, real = self.core(), [], tc.craftdesk.Desk.arm_as

        def arm_as(desk, item, rec):
            real(desk, item, rec)
            given.append((item, rec))
        with mock.patch.object(tc.craftdesk.Desk, 'arm_as', arm_as):
            self.path(core, 'weapon')
        self.assertGreater(len(given), 50)
        for item, rec in given[::3]:
            own = itemstats.passport(self.cat, item)[weapondmg.KEY]
            self.assertEqual([rec[x] for x in ('dmg', 'white', 'q')], [own[x] for x in ('dmg', 'white', 'q')])
            self.assertAlmostEqual(rec['aps'], own['aps'], places=3)          # в подсказке атак в секунду — с четырьмя знаками


class HandsTest(RealCase):
    """Герой бьёт не тем, что в главной руке, или не одним им: щитом; копьём, рядом с которым скипетр."""
    ARM = 'weapon_damage'
    slots = [dict(tg.SLOTS[0], hand='main', classes=['Dagger', 'One Hand Mace', 'Spear']),
             dict(tg.SLOTS[0], id='offhand', name='Вторая рука', hand='off', classes=['TowerShield', 'Sceptre'])] + tg.SLOTS[1:]
    stages = [dict(tg.GearCase.stages[0], stats=tg.lists(add=(tg.LIFE, 'local_physical_damage')))]
    goals = tg.ti.GOALS + [{'id': 'skill-shield', 'kind': 'skill', 'group': 'Навыки', 'title': 'Рывок со щитом (Shield Charge)', 'gemFrom': 1},
                           {'id': 'skill-spear', 'kind': 'skill', 'group': 'Навыки', 'title': 'Вихревой удар (Whirling Slash)', 'gemFrom': 1}]

    def item(self, cls, name, props, *mods):
        return tc.item_text(cls, 'Редкий', 'Проба', name, props=props, mods=[tc.mod_text(self.cat, *m) if isinstance(m, tuple) else m for m in mods], ilvl=60)

    def mace(self, low, high, *mods):
        return self.item('Одноручные булавы', 'Шестопёр', ['Физический урон: %d-%d' % (low, high), 'Шанс критического удара: 5,00%', 'Атак в секунду: 1,45'], *mods)

    def told(self, text, slot):
        """(ответ окна, что решило, [(строка, процент, группа)]); процент урона героя — тот, что у самого счёта."""
        m = self.meter()
        row, ln = self.row(text, slot=slot)
        if ln:
            self.assertEqual(ln['rel'], int(round(100 * (m.dmg.damage(swap={m.dmg.keys[slot]: self.app.copied}) / m.dmg.damage0 - 1))))
        return row['verdict'], (row['st']['by'] or {}).get('id'), [(x['id'], x.get('rel'), x['group']) for x in row['st']['lines']]

    def test_a_hero_who_hits_with_a_shield(self):
        """«Рывок со щитом»: щит меряют уроном героя. Сколько урона у булавы, этому умению всё равно — «Урон оружия» остаётся строкой «если
        остальное равно» и слова не меняет: урон героя прежний."""
        shield = lambda *mods: self.item('Ростовые щиты', 'Расписной ростовой щит', ['Шанс заблокировать удар: 26%', 'Броня: 33'], *mods)      # noqa: E731
        self.assertTrue(self.app.mark('skill-shield', 2))
        self.wear(self.mace(12, 18), 'weapon')
        self.wear(shield(), 'offhand')
        m = self.meter()
        self.assertEqual((m.wields(m.dmg.keys['weapon'], 'One Hand Mace'), m.idle(self.ARM), m.idle(tg.LIFE)), (True, True, False))
        self.assertEqual(self.told(self.mace(24, 36, ('LocalIncreasedPhysicalDamagePercent4', 100)), 'weapon'), ('same', None, [(self.ARM, 100, 'tie')]))
        verdict, by, lines = self.told(self.mace(9, 13, ('JewelPhysicalDamage', 12)), 'weapon')
        self.assertEqual((verdict, by, [(sid, rel > 0, grp) for sid, rel, grp in lines]), ('better', tg.DAMAGE, [(tg.DAMAGE, True, 'sum'), (self.ARM, False, 'tie')]))
        self.assertEqual(self.told(shield(('LocalIncreasedPhysicalDamageReductionRatingPercent3', 40)), 'offhand')[:2], ('better', tg.DAMAGE))
        self.check(self.core(), 'weapon', 3)

    def test_a_weapon_the_skill_does_not_use(self):
        """«Удар гадюки» бьёт кинжалом. Копьё в десять раз сильнее кинжала оставит героя без урона: окно так и пишет, и «Крафт» тоже."""
        spear = self.item('Копья', 'Охотничье копьё', ['Физический урон: 90-190', 'Шанс критического удара: 5,00%', 'Атак в секунду: 1,60'],
                          ('LocalIncreasedPhysicalDamagePercent8', 170), ('IncreasedLife3', 40))
        self.assertEqual(self.told(spear, 'weapon')[:2], ('worse', tg.DAMAGE))
        row, ln = self.row(spear, slot='weapon')
        self.assertEqual((ln['new'], ln['rel'], ln['stops'], row['answer']['kind']), (0, -100, True, 'sell'))
        core = self.core()
        key, worn, dagger = self.place(core, 'weapon')
        white, full = dict(core.d.white_of('Hunting Spear', core.d.ilvl), advanced=True), self.whole(core)
        for it in (white, self.app.copied):
            self.assertEqual([c.versus('weapon', key, it, worn) for c in (core, full)], ['worse'] * 2)
        got = [craftpath.chance(core, 'weapon', key, x, worn) for x in (white, dagger)]
        self.assertEqual([(x['p'] > 0, x['why']) for x in got], [(False, 'potential'), (True, None)])

    def test_a_sceptre_beside_a_spear(self):
        """Своего урона у скипетра нет, а герою с копьём его строки урон дают — рядом с копьём его меряют уроном героя, вместо копья — нет.
        Умение, которое дарит этот скипетр, — аура: бить вместо героя некому."""
        extra = self.cat['lang']['ru']['stats']['non_skill_base_all_damage_%_to_gain_as_fire'][0].replace('#', '25')
        sceptre = lambda *lines: self.item('Скипетры', 'Скипетр стоика', ['Дух: 100'], *('{ Префикс "Проба" (Уровень: 1) }\n' + x for x in lines))      # noqa: E731
        for goal, how in (('skill-viper', 0), ('skill-spear', 2)):
            self.assertTrue(self.app.mark(goal, how))
        self.wear(self.item('Копья', 'Охотничье копьё', ['Физический урон: 10-19', 'Шанс критического удара: 5,00%', 'Атак в секунду: 1,60']), 'weapon')
        self.wear(sceptre(), 'offhand')
        m = self.meter()
        self.assertEqual([m.on(m.dmg.keys[slot], ('Sceptre',)) for slot in ('offhand', 'weapon')], [True, False])
        verdict, by, lines = self.told(sceptre(extra), 'offhand')
        self.assertEqual((verdict, by, [(sid, rel > 25) for sid, rel, _grp in lines]), ('better', tg.DAMAGE, [(tg.DAMAGE, True)]))
        self.wear(sceptre(extra), 'offhand')
        self.assertEqual(self.told(sceptre('+5 к силе'), 'offhand')[:2], ('worse', tg.DAMAGE))


class BareTest(RealCase):
    """Герой бьёт голыми руками: узел «Техника пустых ладоней» взят, в руках ничего нет."""
    slots = [dict(tg.SLOTS[0], hand='main', classes=['Warstaff', 'Bow', 'Dagger'], gear='Warstaff'),
             {'id': 'offhand', 'name': 'Вторая рука', 'hand': 'off', 'classes': ['TowerShield']}] + tg.SLOTS[1:]
    stages, item = HandsTest.stages, HandsTest.item
    goals = tg.ti.GOALS + [{'id': 'skill-ice', 'kind': 'skill', 'group': 'Навыки', 'title': 'Ледяной удар (Ice Strike)', 'gemFrom': 1}]
    log_text = tg.ti.LOG + ('2026/12/20 21:11:30 1 a [INFO Client 1] Successfully allocated passive skill id: '
                            'passive_keystone_hollow_palm_technique, name: Проба\n')
    BETTER = 'пустой слот лучше'

    def setUp(self):
        super().setUp()
        self.app.run.worn.clear()
        for goal, how in (('skill-viper', 0), ('skill-ice', 2)):
            self.assertTrue(self.app.mark(goal, how))

    def staff(self, name, hit, *mods):
        return self.item('Боевые посохи', name + ' боевой посох', ['Физический урон: ' + hit, 'Шанс критического удара: 10,00%', 'Атак в секунду: 1,40'], *mods)

    def told(self, text, slot):
        """Слово окна: (ответ строки, слово, причина, урон с предметом)."""
        row, ln = self.row(text, slot=slot)
        with self.app.cond:
            got = self.app.view()['copy']['answer']
        return row['verdict'], got['kind'], str(got['why']), ln and ln['new']

    def test_an_empty_hand_is_better(self):
        """Со щитом, луком или слабым посохом у героя меньше урона, чем с пустыми руками: предмет ему не нужен, хоть слот и пуст."""
        shield = self.item('Ростовые щиты', 'Обшарпанный ростовой щит', ['Шанс заблокировать удар: 26%', 'Броня: 33'], ('IncreasedLife5', 60))
        bow = self.item('Луки', 'Грубый лук', ['Физический урон: 100-190', 'Шанс критического удара: 5,00%', 'Атак в секунду: 1,20'])
        self.assertGreater(self.meter().dmg.damage0, 0)
        for text, slot in ((shield, 'offhand'), (bow, 'weapon')):
            self.assertEqual(self.told(text, slot), ('worse', 'sell', self.BETTER, 0), slot)
            row, _ln = self.row(text, slot=slot)
            self.assertEqual((row['empty'], row['answer']['word'], row['craftLine']), (True, 'worse', None))
        self.assertEqual(self.told(self.staff('Обмотанный', '9-15'), 'weapon')[:3], ('worse', 'sell', self.BETTER))
        self.assertIn('решает урон героя', str(self.row(shield, slot='offhand')[0]['answer']['by']))

    def test_what_makes_the_hero_stronger_is_worn(self):
        """Хороший посох и кольцо надевают в пустой слот, как всегда: немного урона посох отнимет, а здоровья даст больше."""
        strong = self.staff('Готический', '24-40', ('LocalIncreasedPhysicalDamagePercent8', 170), ('LocalIncreasedAttackSpeed8', 28), ('IncreasedLife5', 60))
        self.assertEqual(self.told(strong, 'weapon')[:3], ('better', 'wear', 'слот пуст'))
        ring = tc.item_text('Кольца', 'Волшебный', 'Проба', 'Рубиновое кольцо', ilvl=60, mods=[tc.mod_text(self.cat, 'IncreasedLife3')])
        self.assertEqual(self.told(ring, 'ring'), ('better', 'wear', 'слот пуст', None))

    def test_one_hand_is_full_and_the_other_is_empty(self):
        """Предмет подходит в обе руки: он хуже надетого в одной, а другой лучше остаться пустой."""
        say, by = i18n.tr, i18n.tr('решает {0}: {1}').format('урон героя', '5 → 0')
        rows = [{'row': 'weapon', 'slot': 'weapon', 'answer': {'kind': 'sell', 'why': 'хуже на 8% · шанс синими сферами 12%', 'said': 'хуже на 8%'}},
                {'row': 'offhand', 'slot': 'offhand', 'empty': True, 'answer': {'kind': 'sell', 'why': say(self.BETTER), 'by': by}}]
        got = self.app._answer_window({'rows': rows, 'pick': 'weapon'}, None, None, item={})
        self.assertEqual((got['kind'], str(got['why']), got['by']), ('sell', 'хуже на 8% · ' + self.BETTER, by))


class GrantTest(RealCase):
    """Скипетр дарит скелетов. План ищет на нём и на амулете «Уровень дарованного умения» — одним из статов, что складываются."""
    LEVEL = 'skill_level'
    slots = [dict(tg.SLOTS[0], hand='main', classes=['Dagger', 'Sceptre'], gear='Sceptre')] + tg.SLOTS[1:]
    stages = [dict(tg.GearCase.stages[0], stats=tg.lists(add=(tg.LIFE, 'skill_level')))]
    goals = tg.ti.GOALS + [{'id': 'skill-bones', 'kind': 'skill', 'group': 'Навыки', 'title': 'Приспешник скелет-воин (Skeletal Warrior)'}]

    def thing(self, cls, base, skill, level, *mods):
        return tc.item_text(cls, 'Волшебный', base, extra=[['Дарует умение: %s %d уровня' % (skill, level)]], ilvl=60,
                            props=['Дух: 100'] if cls == 'Скипетры' else None, mods=[tc.mod_text(self.cat, *m) for m in mods])

    def sceptre(self, level, *mods):
        return self.thing('Скипетры', 'Гремящий скипетр', 'Приспешник скелет-воин', level, *mods)

    def told(self, text, slot):
        """(ответ, чем решено, [(строка, было, стало)], что прибавило урона)."""
        row, ln = self.row(text, slot=slot)
        return row['verdict'], (row['st']['by'] or {}).get('id'), [(x['id'], x['now'], x['new']) for x in row['st']['lines']], (ln or {}).get('parts')

    def bones(self, level):
        """Герой, чей урон — скелеты: интеллекта ему хватает на 7-й их уровень."""
        self.assertTrue(self.app.mark('skill-viper', 0))
        self.wear(tc.item_text('Кольца', 'Волшебный', 'Проба', 'Рубиновое кольцо', ilvl=80, mods=[tc.mod_text(self.cat, 'Intelligence8', 33)]), 'ring')
        self.wear(self.thing('Амулеты', 'Амулет предвестия', 'Волчья стая', 1, ('Intelligence8', 33)), 'amulet')
        self.wear(self.sceptre(level), 'weapon')
        m = self.meter()
        self.assertIn('SummonSkeletalWarriorsPlayer', m.dmg.model.names)
        return m

    def test_the_level_is_inside_the_damage(self):
        """Урон героя — эти скелеты: уровень уже в нём, второй раз строкой его не считают. А сверх того, на что герою хватает
        интеллекта, урона он не прибавит — тогда это снова своя строка: герой дорастёт. Слова она не меняет: сейчас герой прежний."""
        damage = lambda n: herostats._num(m.dmg.damage(swap={m.dmg.keys['weapon']: tc.itemcopy.identify(self.cat, tc.itemcopy.parse(self.sceptre(n)))}))      # noqa: E731
        m, other = self.bones(4), ('IncreasedMana2',)
        for level, verdict, way in ((7, 'better', 1), (2, 'worse', -1)):
            now, new = damage(4), damage(level)
            self.assertEqual((new > now, new < now), (way > 0, way < 0))
            self.assertEqual(self.told(self.sceptre(level, other), 'weapon'), (verdict, tg.DAMAGE, [(tg.DAMAGE, now, new)], {self.LEVEL: way}))
        self.wear(self.sceptre(8), 'weapon')
        m = self.meter()
        self.assertEqual(damage(8), damage(12))
        self.assertEqual(self.told(self.sceptre(12, other), 'weapon'), ('same', None, [(self.LEVEL, 8, 12)], None))

    def test_the_advice_counts_it_once(self):
        """Совет о ресурсе — так же: уровень скелетов прибавил урона, и статом плана его второй раз не считают; а сверх того, на что герою
        хватит интеллекта, — считают."""
        for worn, new, inside in ((4, 7, True), (8, 12, False)):
            key = self.bones(worn).dmg.keys['weapon']
            got = self.hero()[0].effect('weapon', key, tc.itemcopy.identify(self.cat, tc.itemcopy.parse(self.sceptre(new))))
            self.assertEqual((got['damage'] > 1, got['other'] > 0), (inside, not inside))

    def test_a_skill_that_gives_no_damage(self):
        """Урон героя от уровня этого умения не зависит — строка своя, и весит она как строка «+# к уровню умений» на амулете. Слова она не
        меняет: счёт сказал, что урон прежний."""
        self.wear(self.thing('Амулеты', 'Амулет предвестия', 'Волчья стая', 9), 'amulet')
        m = self.meter()
        for level in (14, 4):
            self.assertEqual(self.told(self.thing('Амулеты', 'Амулет предвестия', 'Волчья стая', level, ('IncreasedMana2',)), 'amulet'),
                             ('same', None, [(self.LEVEL, 9, level)], None))
        line = self.app.view()['copy']['rows'][0]['st']['lines'][0]
        self.assertEqual(line['d'], round(-5 / herostats.skill_unit(self.cat, [self.app.copied], self.core().d.ilvl), 2))
        self.assertEqual(m.dmg.hero['items'][m.dmg.keys['amulet']]['gives'], [['WolfPackPlayer', 9]])

    def test_a_white_base_keeps_its_skill(self):
        """Белый скипетр в «Крафте» дарит тех же скелетов, что и скопированный из игры: уровень — по уровню предмета. Без них
        «Крафт» звал бы хуже надетого любой новый скипетр."""
        m = self.bones(4)
        core = self.core()
        key, worn, white = self.place(core, 'weapon')
        self.assertEqual((white['base_en'], white['ilvl']), ('Rattling Sceptre', 33))
        same = tc.itemcopy.identify(self.cat, tc.itemcopy.parse(self.sceptre(9)))
        self.assertEqual(m.dmg.speech.gives(white), m.dmg.speech.gives(same))
        self.assertEqual([m.dps(key, x) for x in (white, same)], [m.dps(key, same)] * 2)
        self.assertGreater(m.dps(key, white), m.dps(key, worn))
        self.assertEqual(core.versus('weapon', key, white, worn), 'better')

    def test_the_table_measures_a_base_with_its_skill(self):
        """Таблица цен «Крафта» меряет белый скипетр с умением, которое он дарит, — как полный счёт. Надет скипетр с аурой, от которой урон прежний: без скелетов
        «Гремящий скипетр» стоил бы столько же. Строк у белых баз нет, и память таблицы узнаёт их по умению — в каком порядке ни спроси."""
        self.bones(4)
        self.wear(self.thing('Скипетры', 'Скипетр стоика', 'Дисциплина', 9), 'weapon')
        m, d = self.meter(), self.core().d
        key, names = m.dmg.keys['weapon'], ('Stoic Sceptre', 'Rattling Sceptre', 'Omen Sceptre')
        whites = {en: dict(d.white_of(en, d.ilvl), advanced=True) for en in names}
        full = {en: m.dps(key, x) for en, x in whites.items()}
        self.assertGreater(full['Rattling Sceptre'], 2 * full['Stoic Sceptre'])
        for order in (names, names[::-1]):
            fresh = geardmg.Meter(m.dmg)                # память — своя, счёт — тот же
            for en in order:
                self.assertAlmostEqual(fresh.dps(key, whites[en], quick=True) / full[en], 1, 2, (en, order))
        # и строки — рядом с этим умением: «увеличенный урон союзников» усиливает и скелетов
        self.wear(self.sceptre(4), 'weapon')
        m, made = self.meter(), tc.itemcopy.identify(self.cat, tc.itemcopy.parse(self.sceptre(9, ('NearbyAlliesAllDamage5', 70))))
        self.assertGreater(m.dps(key, made), 1.05 * full['Rattling Sceptre'])
        self.assertAlmostEqual(m.dmg.guess(key, m.codes(made), {}, made) / m.dps(key, made), 1, 2)

    def test_the_middle_of_a_tier(self):
        """«Союзники наносят увеличенный на 65–74% урон»: середина ступени — 69,5, и таблица цен ценит её между 69 и 70, а не в ноль; полный счёт вещи с
        такой строкой говорит то же."""
        m, d = self.bones(4), self.core().d
        key, white, code = m.dmg.keys['weapon'], dict(d.white_of('Rattling Sceptre', d.ilvl), advanced=True), 'allies_in_presence_damage_+%'
        none, low, half, high = (m.dmg.guess(key, {code: v} if v else {}, {}, white) for v in (0, 69, 69.5, 70))
        self.assertGreater(low, 1.1 * none)
        self.assertAlmostEqual(half, (low + high) / 2, 6)
        made = craftdesk.with_rec(self.cat, white, {'side': 'P', 'lines': [code], 'st': [[code, 65, 74]]})
        self.assertIn('69.5%', made['mods'][-1]['lines'][0])
        self.assertAlmostEqual(m.dps(key, made) / half, 1, 2)


class CasterTest(RealCase):
    """Чародей: посох даёт чары, и урон героя — они. Своего урона у посоха нет — его, как и всё прочее, меряют уроном героя."""
    slots = [dict(tg.SLOTS[0], hand='main', classes=['Staff', 'Dagger'], gear='Staff')] + tg.SLOTS[1:]
    stages = [dict(tg.GearCase.stages[0], stats=tg.lists(add=(tg.LIFE, 'local_physical_damage')))]
    goals = tg.ti.GOALS + [{'id': 'skill-frost', 'kind': 'skill', 'group': 'Навыки', 'title': 'Морозный шар (Frostbolt)', 'gemFrom': 1}]

    def setUp(self):
        super().setUp()
        self.app.run.worn.clear()
        self.assertTrue(self.app.mark('skill-viper', 0))
        for cls, base, slot in (('Кольца', 'Рубиновое кольцо', 'ring'), ('Амулеты', 'Лунный амулет', 'amulet')):        # уровень умения предмета — по интеллекту
            self.wear(tc.item_text(cls, 'Волшебный', 'Проба', base, ilvl=80, mods=[tc.mod_text(self.cat, 'Intelligence8', 33)]), slot)

    def staff(self, base, skill, level, *mods):
        return tc.item_text('Посохи', 'Волшебный', base, extra=[['Дарует умение: %s %d уровня' % (skill, level)]], ilvl=60, mods=[tc.mod_text(self.cat, *m) for m in mods])

    def fire(self, level, *mods):
        return self.staff('Пепельный посох', 'Огненный снаряд', level, *mods)

    def told(self, text, slot='weapon'):
        """(ответ строки, процент урона героя); процент — тот, что у самого счёта."""
        m = self.meter()
        row, ln = self.row(text, slot=slot)
        rel = ln and ln['rel']
        if ln:
            self.assertEqual(rel, int(round(100 * (m.dmg.damage(swap={m.dmg.keys[slot]: self.app.copied}) / m.dmg.damage0 - 1))))
        return row['verdict'], rel

    def test_a_staff_is_the_damage_of_the_hero(self):
        """Тот же посох с умением выше — урона больше, ниже — меньше; посох с другими чарами — их урон; кинжал чар не даёт, и бить нечем."""
        self.wear(self.fire(5), 'weapon')
        m = self.meter()
        self.assertEqual((m.dmg.by, m.dmg.model.names, m.dmg.model.casts), ('spell', ['FireboltPlayer'], True))
        (better, more), (worse, less) = (self.told(self.fire(n, ('IncreasedMana2',))) for n in (7, 3))      # с аффиксом: тот же посох с другим уровнем
        # умения — «надет»
        self.assertEqual((better, worse), ('better', 'worse'))
        self.assertTrue(more > 10 and less < -10, (more, less))
        verdict, other = self.told(self.staff('Гальванический посох', 'Удар грома', 5))
        self.assertTrue(-100 < other != 0, other)
        self.assertEqual(verdict, 'better' if other > 0 else 'worse')
        self.assertEqual(self.told(self.dagger()), ('worse', -100))

    def test_a_staff_whose_spell_acts_by_itself(self):
        """«Вечные крики» посоха срабатывают сами — когда цель обездвижена: как часто, счёт не знает, и в урон они не идут. Больше ли урона с таким
        посохом, неизвестно — и об уроне окно молчит, а не говорит «−100%». Слабые крики хуже своих чар при любой частоте — это оно скажет."""
        self.wear(self.fire(5), 'weapon')
        m = self.meter()
        loud, weak = (self.staff('Ревущий посох', 'Вечные крики', n) for n in (9, 1))
        row, ln = self.row(loud, slot='weapon')
        most = m.dps(m.dmg.keys['weapon'], self.app.copied)
        self.assertEqual((ln, [x['id'] for x in row['st']['lines'] if x['id'] == tg.DAMAGE], float(most), list(most.loose)), (None, [], 0, ['EternalScreamsPlayer']))
        self.assertGreater(most.loose['EternalScreamsPlayer'], m.dmg.damage0)
        row, ln = self.row(weak, slot='weapon')
        self.assertEqual((row['verdict'], -100 < ln['rel'] < -30, 'sub' in ln), ('worse', True, False))
        self.assertNotIn('sub', self.row(self.fire(7, ('IncreasedMana2',)), slot='weapon')[1])

    def test_a_worn_spell_that_acts_by_itself(self):
        """Такой посох надет, а бьёт герой камнем умения: в уроне «Вечных криков» нет, и строка называет их. С посохом лучшего урона
        неизвестно, что вышло бы, — об уроне окно молчит; об амулете, с которым крики остаются, — говорит."""
        self.assertTrue(self.app.mark('skill-frost', 1))
        self.wear(self.staff('Ревущий посох', 'Вечные крики', 9), 'weapon')
        m = self.meter()
        key, note = m.dmg.keys['weapon'], 'без «Вечные крики»'
        self.assertEqual((m.dmg.model.names, list(m.dmg._acts), i18n.to(m.note, 'ru', None)), (['FrostboltPlayer'], [key], note))
        self.assertIsNone(self.row(self.staff('Пепельный посох', 'Огненный снаряд', 5, ('MoreSpellDamageOnWeapon1', 30)), slot='weapon')[1])
        cold = tc.item_text('Амулеты', 'Волшебный', 'Проба', 'Лунный амулет', ilvl=80, mods=[tc.mod_text(self.cat, *x) for x in (('Intelligence8', 33), ('ColdDamagePercent3', 20))])
        ln = self.row(cold, slot='amulet')[1]
        self.assertEqual((ln['rel'] > 0, i18n.to(ln['sub'], 'ru', None)), (True, note))

    def earthbound(self, bolt, *mods):
        """Уникальный посох: свой «Удар грома» уровня bolt и «Искра», что срабатывает при убийстве."""
        trigger = self.cat['lang']['ru']['stats']['local_display_triggers_level_x_spark_on_killing_shocked_enemy_with_enemy_location_as_origin'][0]
        name = next(ru for ru, en in self.cat['lang']['ru']['uniques'].items() if en == 'Earthbound')
        return tc.item_text('Посохи', 'Уникальный', name, 'Гальванический посох', ilvl=80,
                            extra=[['Дарует умение: Удар грома %d уровня' % bolt, 'Дарует умение: Искра 13 уровня']],
                            mods=['{ Свойство уникального предмета }\n' + x for x in (trigger, *mods)])

    def test_a_spell_whose_rate_is_unknown(self):
        """«Искра» при убийстве: счёт знает её удар, а частоты — нет вовсе, и урона в секунду у неё ноль. Свои чары посоха слабее надетых — исход
        неизвестен, и об уроне окно молчит; сильнее — говорит, без кого. У героя, что сам бьёт «Искрой», её словами не называет."""
        self.wear(self.fire(5), 'weapon')
        m = self.meter()
        self.assertIsNone(self.row(self.earthbound(1), slot='weapon')[1])
        got = m.dps(m.dmg.keys['weapon'], self.app.copied)
        self.assertEqual((0 < got < m.dmg.damage0, got.loose), (True, {'UniqueEarthboundTriggeredSparkPlayer': math.inf}))
        ln = self.row(self.earthbound(15), slot='weapon')[1]
        self.assertEqual((ln['rel'] > 0, i18n.to(ln['sub'], 'ru', None)), (True, 'без «Искра»'))
        self.wear(self.staff('Гальванический посох', 'Искра', 5), 'weapon')
        m = self.meter()
        self.assertEqual(m.dmg.model.names, ['SparkPlayer'])
        ln = self.row(self.earthbound(15), slot='weapon')[1]
        self.assertEqual((ln['rel'] > 0, 'sub' in ln), (True, False))

    def test_a_spell_known_by_its_cooldown(self):
        """Частоты счёт не знает, а перезарядку знает: чаще неё чары не сработают — урона от них не больше удара за перезарядку."""
        out = lambda **row: dict(zip(pobcount.FIELDS, (row.get(f, 0.0) for f in pobcount.FIELDS)))      # noqa: E731
        most = lambda **row: pobcount.Out({'hero': list(out(**row).values())}).most      # noqa: E731
        self.assertEqual([most(AverageDamage=300.0, Cooldown=1.5), most(AverageDamage=300.0), most(), most(TotalDPS=40.0, AverageDamage=300.0, Cooldown=1.5)],
                         [200.0, math.inf, 0.0, 40.0])

    def test_an_ordinary_spell_the_item_casts(self):
        """«Удар грома» «Хора бури» срабатывает при критическом ударе: у игры это другое умение того же названия. Прежний счёт звал бы его чарами
        самого героя; новый знает, чьё оно, и без него урон — от посоха."""
        line = '{ Свойство уникального предмета }\n' + self.cat['lang']['ru']['stats']['local_display_triggers_level_x_lightning_bolt_on_critical_strike'][0]
        choir = tc.item_text('Амулеты', 'Уникальный', 'Хор бури', 'Амулет с лазуритом', extra=[['Дарует умение: Удар грома 13 уровня']], ilvl=80, mods=[line])
        self.wear(self.fire(5), 'weapon')
        m = self.meter()
        self.row(choir, slot='amulet')
        new = m.dps(m.dmg.keys['amulet'], self.app.copied)
        self.wear(choir, 'amulet')
        m = self.meter()
        self.assertIsInstance(m.dmg, pobcount.Count)
        self.assertEqual((m.dmg.model.names, m.dmg._acts), (['FireboltPlayer'], {m.dmg.keys['amulet']: new.loose}))
        spell = next(s for s in m.dmg.seen['skills'] if s['id'] in new.loose)
        self.assertEqual((m.dmg.hero['skills'][m.dmg.skill_no(spell)]['gem'], m.dmg.strikes(m.dmg.hero['skills'][m.dmg.skill_no(spell)]['gem'])),
                         (m.dmg.hin['skills'][m.dmg.skill_no(spell)]['gem'], True))
        self.assertEqual([[i18n.to(x, 'ru', None) for x in m.dmg.told(new.loose, hits)] for hits in (1.0, 1000.0)], [['Удар грома (Lightning Bolt)'], []])
        self.row(self.fire(3, ('IncreasedMana2',)), slot='weapon')
        self.assertEqual([m.dps(m.dmg.keys['weapon'], self.app.copied, quick=x).loose for x in (True, False)], [new.loose] * 2)

    def test_a_hero_it_could_not_open(self):
        """Path of Building героя не открыл — чары меряет прежний счёт: кольцо с уроном от чар прибавляет, а об оружии он молчит."""
        self.wear(self.fire(5), 'weapon')
        self.app.counter = tg.FakeKeeper(False, sorted(KINDS))
        ring = tc.item_text('Кольца', 'Волшебный', 'Проба', 'Рубиновое кольцо', ilvl=80, mods=[tc.mod_text(self.cat, 'FireDamagePercent3', 20)])
        _row, ln = self.row(ring, slot='ring')
        self.assertGreater(ln['rel'], 0)
        self.assertEqual((self.app._hitter, self.app._counting), ('old', False))
        self.assertIsNone(self.row(self.fire(7, ('IncreasedMana2',)), slot='weapon')[1])


class MoveTest(RealCase):
    """Скипетр в главной руке, щит во второй, копируют копьё: в игре скипетр кладут рядом с ним, а уходит щит."""
    slots = [dict(tg.SLOTS[0], hand='main', classes=['Dagger', 'Sceptre', 'Spear'], gear='Spear'),
             dict(tg.SLOTS[0], id='offhand', name='Вторая рука', hand='off', classes=['TowerShield', 'Sceptre'], gear='Sceptre')] + tg.SLOTS[1:]
    stages, item = HandsTest.stages, HandsTest.item
    goals = tg.ti.GOALS + [{'id': 'skill-bones', 'kind': 'skill', 'group': 'Навыки', 'title': 'Приспешник скелет-воин (Skeletal Warrior)'}]

    def test_the_pair_is_counted(self):
        """Урон героя — скелеты скипетра: с копьём вместо него их нет, а рядом с копьём они на месте, и строка копья о приспешниках им в прибавку."""
        self.assertTrue(self.app.mark('skill-viper', 0))
        self.wear(tc.item_text('Скипетры', 'Волшебный', 'Гремящий скипетр', props=['Дух: 100'], extra=[['Дарует умение: Приспешник скелет-воин 2 уровня']]), 'weapon')
        self.wear(self.item('Ростовые щиты', 'Расписной ростовой щит', ['Шанс заблокировать удар: 26%', 'Броня: 33']), 'offhand')
        m = self.meter()
        keys, sceptre = m.dmg.keys, self.app.run.worn[m.dmg.keys['weapon']]['item']
        more = '{ Префикс "Проба" (Уровень: 1) }\n' + self.cat['lang']['ru']['stats']['minion_damage_+%'][0].replace('#', '40')
        for lines, better in (((more,), True), ((), False)):
            row, ln = self.row(self.item('Копья', 'Охотничье копьё', ['Физический урон: 10-19', 'Шанс критического удара: 5,00%', 'Атак в секунду: 1,60'], *lines), slot='weapon')
            self.assertEqual((row['hand']['shift'], [x['place'] for x in row['answer']['vs']]), ('offhand', ['Вторая рука']))
            pair, alone = (m.dmg.damage(swap=dict({keys['weapon']: self.app.copied}, **hold)) for hold in ({keys['offhand']: sceptre}, {}))
            self.assertEqual((alone, pair > m.dmg.damage0 * 1.1, pair == m.dmg.damage0), (0, better, not better))
            self.assertEqual(ln and (ln['now'], ln['new'], ln['d'] > 0), (herostats._num(m.dmg.damage0), herostats._num(pair), True) if better else None)


class NewWeaponTest(RealCase):
    """Копируют оружие, без которого часть его строк герою ничего не даёт: с нынешним они урона не меняют, а вместе с ним — меняют, и
    «не в счёт» окно их не зовёт."""
    slots = [dict(tg.SLOTS[0], hand='main', classes=['Dagger', 'Sceptre', 'Spear', 'Warstaff'], gear='Spear'),
             dict(tg.SLOTS[0], id='offhand', name='Вторая рука', hand='off', classes=['Dagger', 'TowerShield', 'Sceptre'], gear='Sceptre')] + tg.SLOTS[1:]
    stages, item = HandsTest.stages, HandsTest.item
    goals = MoveTest.goals + TamedTest.goals[len(tg.ti.GOALS):]
    log_text = tg.ti.LOG.replace('Тень', 'Ходящая среди духов') + ('2026/12/20 21:11:30 1 a [INFO Client 1] Successfully allocated passive skill id: '
                                                                   'AscendancyHuntress2Notable4, name: Проба\n')
    ASIDE = '10% увеличение радиуса обзора'

    def with_lines(self, cls, name, props, lines, extra=()):
        """Предмет cls со строками lines — каждая своим свойством."""
        return tc.item_text(cls, 'Редкий', 'Проба', name, props=props, ilvl=60, extra=list(extra),
                            mods=['{ Префикс "Проба" (Уровень: 1) }\n' + x for x in lines])

    def sceptre(self, base, skill, level, *lines):
        return self.with_lines('Скипетры', base, ['Дух: 100'], lines, [['Дарует умение: %s %d уровня' % (skill, level)]])

    def staff(self):
        return self.item('Боевые посохи', 'Обмотанный боевой посох', ['Физический урон: 9-15', 'Шанс критического удара: 10,00%', 'Атак в секунду: 1,40'])

    def inside(self, slot, make, lines, aside=()):
        """Под окном из строк предмета make(*строки) — одни aside и ASIDE: без любой из них урон героя с ним тот же, а без любой из
        lines — другой."""
        aside = (*aside, self.ASIDE)
        m, every = self.meter(), (*lines, *aside)
        row, ln = self.row(make(*every), slot=slot)
        self.assertIsNotNone(ln)
        self.assertEqual([o['line'] for o in row['answer']['offs'] if o['kind'] == 'text'], list(aside))

        def deals(*rows):
            self.assertTrue(self.app.take_copy(make(*rows), ts=400.0))
            return m.dmg.damage(swap={m.dmg.keys[slot]: self.app.copied})
        full = deals(*every)
        self.assertEqual([deals(*(y for y in every if y != x)) == full for x in every], [False] * len(lines) + [True] * len(aside))

    def test_a_spear_instead_of_a_sceptre(self):
        """Компаньону достаётся 60% урона оружия, что у героя в правой руке, а там скипетр: урон хаосом копья он получит только вместе с
        копьём. Меткость копья ему ни к чему."""
        for goal, how in (('skill-viper', 0), ('skill-siro', 1)):
            self.assertTrue(self.app.mark(goal, how))
        self.wear(self.item('Скипетры', 'Скипетр стоика', ['Дух: 100']), 'weapon')
        props = ['Физический урон: 10-19', 'Урон хаосом: 9-15', 'Шанс критического удара: 5,00%', 'Атак в секунду: 1,60']
        self.inside('weapon', lambda *lines: self.with_lines('Копья', 'Охотничье копьё', props, lines),
                    ['Добавляет от 9 до 15 урона хаосом'], ['+300 к меткости'])

    def test_a_sceptre_with_its_own_minions(self):
        """Приспешников у героя нет, их дарит этот скипетр: его строка о приспешниках — в уроне героя с ним."""
        self.inside('offhand', lambda *lines: self.sceptre('Гремящий скипетр', 'Приспешник скелет-воин', 4, *lines),
                    [self.cat['lang']['ru']['stats']['minion_damage_+%'][0].replace('#', '40')])

    def test_the_level_of_a_granted_skill(self):
        """Скелеты, которых дарует скипетр, бьют: их уровень — в уроне героя с ним, и «не в счёт» его не зовут — ни у нового скипетра, ни у
        того, что уйдёт из второй руки. Аура «Дисциплина (Discipline)» — в энергощите героя: о ней тоже молчат. «Злость
        (Malice)» не даёт герою ни урона, ни защиты: её уровень «не в счёт»."""
        got = []

        def ask(text, slot):
            self.meter()
            row, _ln = self.row(text, slot=slot)
            got.append([str(o['text']) for o in row['answer']['offs'] if o.get('id') == 'skill_level' or 'Дарует умение' in str(o['text'])])
        every = ('Гремящий скипетр', 'Приспешник скелет-воин'), ('Скипетр стоика', 'Дисциплина'), ('Скипетр предвестия', 'Злость')
        for what in every:
            ask(self.sceptre(*what, 4), 'offhand')
        for what in every:
            self.wear(self.sceptre(*what, 9), 'offhand')
            ask(self.staff(), 'weapon')
        self.assertEqual(got, [[], [], ['не в счёт: Дарует умение: Злость 4 уровня'], [], [], ['уйдёт: Дарует умение: Злость 9 уровня']])

    def test_the_other_hand_leaves_with_its_inserts(self):
        """Посох займёт обе руки. Кинжал главной руки сравнивают без вставок — его руна «уйдёт»; кинжал второй руки уходит вместе с
        ними: его ядро душ — уже в уроне героя, и второй раз его не называют."""
        def knife(rune, *lines):
            return self.with_lines('Кинжалы', 'Простой кинжал', ['Физический урон: 8-15', 'Шанс критического удара: 15,00%', 'Атак в секунду: 1,50'],
                                   lines, [['Гнезда: S'], [rune + ' (rune)']])
        mine, other = '12% увеличение физического урона', '25% увеличение силы накладываемого вами отравления'
        self.wear(knife(mine), 'weapon')
        self.wear(knife(other, self.ASIDE), 'offhand')
        m = self.meter()
        key = m.dmg.keys['offhand']
        self.assertLess(m.dmg.damage(swap={key: m.cut(m.dmg.item_at(key), 'bare')}), m.dmg.damage0)
        row, _ln = self.row(self.staff(), slot='weapon')
        self.assertEqual(row['hand']['gone'], 'offhand')
        self.assertEqual(sorted(o['line'] for o in row['answer']['offs'] if o['kind'] == 'gone'), sorted([mine, self.ASIDE]))


if __name__ == '__main__':
    unittest.main()
