# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Доля бонусов второй руки: фокус при посохе («Орудия власти», Instruments of Power) — герою половина.

Правило игры: узел Восхождения Ученицы Варашты даёт «You can equip a Focus while wielding a Staff» и «50% reduced
bonuses gained from Equipped Focus» (свойство игры focus_mod_effect_+% −50; правила рук — catalog/extra/hands.json,
effect у исключения instruments-of-power). Вики (Instruments of Power, Mechanics): свойства фокуса и вставок в нём —
половиной числа, «+# к уровню всех … умений» не округляется ниже 1.

Программа: hands.shares / handed — доля вещи в наборе надетого (фокус и посох в одном наборе — пара рук);
itemstats.shared — паспорт числами героя; модель героя (heromodel.totals), суммы (herostats.gear_sums), сравнение
(herostats.compare: «было» и «стало» — своими наборами, смена посоха при фокусе — moved), атрибуты (wearcheck) — с долей.
Числа самой вещи (строки плитки слота, цели по стату) — как на вещи.
Запуск: python -m unittest planner.test_focusshare"""
import copy
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import hands  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import pinned  # noqa: E402
from test_craftdesk import item_text  # noqa: E402

REAL = Path(HERE).parent / 'catalog' / 'data'
# свои статы плана автора (hc-ssf-dov-chaos, build.json 18.12): уровень камней и урон хаосом и чарами
DEFS = [{'id': 'own_gem_level', 'name': 'Уровень камней',
         'lines': ['chaos_spell_skill_gem_level_+', 'spell_skill_gem_level_+', 'projectile_skill_gem_level_+']},
        {'id': 'own_caster_damage', 'name': 'Урон хаосом и чарами',
         'lines': ['chaos_damage_+%', 'spell_damage_+%', 'wand_mod_all_spell_damage_+%_final', 'staff_mod_all_spell_damage_+%_final']}]
PRE, SUF = '{ Префикс "Проба" (Уровень: 1) }\n', '{ Суффикс "Проба" (Уровень: 1) }\n'
# правила рук учебного каталога: исключение с долей и исключение без неё
MINI = {'hands': {'exceptions': [{'id': 'iop', 'main': 'Staff', 'off': 'Focus', 'effect': {'value': -50, 'levelsAtLeast': 1}},
                                 {'id': 'lotw', 'main': 'Talisman', 'off': 'Sceptre'}]},
        'stats': {'stats': {'lvl': {'ids': ['spell_skill_gem_level_+', 'chaos_spell_skill_gem_level_+']}, 'x': {'ids': ['x']}}}}


def pp(**stats):
    """Паспорт из одних частей-суффиксов: стат -> число."""
    return {'stats': dict(stats), 'parts': {k: [{'v': v, 'src': 'suffix', 'text': k}] for k, v in stats.items()},
            'layered': [], 'local': {}, 'req': {}, 'props': {}}


class RuleTest(unittest.TestCase):
    def setUp(self):
        self.cat = copy.deepcopy(MINI)

    def test_share_only_beside_the_main_class(self):
        self.assertEqual(hands.effects(self.cat), [('Staff', 'Focus', 0.5, 1, 'iop')])
        self.assertEqual(hands.shares(self.cat, ['Staff', 'Focus', 'Helmet']), [None, (0.5, 1, 'iop'), None])
        self.assertEqual(hands.shares(self.cat, ['Focus', 'Staff']), [(0.5, 1, 'iop'), None])
        # жезл с фокусом — без исключения, фокус один (основная пуста) — тоже
        self.assertEqual(hands.shares(self.cat, ['Wand', 'Focus']), [None, None])
        self.assertEqual(hands.shares(self.cat, ['Focus']), [None])
        # исключение без доли («Царь дикой природы») и каталог без правил рук — долей нет
        self.assertEqual(hands.shares(self.cat, ['Talisman', 'Sceptre']), [None, None])
        self.assertEqual(hands.shares({}, ['Staff', 'Focus']), [None, None])
        self.assertEqual(hands.share_of(self.cat, [(pp(), 'Staff'), (pp(), 'Focus')]), {'id': 'iop', 'v': 0.5})
        self.assertIsNone(hands.share_of(self.cat, [(pp(), 'Wand'), (pp(), 'Focus')]))

    def test_handed_halves_once(self):
        staff, focus = pp(x=10), pp(x=10, lvl=1)
        same = [(staff, 'Wand'), (focus, 'Focus')]
        self.assertEqual(hands.handed(self.cat, same), same)
        got = hands.handed(self.cat, [(staff, 'Staff'), (focus, 'Focus')])
        self.assertIs(got[0][0], staff)
        self.assertEqual((got[1][0]['stats'], got[1][0]['share']), ({'x': 5, 'lvl': 1}, 0.5))
        # уже взятый долей — второй раз не берётся; тот же паспорт с той же долей — тот же ответ
        self.assertEqual(hands.handed(self.cat, got), got)
        self.assertIs(hands.handed(self.cat, [(staff, 'Staff'), (focus, 'Focus')])[1][0], got[1][0])

    def test_level_line_rounds_down_but_not_below_one(self):
        for v, want in ((1, 1), (2, 1), (3, 1), (4, 2), (5, 2)):
            self.assertEqual(itemstats.shared(self.cat, pp(lvl=v), 0.5, 1)['stats']['lvl'], want, v)
        # прочие числа — половиной, дробь остаётся
        self.assertEqual(itemstats.shared(self.cat, pp(x=41), 0.5, 1)['stats']['x'], 20.5)
        # без правила округления (at_least) — и уровень половиной
        self.assertEqual(itemstats.shared(self.cat, pp(lvl=3), 0.5)['stats']['lvl'], 1.5)
        p = pp(x=10)
        self.assertIs(itemstats.shared(self.cat, p, 1), p)


@unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
class FocusTest(unittest.TestCase):
    """Данные игры 1.0 (каталог 1.0.0.5-early, правила рук с долей «Орудий власти» от 18.12)."""

    @classmethod
    def setUpClass(cls):
        cls.cat, problems = gamedata.with_stats(gamedata.load(REAL), DEFS, ['own_gem_level', 'own_caster_damage'])
        assert not problems, problems

    def item(self, cls_ru, base, *mods, props=(), ilvl=82):
        return itemcopy.identify(self.cat, itemcopy.parse(item_text(cls_ru, 'Редкий', 'Проба', base, props=props, mods=mods,
                                                                     ilvl=ilvl)))

    def focus(self, fire=40, intel=30, es=176):
        return self.item('Фокусы', 'Фокус Тасалио', PRE + '+1 к уровню всех камней умений чар',
                         PRE + 'На 21(20-21)% больше урона от чар', SUF + '+%d(36-40)%% к сопротивлению огню' % fire,
                         SUF + '+%d(28-30) к интеллекту' % intel, props=['Энергетический щит: %d' % es])

    def staff(self):
        return self.item('Посохи', 'Раздирающий посох', PRE + '+3 к уровню всех камней умений чар хаоса')

    def wand(self):
        return self.item('Жезлы', 'Увядший жезл', PRE + '+1 к уровню всех камней умений чар')

    def passport(self, it):
        return itemstats.passport(self.cat, it)

    def test_rule_is_in_the_catalogue(self):
        self.assertIn(('Staff', 'Focus', 0.5, 1, 'instruments-of-power'), hands.effects(self.cat))

    def test_focus_passport_halves_but_level_stays_one(self):
        p = self.passport(self.focus())
        self.assertEqual((p['stats']['own_gem_level'], p['stats']['res_fire'], p['stats']['int'], p['stats']['es']), (1, 40, 30, 176))
        self.assertEqual(p['stats']['own_caster_damage'], 21)
        h = itemstats.shared(self.cat, p, 0.5, 1)
        self.assertEqual((h['stats']['own_gem_level'], h['stats']['res_fire'], h['stats']['int'], h['stats']['es']), (1, 20, 15, 88))
        # «больше» 21% → 10,5%: число стата по правилу «больше» (above_value: половина — вверх) — 11
        self.assertEqual(h['stats']['own_caster_damage'], 11)
        # требования и свойства вещи — как есть
        self.assertEqual((h['req'], h['props']), (p['req'], p['props']))

    def test_totals_halve_the_focus_only_beside_a_staff(self):
        def fire(*pairs):
            return heromodel.totals(self.cat, {}, list(pairs))['res_fire']['total']
        focus, staff, wand = self.passport(self.focus()), self.passport(self.staff()), self.passport(self.wand())
        self.assertEqual(fire((staff, 'Staff'), (focus, 'Focus')) - fire((staff, 'Staff')), 20)
        self.assertEqual(fire((wand, 'Wand'), (focus, 'Focus')) - fire((wand, 'Wand')), 40)
        # паспорт, уже взятый долей, второй раз не делится
        half = itemstats.shared(self.cat, focus, 0.5, 1)
        self.assertEqual(fire((staff, 'Staff'), (half, 'Focus')) - fire((staff, 'Staff')), 20)
        self.assertEqual(herostats.gear_sums(self.cat, [self.staff(), self.focus()])['res_fire'], 20)
        self.assertEqual(herostats.gear_sums(self.cat, [self.wand(), self.focus()])['res_fire'], 40)

    PLAN = {'slots': [{'id': 'weapon', 'name': 'Оружие', 'gear': 'Staff'},
                      {'id': 'offhand', 'name': 'Вторая рука', 'gear': 'Focus'},
                      {'id': 'helmet', 'name': 'Шлем', 'gear': 'Helmet int_armour'}],
            'stats': [{'id': 'own_gem_level'}, {'id': 'res_fire'}, {'id': 'own_caster_damage'}, {'id': 'int'}], 'goals': []}

    def worn(self, weapon=None):
        keys = herostats.hero_keys(self.PLAN)
        return {keys['weapon']: {'at': 1.0, 'item': weapon or self.staff()},
                keys['offhand']: {'at': 1.0, 'item': self.focus()}}

    def cmp(self, slot, item, worn):
        return herostats.compare(self.cat, self.PLAN, slot, herostats.hero_keys(self.PLAN)[slot], item, worn, {}, 82)

    def line(self, res, sid):
        return next((ln for ln in res['lines'] if ln['id'] == sid), None)

    def test_compare_focus_beside_a_staff(self):
        res = self.cmp('offhand', self.focus(fire=30, intel=30), self.worn())
        self.assertEqual(res['share'], {'id': 'instruments-of-power', 'v': 0.5})
        got = {ln['id']: (ln['now'], ln['new']) for ln in res['lines']}
        # числа героя: огонь и интеллект — половиной, «больше» 21% → 11, «+1 к уровню» — 1 (половина не ниже 1)
        self.assertEqual(got, {'own_gem_level': (1, 1), 'res_fire': (20, 15), 'own_caster_damage': (11, 11), 'int': (15, 15)})
        # мера слота — той же долей: −10% огня на фокусе так же «хуже», как без доли (жезл с фокусом)
        self.assertEqual(res['verdict'], 'worse')
        full = self.cmp('offhand', self.focus(fire=30, intel=30), self.worn(weapon=self.wand()))
        self.assertEqual((full['verdict'], self.line(full, 'res_fire')['d']), ('worse', self.line(res, 'res_fire')['d']))

    def test_other_slot_counts_the_focus_half_without_a_word(self):
        """Шлем при посохе и фокусе: огонь фокуса в счёте героя — половиной (герой 20 → 50), строки о доле в окне нет — она
        не задевает вещи сравнения; при жезле огонь фокуса целиком (40 → 70)."""
        helmet = self.item('Шлемы', 'Чародейская тиара', SUF + '+30(26-30)% к сопротивлению огню', props=['Энергетический щит: 97'])
        res = self.cmp('helmet', helmet, self.worn())
        self.assertNotIn('share', res)
        self.assertEqual((self.line(res, 'res_fire')['hero'], self.line(res, 'res_fire')['heroNew']), (20, 50))
        res = self.cmp('helmet', helmet, self.worn(weapon=self.wand()))
        self.assertNotIn('share', res)
        self.assertEqual((self.line(res, 'res_fire')['hero'], self.line(res, 'res_fire')['heroNew']), (40, 70))

    def test_wand_instead_of_the_staff_gives_the_focus_back_in_full(self):
        """Посох сменяют жезлом, фокус остаётся: «было» — посох и фокус половиной, «стало» — жезл и фокус целиком (moved)."""
        res = self.cmp('weapon', self.wand(), self.worn())
        ln = self.line(res, 'res_fire')
        self.assertEqual((ln['now'], ln['new']), (20, 40))
        self.assertEqual(res['share'], {'id': 'instruments-of-power', 'v': 0.5})
        # жезл против жезла при фокусе — доли нет ни там, ни там
        res = self.cmp('weapon', self.wand(), self.worn(weapon=self.wand()))
        self.assertNotIn('share', res)

    def test_attributes_of_the_focus_beside_a_staff(self):
        """Атрибуты героя (wearcheck): интеллект фокуса при посохе — половиной, при жезле — целиком; требования — как есть."""
        import wearcheck
        places = herostats.hero_keys(self.PLAN)
        st = wearcheck.hero_state(self.cat, self.PLAN, {}, [], self.worn(), places, {}, {})
        gives = {m[0]: m[3]['int'] for m in st['mine']}
        self.assertEqual(gives[places['offhand']], 15)
        st = wearcheck.hero_state(self.cat, self.PLAN, {}, [], self.worn(weapon=self.wand()), places, {}, {})
        self.assertEqual({m[0]: m[3]['int'] for m in st['mine']}[places['offhand']], 30)

    def test_wand_beside_a_bow_gives_half(self):
        """«Колдовская стрельба (Arcane Archery)»: «50% less bonuses gained from Equipped Wand». Живой герой с луком и жезлом:
        «+32 к интеллекту» на жезле сайт считает ему как +16. «+3 к уровню» — вниз до целого, «+1» — ничего: «не ниже 1»
        вики пишет только о фокусе. Жезл в основной руке (рядом со щитом) — целиком."""
        self.assertIn(('Bow', 'Wand', 0.5, 0, 'arcane-archery'), hands.effects(self.cat))

        def wand(level):
            return self.passport(self.item('Жезлы', 'Увядший жезл', PRE + '+%d к уровню всех камней умений чар' % level,
                                           SUF + '+32(31-33) к интеллекту'))
        bow, shield = (pp(), 'Bow'), (pp(), 'TowerShield')
        for level, got in ((3, 1), (1, 0)):
            half = hands.handed(self.cat, [bow, (wand(level), 'Wand')])[1][0]['stats']
            self.assertEqual((half['int'], half['own_gem_level']), (16, got))
        full = hands.handed(self.cat, [(wand(3), 'Wand'), shield])[0][0]['stats']
        self.assertEqual((full['int'], full['own_gem_level']), (32, 3))
        self.assertEqual(hands.share_of(self.cat, [bow, (wand(3), 'Wand')]), {'id': 'arcane-archery', 'v': 0.5})
        # колчан рядом с луком — целиком
        self.assertIsNone(hands.share_of(self.cat, [bow, (pp(), 'Quiver')]))

    def test_slot_card_keeps_the_item_numbers(self):
        keys = herostats.hero_keys(self.PLAN)
        card = herostats.slot_item(self.cat, self.PLAN, 'offhand', keys['offhand'], self.worn(), {})
        ln = next(x for x in card['lines'] if x['id'] == 'res_fire')
        self.assertEqual(ln['value'], 40)

    def test_staff_card_is_silent_about_the_focus(self):
        """Без посоха фокус даёт герою щит целиком, при нём — половиной. На карточке посоха строки щита нет: щит не его."""
        plan = dict(self.PLAN, stats=[{'id': 'es'}])
        keys = herostats.hero_keys(plan)
        got = {slot: [(x['id'], x['value'], x['hero'], x['without']) for x in
                      herostats.slot_item(self.cat, plan, slot, keys[slot], self.worn(), {}, hero={})['lines']] for slot in ('weapon', 'offhand')}
        self.assertEqual(got, {'weapon': [], 'offhand': [('es', 176, 88, 0)]})


if __name__ == '__main__':
    unittest.main()
