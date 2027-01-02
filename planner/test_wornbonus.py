# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Доля бонусов надетого предмета по свойству игры: колчан, кольца, амулет.

Правило игры. Свойства «#% увеличение бонусов, полученных от надетого колчана» (quiver_mod_effect_+%), «#% усиление бонусов,
полученных от надетых колец и амулетов» (equipped_jewellery_effect_of_bonuses_+%) и «… от левого / правого надетого кольца»
(equipped_ring1 / ring2_effect_of_bonuses_+%) усиливают строки предмета: встроенные, аффиксы и порчу. Проценты из всех
источников складываются; числа одного свойства на предмете складываются, и дробь отбрасывается: 39% с усилением на 25% — 48%.
Откуда: проценты складываются, левое кольцо — первое: Path of Building второй (ModParser.lua, CalcSetup.lua); дробь вон — он
же (ModStore.lua, ScaleAddMod) и окно героя первой Path of Exile (форум игры, тема 3130661: 6,75 → 6, 14,85 → 14); сперва
сумма — вики первой (Widowhail: две строки по «+1 стрела» и 250% — семь стрел), а Path of Building усиливает строки колчана и
амулета порознь. Своего замера в игре и слова разработчика нет: спорное — единица. «Талисман некроманта»: «Все бонусы от
надетого амулета применяются к вашим приспешникам вместо вас» — строки амулета герою не идут (так и у Path of Building), узел
его зачарования (миро) остаётся у героя (вики Necromantic Talisman).

Программа: раздел bonuses таблицы статов (catalog/extra/stats.json) — чьи строки меняет свойство; hands.shares — доля предмета
в наборе надетого, itemstats.shared — его паспорт числами героя, attrneed.item_shares — она же у предметов плана. Числа в
проверках посчитаны рукой.
Запуск: python -m unittest planner.test_wornbonus"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import hands  # noqa: E402
import heroinput  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import pinned  # noqa: E402
import places  # noqa: E402
import treeplan  # noqa: E402
import wearcheck  # noqa: E402
import test_craftdesk as tc  # noqa: E402
from test_craftdesk import item_text  # noqa: E402

REAL = Path(HERE).parent / 'catalog' / 'data'
PRE, SUF, OWN = '{ Префикс "Проба" (Уровень: 1) }\n', '{ Суффикс "Проба" (Уровень: 1) }\n', '{ Собственное свойство }\n'
UNI = '{ Уникальное свойство }\n'
QUIVER, JEWELS, LEFT, RIGHT, TALISMAN = ('quiver_mod_effect_+%', 'equipped_jewellery_effect_of_bonuses_+%',
                                         'equipped_ring1_effect_of_bonuses_+%', 'equipped_ring2_effect_of_bonuses_+%',
                                         'minions_get_amulet_stats_instead_of_you')
SIX = (6, 6, 20, 6, 6, 20)      # узлы колчана в дереве 1.0.1: вместе 64%


@unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
class BonusTest(unittest.TestCase):
    PLAN = {'slots': [{'id': 'weapon', 'name': 'Оружие', 'gear': 'Bow'}, {'id': 'offhand', 'name': 'Вторая рука', 'gear': 'Quiver'},
                      {'id': 'helmet', 'name': 'Шлем', 'gear': 'Helmet int_armour'}, {'id': 'belt', 'name': 'Пояс', 'gear': 'Belt'},
                      {'id': 'amulet', 'name': 'Амулет', 'gear': 'Amulet'}, {'id': 'ring1', 'name': 'Кольцо 1', 'gear': 'Ring'},
                      {'id': 'ring2', 'name': 'Кольцо 2', 'gear': 'Ring'}],
            'stats': [{'id': 'life'}, {'id': 'res_fire'}, {'id': 'dex'}, {'id': 'str'}, {'id': 'spirit'}, {'id': 'es'}], 'goals': []}

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(REAL)
        cls.keys = herostats.hero_keys(cls.PLAN)

    # --- предметы: числа строк — из границ аффиксов игры ---
    def item(self, cls_ru, base, *mods, props=()):
        return itemcopy.identify(self.cat, itemcopy.parse(item_text(cls_ru, 'Редкий', 'Проба', base, props=props, mods=mods, ilvl=82)))

    def quiver(self, life=67):
        """Уникальный колчан «Пронзатель шей (Drillneck)»: на обычном ни здоровья, ни сопротивлений не бывает."""
        return itemcopy.identify(self.cat, itemcopy.parse(item_text(
            'Колчаны', 'Уникальный', 'Пронзатель шей', 'Колчан пронзающих стрел', ilvl=82,
            mods=(OWN + '+100% к превосходящему шансу пронзить врага', UNI + '+%d(60-90) к максимуму здоровья' % life))))

    def arrows(self):
        """Обычный колчан: урон атак, урон умений лука, скорость атаки и ловкость."""
        return self.item('Колчаны', 'Колчан охотничьих стрел', OWN + 'Добавляет от 1 до 3 физического урона к атакам',
                         PRE + 'Добавляет от 13(10-15) до 23(18-26) физического урона к атакам',
                         PRE + '37(36-40)% увеличение урона умениями лука', SUF + '14(14-16)% повышение скорости атаки',
                         SUF + '+26(25-27) к ловкости')

    def ring(self, own=23, fire=18, life=35, dex=9):
        return self.item('Кольца', 'Кольцо с рубином', OWN + '+%d(20-30)%% к сопротивлению огню' % own,
                         PRE + '+%d(30-40) к максимуму здоровья' % life, SUF + '+%d(16-20)%% к сопротивлению огню' % fire,
                         SUF + '+%d(9-12) к ловкости' % dex)

    def amulet(self, own=13, spirit=35, es=33, strength=18):
        return self.item('Амулеты', 'Солнечный амулет', OWN + '+%d(10-15) к духу' % own, PRE + '+%d(30-40) к духу' % spirit,
                         PRE + '%d(33-38)%% увеличение максимума энергетического щита' % es, SUF + '+%d(17-20) к силе' % strength)

    def belt(self, left=None, right=None, life=None):
        return self.item('Пояса', 'Ремень из сыромятной кожи', *([PRE + '+%d(30-40) к максимуму здоровья' % life] if life else []),
                         *[PRE + '%d(15-30)%% усиление бонусов, полученных от %s надетого кольца' % (v, w)
                           for v, w in ((left, 'левого'), (right, 'правого')) if v])

    def bow(self, v=None):
        return self.item('Луки', 'Короткий лук', *([PRE + '%d(30-40)%% увеличение бонусов, полученных от надетого колчана' % v] if v else []))

    # --- герой ---
    @staticmethod
    def hero(*values):
        """Герой со взятыми узлами: values — [(свойство игры, число)], каждое — своим узлом."""
        tree = {'n%d' % n: [[gid, v]] for n, (gid, v) in enumerate(values)}
        return tree, sorted(tree)

    def ctx(self, *values):
        return heromodel.context(self.cat, *self.hero(*values))

    def worn(self, **items):
        return {self.keys[slot]: {'at': 1.0, 'item': it} for slot, it in items.items()}

    def pairs(self, **items):
        return [(itemstats.passport(self.cat, it), hands.held(self.cat, it.get('cls_id'), self.keys[slot])) for slot, it in items.items()]

    def total(self, hero, sid, **items):
        return heromodel.totals(self.cat, hero, self.pairs(**items))[sid]['total']

    # --- правило ---
    def test_quiver_lines_grow_by_the_sum_of_the_percents(self):
        """Шесть узлов колчана: 4 × 6% + 2 × 20% = 64% (не 1,06⁴ × 1,2² = 82%). «Пронзатель шей»: здоровье 67 × 1,64 = 109,88 →
        109; обычный колчан: ловкость 26 × 1,64 = 42,64 → 42."""
        none, all6 = self.ctx(), self.ctx(*[(QUIVER, v) for v in SIX])
        got = [(self.total(none, sid, offhand=q), self.total(all6, sid, offhand=q))
               for q, sid in ((self.quiver(), 'life'), (self.arrows(), 'dex'))]
        self.assertEqual(got, [(67, 109), (26, 42)])
        # колец и амулета узлы колчана не касаются
        self.assertEqual(self.total(all6, 'life', ring1=self.ring()), 35)

    def test_quiver_by_a_bow_line_and_by_a_node(self):
        """Строка лука «35% увеличение бонусов, полученных от надетого колчана» и узел на 20% — вместе 55%: 67 × 1,55 =
        103,85 → 103."""
        for hero, bow, want in ((self.ctx(), self.bow(35), 90), (self.ctx((QUIVER, 20)), self.bow(), 80),
                                (self.ctx((QUIVER, 20)), self.bow(35), 103)):
            self.assertEqual(self.total(hero, 'life', weapon=bow, offhand=self.quiver()), want)

    def test_same_lines_add_up_before_the_fraction_is_dropped(self):
        """Кольцо с рубином: собственные +23% и аффикс +18% к сопротивлению огню — 41% × 1,25 = 51,25 → 51 (врозь было бы 28 + 22 =
        50). Амулет: дух 13 + 35 = 48 × 1,25 = 60 (врозь 16 + 43 = 59). Здоровье 35 × 1,25 = 43,75 → 43 (к ближайшему — 44)."""
        hero = self.ctx((JEWELS, 25))
        self.assertEqual((self.total(hero, 'res_fire', ring1=self.ring()), self.total(hero, 'life', ring1=self.ring()),
                          self.total(hero, 'spirit', amulet=self.amulet()), self.total(hero, 'str', amulet=self.amulet())),
                         (51, 43, 60, 22))
        # два кольца — два предмета: 51 + 51, а не 82 × 1,25 = 102,5
        self.assertEqual(self.total(hero, 'res_fire', ring1=self.ring(), ring2=self.ring(own=22)), 51 + 50)

    def test_percent_lines_grow_too(self):
        """«33% увеличение максимума энергетического щита» на амулете — 33 × 1,25 = 41,25 → 41%: щит шлема 200 × 1,41 = 282."""
        helmet = self.item('Шлемы', 'Чародейская тиара', props=['Энергетический щит: 200'])
        self.assertEqual((self.total(self.ctx(), 'es', helmet=helmet, amulet=self.amulet()),
                          self.total(self.ctx((JEWELS, 25)), 'es', helmet=helmet, amulet=self.amulet())), (266, 282))

    def test_left_ring_is_ring_one(self):
        """Пояс «25% … левого кольца» и «20% … правого»: одинаковые кольца дают 43 и 42 здоровья (35 × 1,25 = 43,75; 35 × 1,2 = 42).
        С узлом «25% … колец и амулетов» — 1,5 и 1,45: 52 (52,5) и 50 (50,75)."""
        none, node = self.ctx(), self.ctx((JEWELS, 25))
        for hero, belt, want in ((none, self.belt(left=25), (43, 35)), (none, self.belt(right=20), (35, 42)),
                                 (none, self.belt(25, 20), (43, 42)), (node, self.belt(25, 20), (52, 50))):
            got = [self.total(hero, 'life', belt=belt, **{slot: self.ring()}) for slot in ('ring1', 'ring2')]
            self.assertEqual(tuple(got), want)

    def test_sums_of_the_worn_items_know_the_place(self):
        """Простая сумма надетого (без модели героя) — с теми же долями: два кольца по 35 здоровья и пояс «25% … левого кольца» — 43 +
        35 = 78, с узлом «25% … колец и амулетов» — 52 + 43 = 95."""
        rings = {self.keys['ring1']: self.ring(), self.keys['ring2']: self.ring(), self.keys['belt']: self.belt(left=25)}
        for hero, want in ((None, 78), (self.ctx((JEWELS, 25)), 95)):
            self.assertEqual(herostats.gear_sums(self.cat, rings.values(), list(rings), hero)['life'], want)

    def test_amulet_of_the_necromancer_serves_the_minions(self):
        """«Талисман некроманта»: строк амулета у героя нет — ни духа, ни силы, ни процента щита; кольца — как были."""
        helmet = self.item('Шлемы', 'Чародейская тиара', props=['Энергетический щит: 200'])
        hero = self.ctx((TALISMAN, 1))
        worn = {'helmet': helmet, 'amulet': self.amulet(), 'ring1': self.ring()}
        self.assertEqual({sid: self.total(hero, sid, **worn) for sid in ('spirit', 'str', 'es', 'life')},
                         {'spirit': 0, 'str': 0, 'es': 200, 'life': 35})
        # узел усиления колец и амулета Талисмана не отменяет: ноль, а не четверть
        both = self.ctx((TALISMAN, 1), (JEWELS, 25))
        self.assertEqual((self.total(both, 'spirit', **worn), self.total(both, 'life', **worn)), (0, 43))

    def test_a_hero_without_these_properties_is_untouched(self):
        """Ни узла, ни строки — паспорта те же самые предметы, а не их пересчёт."""
        pairs = self.pairs(weapon=self.bow(), offhand=self.quiver(), ring1=self.ring(), amulet=self.amulet(), belt=self.belt(life=31))
        got = hands.handed(self.cat, pairs, self.ctx())
        self.assertTrue(all(a[0] is b[0] for a, b in zip(pairs, got)))

    def test_the_share_is_taken_once(self):
        hero, pairs = self.ctx((JEWELS, 25)), self.pairs(ring1=self.ring())
        got = hands.handed(self.cat, pairs, hero)
        self.assertEqual((got[0][0]['stats']['life'], got[0][0]['share']), (43, 1.25))
        self.assertIs(hands.handed(self.cat, got, hero)[0][0], got[0][0])

    # --- окно сравнения ---
    def cmp(self, slot, item, worn, hero):
        return herostats.compare(self.cat, self.PLAN, slot, self.keys[slot], item, worn, {}, 82, hero=hero)

    @staticmethod
    def nums(res):
        return {ln['id']: (ln['now'], ln['new']) for ln in res['lines']}

    def test_compare_of_a_ring_speaks_hero_numbers(self):
        """Кольцо против кольца с узлом 25%: 35 → 40 здоровья — это 43 → 50, огонь 41% → 43% — 51 → 53."""
        res = self.cmp('ring1', self.ring(life=40, own=25), self.worn(ring1=self.ring()), self.ctx((JEWELS, 25)))
        self.assertEqual({k: self.nums(res)[k] for k in ('life', 'res_fire')}, {'life': (43, 50), 'res_fire': (51, 53)})
        self.assertEqual({k: res['share'][k] for k in ('id', 'v', 'nodes', 'items')}, {'id': None, 'v': 1.25, 'nodes': ['n0'], 'items': []})
        self.assertEqual([str(x) for x in res['share']['of']], ['Кольцо 1'])
        self.assertNotIn('share', self.cmp('ring1', self.ring(life=40), self.worn(ring1=self.ring()), self.ctx()))

    def test_belt_that_strengthens_a_ring_is_worth_it(self):
        """Пояс «+35 к здоровью» против пояса «25% усиление бонусов левого кольца» при кольце на 35 здоровья, 41% огня и 9 ловкости.
        Числа — пояса вместе с кольцом, чьи бонусы он меняет: здоровье 35 + 35 → 43, огонь 41 → 51, ловкость 9 → 11."""
        res = self.cmp('belt', self.belt(left=25), self.worn(belt=self.belt(life=35), ring1=self.ring()), self.ctx())
        self.assertEqual({k: self.nums(res).get(k) for k in ('life', 'res_fire', 'dex')}, {'life': (70, 43), 'res_fire': (41, 51), 'dex': (9, 11)})
        self.assertEqual((res['share']['v'], res['share']['was']), (1.25, 1))

    def test_amulet_of_the_necromancer_has_no_hero_numbers(self):
        """С «Талисманом некроманта» амулет герою не даёт ничего: окно сравнивает собственные строки амулетов (их получат приспешники),
        говорит об этом строкой, а чисел героя у них нет — ни «дух 100 → 106», ни пределов."""
        res = self.cmp('amulet', self.amulet(spirit=40), self.worn(amulet=self.amulet()), self.ctx((TALISMAN, 1)))
        self.assertEqual(res['share']['v'], 0)
        self.assertTrue(all('hero' not in ln for ln in res['lines']))
        # строка в процентах («38% увеличение максимума энергетического щита») — тоже строка амулета: числа героя для неё нет, мера —
        # лучший такой аффикс на амулете 82-го уровня, 50%: без неё амулет хуже на 38 / 50 = 0,76, с ней — лучше на столько же
        full, bare = self.amulet(es=38), self.item('Амулеты', 'Солнечный амулет', OWN + '+13(10-15) к духу', PRE + '+35(30-40) к духу',
                                                   SUF + '+18(17-20) к силе')
        for new, worn, want in ((bare, full, ('worse', -0.76)), (full, bare, ('better', 0.76))):
            res = self.cmp('amulet', new, self.worn(amulet=worn), self.ctx((TALISMAN, 1)))
            self.assertEqual((res['verdict'], next((ln['d'] for ln in res['lines'] if ln['id'] == 'es'), 0)), want)
        # кольцо рядом: дух амулета в счёт героя не идёт
        ring = self.cmp('ring1', self.ring(life=40), self.worn(amulet=self.amulet(), ring1=self.ring()), self.ctx((TALISMAN, 1)))
        self.assertEqual({k: v for k, v in self.nums(ring).items() if k == 'life'}, {'life': (35, 40)})
        self.assertNotIn('share', ring)

    # --- хватит ли характеристик ---
    def test_attributes_from_a_strengthened_item(self):
        """Ловкость кольца 9 × 1,25 = 11,25 → 11, сила амулета 18 × 1,25 = 22,5 → 22; с «Талисманом» силы амулета у героя нет."""
        worn = self.worn(ring1=self.ring(), amulet=self.amulet())
        for values, want in (((), (9, 18)), (((JEWELS, 25),), (11, 22)), (((TALISMAN, 1),), (9, 0))):
            tree, nodes = self.hero(*values)
            st = wearcheck.hero_state(self.cat, self.PLAN, {}, [], worn, self.keys, {}, {}, boosts=hands.boosts(self.cat, tree, nodes))
            gives = {m[0]: m[3] for m in st['mine']}
            self.assertEqual((gives[self.keys['ring1']].get('dex', 0), gives[self.keys['amulet']].get('str', 0)), want)

    def test_less_multiplies_and_reduced_adds(self):
        """Правило рук — по словам игры: «50% less bonuses gained from Equipped Wand» («Колдовская стрельба») — множитель, «50%
        reduced bonuses gained from Equipped Focus» («Орудия власти») — слагаемое. Усиливай что-нибудь оба предмета на 20%, жезл
        отдавал бы 1,2 × 0,5 = 0,6, фокус — 1 + 0,2 − 0,5 = 0,7; сейчас их бонусы ничто не усиливает — половина у обоих."""
        hero = {'boosts': {'проба': [(20, 'n0')]}}
        for rules, want in (({}, [0.5, 0.5]), ({'проба': {'on': ['Wand', 'Focus']}}, [0.6, 0.7])):
            with mock.patch.object(hands, 'bonus_rules', return_value=rules):
                got = [hands.shares(self.cat, pair, hero)[1][0] for pair in (('Bow', 'Wand'), ('Staff', 'Focus'))]
            self.assertEqual([round(x, 6) for x in got], want)

    # --- счёт урона ---
    def test_the_damage_of_a_strengthened_quiver(self):
        """Обычный колчан и те же 64%: физический урон атак — встроенные «от 1 до 3» и аффикс «от 13 до 23» — 14 × 1,64 = 22,96 → 22
        и 26 × 1,64 = 42,64 → 42; урон умений лука 37 → 60 (60,68), скорость атаки 14 → 22 (22,96)."""
        tree, nodes = self.hero(*[(QUIVER, v) for v in SIX])
        worn = self.worn(offhand=self.arrows())
        plain, more = (heroinput.gear_stats(self.cat, worn, h)[0] for h in (None, {'boosts': hands.boosts(self.cat, tree, nodes)}))
        self.assertEqual([(plain[x], more[x]) for x in ('attack_minimum_added_physical_damage', 'attack_maximum_added_physical_damage',
                                                        'damage_+%_with_bow_skills', 'attack_speed_+%')],
                         [(14, 22), (26, 42), (37, 60), (14, 22)])

    def test_damage_input_takes_the_same_numbers(self):
        """Строки кодами игры для счёта урона (heroinput.gear_stats): дух амулета 48 → 60, огонь кольца 41 → 51; с «Талисманом» амулета нет."""
        worn = self.worn(ring1=self.ring(), amulet=self.amulet())
        tree, nodes = self.hero((JEWELS, 25))
        plain = heroinput.gear_stats(self.cat, worn)[0]
        more = heroinput.gear_stats(self.cat, worn, {'boosts': hands.boosts(self.cat, tree, nodes)})[0]
        fire = 'base_fire_damage_resistance_%'
        self.assertEqual((plain[fire], more[fire], plain['maximum_energy_shield_+%'], more['maximum_energy_shield_+%']), (41, 51, 33, 41))
        tree, nodes = self.hero((TALISMAN, 1))
        gone = heroinput.gear_stats(self.cat, worn, {'boosts': hands.boosts(self.cat, tree, nodes)})[0]
        self.assertEqual((gone.get('maximum_energy_shield_+%', 0), gone[fire]), (0, 41))

    def test_a_swap_counted_for_the_damage(self):
        """Замена кольца в счёте урона (invest: строки надетого с другим предметом): огонь 41 → 43 — это 51 → 53; пояс «25% усиление
        бонусов левого кольца» меняет строки кольца, хотя кольцо на месте: 41 → 51."""
        import invest
        fire = 'base_fire_damage_resistance_%'
        for values, worn, slot, new, want in (
                (((JEWELS, 25),), {'ring1': self.ring()}, 'ring1', self.ring(own=25), (51, 53)),
                ((), {'ring1': self.ring(), 'belt': self.belt(life=35)}, 'belt', self.belt(left=25), (41, 51))):
            tree, nodes = self.hero(*values)
            hero = {'boosts': hands.boosts(self.cat, tree, nodes)}
            gear, _lost, rows = heroinput.gear_stats(self.cat, self.worn(**worn), hero)
            dmg = invest.Damage.__new__(invest.Damage)
            dmg.cat, dmg.worn, dmg._old = self.cat, self.worn(**worn), {}
            dmg.hin = {'gear': gear, 'rows': rows, 'boosts': hero['boosts']}
            self.assertEqual((dmg.gear()[fire], dmg.gear({self.keys[slot]: new})[fire]), want)

    def test_two_levels_ahead_recount_the_quiver(self):
        """Герой через два уровня: следующий узел плана — «20% увеличение бонусов, полученных от надетого колчана». Физический
        урон атак, верх, 26 → 31 (31,2), скорость атаки 14 → 16 (16,8); узел на 6% уже взят — 27 (27,56) → 32 (32,76) и 14
        (14,84) → 17 (17,64)."""
        top, speed = 'attack_maximum_added_physical_damage', 'attack_speed_+%'
        for taken, want in (((), (5, 2)), ((6,), (5, 3))):
            tree, nodes = self.hero(*[(QUIVER, v) for v in taken])
            tree['next'] = [[QUIVER, 20]]
            boosts = hands.boosts(self.cat, tree, nodes)
            gear, _lost, rows = heroinput.gear_stats(self.cat, self.worn(offhand=self.arrows()), {'boosts': boosts})
            now = {'heroLevel': 40, 'skills': [], 'mods': gear, 'context': {}, 'rows': rows, 'boosts': boosts, 'nodes': nodes}
            later, what, why = heroinput.ahead_input(self.cat, {}, {'tree': {'next': [{'id': 'next', 'name': 'Колчан'}]}}, {}, now, tree)
            self.assertEqual((why, [w['id'] for w in what]), (None, ['next']))
            self.assertEqual(tuple(later['mods'][x] - gear[x] for x in (top, speed)), want)

    # --- данные ---
    def test_the_rule_lives_in_the_stat_table(self):
        """Свойства раздела bonuses есть в дереве или на предметах игры, а их классы — классы предметов."""
        rules = hands.bonus_rules(self.cat)
        self.assertEqual({k for k, r in rules.items() if r.get('to')}, {TALISMAN})
        self.assertLessEqual({c for r in rules.values() for c in r['on']}, {b['class'] for b in self.cat['bases'].values()})
        tree = json.loads((Path(HERE) / 'static' / 'treevalues.json').read_text(encoding='utf-8'))
        there = {gid for rows in tree.values() for gid, _v in rows}
        self.assertEqual({QUIVER, JEWELS, TALISMAN} - there, set())


@unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
class PlanTest(unittest.TestCase):
    """Проверка билда: характеристики с предметов плана усиливают не только узлы, но и сами предметы — строкой, запланированной на
    луке, кольце или поясе, и своей строкой у уникального. До 1.0.1.7 в счёт шли одни узлы."""
    STEPS = [{'id': 's%d' % i, 'zone': 'G1_%d' % i, 'name': 'Шаг %d' % i} for i in range(1, 7)]
    NODE = 'quivers2'           # узел дерева: «6% увеличение бонусов, полученных от надетого колчана»

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(REAL)
        static = Path(HERE) / 'static'
        cls.geo = treeplan.load_geo(static / 'tree.json')
        cls.lines, cls.values = (json.loads((static / name).read_text(encoding='utf-8')) for name in ('treestats.json', 'treevalues.json'))

    def item(self, slot, title='любой', need='s1', **parts):
        """Предмет плана к шагу need и числа на нём: стат=число или стат=(число, срок); срок числа по умолчанию — второй шаг."""
        out = [dict({'id': slot + need, 'slot': slot, 'title': title, 'need': need}, **({'any': True} if title == 'любой' else {}))]
        for stat, n in parts.items():
            n, due = n if isinstance(n, tuple) else (n, 's2')
            out.append({'id': slot + need + stat, 'slot': slot, 'part': stat, 'stat': stat, 'min': n, 'title': 'от %d' % n, 'need': due})
        return out

    def famed(self, slot, name, **more):
        return self.item(slot, gamedata.unique_title(self.cat, name), **more)

    def gear(self, *items, nodes=(), pos=2):
        """Что к шагу pos дают герою предметы плана: {характеристика: число}, без нулей."""
        slots = [{'id': i, 'name': i, 'gear': g} for i, g in (('weapon', 'Bow'), ('offhand', 'Quiver'), ('belt', 'Belt'), ('ring1', 'Ring'), ('ring2', 'Ring'))]
        raw = {'title': 'проба', 'hero': {'class': 'Ranger'}, 'steps': self.STEPS, 'slots': slots, 'goals': [g for it in items for g in it],
               'stages': [{'id': 'e', 'name': 'Этап', 'tree': 't', 'stats': [{'id': 'dex'}]}],
               'tree': {'phases': [{'id': 't', 'name': 't', 'nodes': [{'id': n} for n in nodes]}]}}
        cat, _names = gamedata.with_stats(self.cat, None, gamedata.stat_refs(raw))
        plan, problems = core.norm_plan(gamedata.with_facts(cat, places.apply(cat, raw)), cat)
        self.assertEqual(problems, [])
        idx = {s['id']: n for n, s in enumerate(plan['steps'])}
        got = attrneed.hero_at(plan, self.lines, self.geo, pos, herostats.slot_lines(plan), idx, cat, self.values)['gear']
        return {a: n for a, n in got.items() if n}

    def test_a_line_planned_on_an_item(self):
        quiver = self.item('offhand', dex=30)
        self.assertEqual(self.gear(self.item('weapon'), quiver), {'dex': 30})
        self.assertEqual(self.gear(self.item('weapon', quiver_mod_effect=35), quiver), {'dex': 40})                  # 30 × 1,35 = 40,5
        # к этому шагу строка ещё не нужна — не в счёт; своё кольцо она усиливает тоже: 20 × 1,1
        self.assertEqual(self.gear(self.item('weapon', quiver_mod_effect=(35, 's4')), quiver), {'dex': 30})
        self.assertEqual(self.gear(self.item('weapon', quiver_mod_effect=(35, 's4')), quiver, pos=3), {'dex': 40})
        self.assertEqual(self.gear(self.item('ring1', str=20, equipped_jewellery_effect_of_bonuses=10), self.item('ring2', str=30)), {'str': 22 + 33})

    def test_a_unique_item(self):
        """«Вдовья доля (Widowhail)» — от 150% к колчану, «Изобретательность (Ingenuity)» — от 20% к обоим кольцам: в счёт меньшее."""
        quiver, rings = self.item('offhand', dex=30), (self.item('ring1', str=20), self.item('ring2', dex=20))
        self.assertEqual(self.gear(self.famed('weapon', 'Widowhail'), quiver), {'dex': 75})
        self.assertEqual(self.gear(self.famed('belt', 'Ingenuity'), *rings), {'str': 24, 'dex': 24})
        # на герое его точно нет: срок позже или в этом же периоде лук сменят другим — считаем без него
        self.assertEqual(self.gear(self.famed('weapon', 'Widowhail', need='s5'), quiver), {'dex': 30})
        self.assertEqual(self.gear(self.famed('weapon', 'Widowhail'), self.item('weapon', need='s5'), quiver), {'dex': 30})

    def test_nodes_and_items_add_up(self):
        """Проценты складываются: 6% узла и 35% лука — 41%: 30 × 1,41 = 42,3."""
        quiver = self.item('offhand', dex=30)
        self.assertEqual(self.gear(self.item('weapon'), quiver, nodes=[self.NODE]), {'dex': 31})
        self.assertEqual(self.gear(self.item('weapon', quiver_mod_effect=35), quiver, nodes=[self.NODE]), {'dex': 42})


class CraftCase(tc.NewDeskCase):
    """«Крафт» учебного героя, у которого надето ещё что-то и взяты узлы, что меняют доли бонусов."""
    NODE, GONE = {JEWELS: [(25, 'n0')]}, {TALISMAN: [(1, 'n0')]}

    def maker(self):
        make = BonusTest('test_a_hero_without_these_properties_is_untouched')
        make.cat = self.cat
        return make

    def dressed(self, boosts=None, attrs=None, **items):
        """«Крафт» учебного героя: на местах — ещё и предметы items ({слот: предмет}), boosts — узлы, что меняют доли бонусов,
        attrs — характеристики {стат: (сумма, повышение дерева в процентах)}."""
        import craftdesk
        self.desk()
        args = list(self.app._desk_args['ru'])
        args[3] = dict(args[3], **{slot + '/': {'at': 1.0, 'item': it} for slot, it in items.items()})
        args[4] = dict(args[4], boosts=boosts or {})
        if attrs:
            args[4].update(attrParts=attrs, attrs={a: heromodel.attr_total(*x) for a, x in attrs.items()}, attrFree={})
        return craftdesk.Desk(*args, lang='ru')

    def thing(self, cls_ru, rarity, name, *mods, base=None, **kw):
        return itemcopy.identify(self.cat, itemcopy.parse(item_text(cls_ru, rarity, name, base, mods=mods, **kw)))


class FocusRuneTest(CraftCase):
    slots = tc.SLOTS + [{'id': 'offhand', 'name': 'Вторая рука', 'classes': ['Focus'], 'gear': 'Focus'}]

    def test_a_rune_in_the_focus_beside_a_staff(self):
        """Правило рук — та же доля: фокус при посохе даёт герою половину, и Большая руна ледника «+18% к холоду» в его гнезде — 9."""
        focus = self.thing('Фокусы', 'Обычный', 'Скрученный фокус', props=['Энергетический щит: 20'], extra=[['Гнезда: S']])
        staff = self.thing('Посохи', 'Обычный', 'Ясеневый посох')
        self.assertEqual((focus.get('cls_id'), staff.get('cls_id')), ('Focus', 'Staff'))
        for items, want in (({'offhand': focus}, 18), ({'offhand': focus, 'weapon': staff}, 9)):
            self.assertEqual([r['opts']['res_cold']['gain'] for r in self.dressed(**items)._res_needs({'res_cold': 98})
                              if (r['kind'], r['key']) == ('rune', 'offhand/')], [want])


class CraftTest(CraftCase):
    """«Крафт» считает героя тем же счётом: итог с усиленным кольцом — и пересчётом одной разницы, и целиком; средства «Нужд» —
    числом, которое получит герой, а «ждать от N» — числом самого предмета."""

    def test_totals_of_the_craft_are_the_totals_of_the_hero(self):
        """Узел «25% … колец и амулетов»: кольцо +35 к здоровью и 41% огня — это +43 и +51, кольцо +40 и 43% — +50 и +53 (53,75). Сила
        амулета 18 — 22 (22,5): ещё 44 здоровья."""
        make = self.maker()
        ring, better, amulet = make.ring(), make.ring(life=40, own=25), make.amulet()
        bare = self.desk().totals()[0]
        d = self.dressed(self.NODE, ring=ring, amulet=amulet)
        got = [d.totals(swap)[0] for swap in (None, {'ring/': better}, {'ring/': None})]
        self.assertEqual([(t['life'] - bare['life'], t['res_fire'] - bare['res_fire']) for t in got], [(43 + 44, 51), (50 + 44, 53), (44, 0)])
        # пересчёт одной разницы (_totals_from_last) — то же, что счёт целиком, в любом порядке замен
        for swap in ({'ring/': ring}, {'amulet/': None}, {'ring/': better}, {'ring/': better, 'amulet/': None}, {'amulet/': make.amulet(spirit=40)}, None):
            pairs = [(itemstats.passport(self.cat, it), hands.held(self.cat, it.get('cls_id'), key)) for key, it in d.items(swap)]
            full = {sid: t['total'] for sid, t in heromodel.totals(d.cat, d.hero, pairs).items()}
            self.assertEqual(d.totals(swap)[0], full)

    def means(self, d, sid='res_cold'):
        """Чем закрыть нужду sid: {(средство, место): (от, до)} — и надетое, и новые предметы."""
        return {(r['kind'], r['key']): (r['opts'][sid]['gain'], r['opts'][sid]['hi'])
                for r in d._res_needs({sid: 98}) if r['kind'] in ('essence', 'new') and r['key'] != 'helmet/'}

    def test_needs_are_closed_by_hero_numbers(self):
        """Большая сущность таяния — «31–35% к сопротивлению холоду»: с узлом «25% … колец и амулетов» синее кольцо и новое кольцо дают
        герою 38–43 (38,75 и 43,75), новый пояс — 31–35."""
        blue = self.thing('Кольца', 'Волшебный', 'Кольцо с рубином пробы', OWN + '+23(20-30)% к сопротивлению огню',
                          PRE + '+35(30-40) к максимуму здоровья', ilvl=82)
        self.assertEqual(self.means(self.dressed(ring=blue)), {('essence', 'ring/'): (31, 35), ('new', 'ring/'): (31, 35), ('new', 'belt/'): (31, 35)})
        d = self.dressed(self.NODE, ring=blue)
        self.assertEqual(self.means(d), {('essence', 'ring/'): (38, 43), ('new', 'ring/'): (38, 43), ('new', 'belt/'): (31, 35)})
        # то же — в ответе «Крафта» на дыру (solve, new_item_ways) и в самом блоке «Нужды», какой бы нужде кольцо ни досталось
        got = next(f for f in d.solve({'res_cold': 98})['res_cold'] if f['key'] == 'ring/')
        self.assertEqual((got['lo'], got['hi']), (38, 43))
        ways = {w['slot']: (w['lo'], w['hi'], w['essence'][1:3]) for w in d.new_item_ways('res_cold', 9) if w['essence']}
        self.assertEqual(ways, {'ring': (38, 43, (31, 35)), 'belt': (31, 35, (31, 35))})
        rows = {str(f['where']): (f['lo'], f['hi']) for r in d.needs() for f in r.get('fixes') or ()}
        self.assertEqual((rows['Кольцо'], rows['Пояс'], rows['Шлем']), ((38, 43), (31, 35), (31, 35)))

    def test_what_closes_a_need_is_judged_by_hero_numbers(self):
        """Холода не хватает 35. С узлом 25% кольцу хватает сущности таяния (31% — герою 38), поясу — нет: ему на удачу нужна ступень
        от 36%, кольцу хватило бы и ступени от 31% (от 26% — 32,5, мало). Огонь того же кольца: надетое 30 + 18 = 48% даёт 60, новое с
        сущностью изоляции 31–35% — от 25 + 38 = 63 до 37 + 43 = 80, прибавка 3–20."""
        d = self.dressed(self.NODE, ring=self.maker().ring(own=30))
        ways = {w['slot']: w for w in d.new_item_ways('res_cold', 35, extra={'res_fire': 200})}
        self.assertEqual([(bool(ways[s]['essence']), ways[s]['floor']) for s in ('ring', 'belt')], [(True, 31), (False, 36)])
        way = next(w for w in d.new_item_ways('res_fire', 3) if w['slot'] == 'ring')
        self.assertEqual((way['worn'], way['lo'], way['hi']), (35, 3, 20))

    def test_an_amulet_for_the_minions_closes_no_need(self):
        """«Талисман некроманта»: строки амулета — приспешникам, и ни сущность на синий амулет, ни новый амулет нужды героя не
        закрывают. Без узла — закрывают: сущность таяния на синем амулете — те же 31–35%."""
        blue = self.thing('Амулеты', 'Волшебный', 'Солнечный амулет пробы', OWN + '+13(10-15) к духу',
                          PRE + '+35(30-40) к максимуму здоровья', ilvl=82)
        for boosts, essence, new in ((None, {('essence', 'amulet/'): (31, 35)}, True), (self.GONE, {}, False)):
            d = self.dressed(boosts, amulet=blue)
            self.assertEqual({k: v for k, v in self.means(d).items() if k[1] == 'amulet/'}, essence)
            self.assertEqual('amulet' in [w['slot'] for w in d.new_item_ways('res_cold', 9)], new)

    def test_the_roll_to_wait_for_is_a_number_of_the_item(self):
        """Новое кольцо с рубином под холод (сущность 31–35%, герою 38–43) вместо надетого «+30% к огню» с узлом 25%. Надетое даёт
        огня 37 (37,5), новое с нижней границей 20% — 25; огня 80 при пределе 75, терять можно 5 — своё свойство должно дать 32.
        Это 26% (32,5), а не 25% (31,25) и не 27%, как вышло бы числами предмета."""
        ring = self.thing('Кольца', 'Редкий', 'Проба', OWN + '+30(20-30)% к сопротивлению огню', PRE + '+35(30-40) к максимуму здоровья',
                          base='Кольцо с рубином', ilvl=82)
        d = self.author_numbers(self.dressed(self.NODE, ring=ring), res_fire=80, res_cold=61, res_lightning=75, res_chaos=75)
        way = next(w for w in d.new_item_ways('res_cold', 14) if w['slot'] == 'ring')
        self.assertEqual((way['lo'], way['hi'], [(o['stat'], o['min'], o['lo'], o['hi']) for o in way['ownNeed']]),
                         (38, 43, [('res_fire', 26, 20, 30)]))
        cold = next(r for r in d.needs() if r['id'] == 'res_cold')
        rows = [(str(a['where']), str(a['own']), a['lo'], a['hi']) for a in (cold['fixes'] + cold['alts'])]
        self.assertIn(('Кольцо', 'огонь от 26%', 38, 43), rows)

    def test_an_attribute_line_is_weighed_by_the_hero_number(self):
        """Держится ли на строке «+9 к ловкости» кольца требование перчаток. С узлом 25% строка даёт 11 (11,25): 61 − 11 = 50 — меньше
        51, строка нужна; без узла 61 − 9 = 52 — хватает. Повышение дерева 10%: 56 × 1,1 = 61,6 → 62, без кольца 47 × 1,1 = 51,7 → 52 — меньше
        53. С «Талисманом» 18 силы амулета герою не идут: на них не держится ничего."""
        make = self.maker()

        def kind(slot, item, attr, need, have, boosts=None):
            word = {'dex': 'Ловкость', 'str': 'Сила'}[attr]
            gloves = self.thing('Перчатки', 'Обычный', 'Шёлковые перчатки', props=['Энергетический щит: 20'], req='Требуется: Уровень 1, %d %s' % (need, word))
            d = self.dressed(boosts, {attr: have}, **{slot: item, 'gloves': gloves})
            line = next(m for m in item['mods'] if d.mod_passport(item, m)['stats'].get(attr))
            return d._attr_kind(slot + '/', item, line, [attr])
        self.assertEqual([kind('ring', make.ring(), 'dex', 51, (61, 0), b) for b in (None, self.NODE)], ['unknown', 'need'])
        self.assertEqual([kind('ring', make.ring(), 'dex', n, (56, 10)) for n in (52, 53)], ['unknown', 'need'])
        self.assertEqual([kind('amulet', make.amulet(), 'str', 30, (40, 0), b) for b in (None, self.GONE)], ['need', 'unknown'])


class WindowTest(unittest.TestCase):
    """Окно F2 целиком: строка доли — словами на языке страницы, «не в счёт» — без строк, что уже в счёте."""

    BELT = '\n'.join(['Класс предмета: Пояса', 'Редкость: Редкий', '%s', 'Ремень из сыромятной кожи', '--------',
                      'Уровень предмета: 80', '--------',
                      '{ Префикс "Проба" (Уровень: 1) }', '%s', ''])
    LEFT = '25(20-30)% усиление бонусов, полученных от левого надетого кольца'

    def setUp(self):
        import server
        import test_server
        self.ts = test_server
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / 'Client.txt').write_text(test_server.LOG, encoding='utf-8')
        slots = [{'id': i, 'name': n, 'classes': [c], 'gear': c} for i, n, c in (('ring1', 'Кольцо 1', 'Ring'), ('ring2', 'Кольцо 2', 'Ring'),
                                                                                 ('belt', 'Пояс', 'Belt'))]
        plan = dict(test_server.PLAN, slots=test_server.PLAN['slots'] + slots,
                    stages=[{'id': 'start', 'name': 'Старт', 'stats': ['res_fire', 'res_cold', 'res_lightning']}])
        (root / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        self.app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs')
        with self.app.cond:
            self.app.load_plan()
            self.app.poll_log(initial=True)
            self.app.attach_run()
        if not hands.bonus_rules(self.app.catalog):
            self.skipTest('каталог без раздела bonuses')

    def copy(self, text, ts, lang='ru'):
        self.assertTrue(self.app.take_copy(text, ts=ts))
        cp = self.app.view(lang)['copy']
        return {r['slot']: r for r in cp['rows']}

    def wear(self, slot, text, ts):
        self.assertTrue(self.app.take_copy(text, ts=ts))
        self.assertTrue(self.app.wear({'row': 'slot:%s:' % slot}))

    def test_belt_for_the_left_ring(self):
        """Кольцо 1 с огнём 20%, пояс «25% усиление … левого кольца»: огонь героя 20 → 25, строка говорит, чьи бонусы и что их меняет;
        строка пояса — в счёте, в «не в счёт» её нет. Кольца 1 нет — огня она не даёт, и окно её называет."""
        belt = self.BELT % ('Проба', self.LEFT)
        said = self.LEFT.replace('(20-30)', '')
        row = self.copy(belt, 10.0)['belt']
        self.assertNotIn('share', row['st'])
        self.assertIn('не в счёт: ' + said, [str(o['text']) for o in row['answer']['offs']])
        self.wear('ring1', self.ts.RING_A, 20.0)
        row = self.copy(belt, 30.0)['belt']
        line = next(ln for ln in row['st']['lines'] if ln['id'] == 'res_fire')
        self.assertEqual((line['now'], line['new']), (20, 25))
        self.assertEqual({k: row['st']['share'][k] for k in ('id', 'v', 'was', 'of', 'name')},
                         {'id': None, 'v': 1.25, 'was': 1, 'of': 'Кольцо 1', 'name': 'Ремень из сыромятной кожи'})
        self.assertEqual(row['answer']['offs'], [])
        # на странице другого языка — слова этого языка
        for lang, name, of in (('en', 'Rawhide Belt', 'Ring 1'), ('ja', '生皮のベルト', '指輪1')):
            rows = json.loads(self.app.view_json(lang))['copy']['rows']
            share = next(r for r in rows if r['slot'] == 'belt')['st']['share']
            self.assertEqual((share['name'], share['of']), (name, of))


if __name__ == '__main__':
    unittest.main()
