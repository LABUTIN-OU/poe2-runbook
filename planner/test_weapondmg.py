# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Урон оружия одним числом (weapondmg): чтение подсказки, счёт игры, замена статов слота, сравнение предметов.
Запуск: python -m unittest planner.test_weapondmg"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import heromodel  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import pinned  # noqa: E402
import weapondmg as wd  # noqa: E402

PCT, SPEED = 'local_physical_damage', 'local_attack_speed'
FLAT = 'local_minimum_added_physical_damage_local_maximum_added_physical_damage'
LEVEL, ACCURACY = 'melee_skill_gem_level', 'local_accuracy_rating'
_CAT = {}


def current():
    """Каталог текущих данных игры 1.0 — один на прогон."""
    if 'cat' not in _CAT:
        _CAT['cat'] = gamedata.load(pinned.HERE.parent / 'catalog' / 'data') if pinned.new_world() else None
    return _CAT['cat']


def adds(pct=0, speed=0, **flat):
    return {'pct': pct, 'speed': speed, 'flat': {t: list(v) for t, v in flat.items()}}


class CountTest(unittest.TestCase):
    """Счёт игры: белые числа базы, прибавки — и числа подсказки настоящих предметов."""

    def test_numbers_of_real_daggers(self):
        """Числа — с предметов из игры (клиент 1.0): Простой кинжал 6–14 с 93% — «12-27»; с 40% и скоростью 6% — «8-20» и
        2,02; Нож скорняка 8–21 с 83% и скоростью 8% — «15-38» и 1,84; Нож карги 4–9 с «от 6 до 7» — «10-16»."""
        simple = {'dmg': {'phys': [6, 14]}, 'aps': 1.9011}
        self.assertEqual(wd.count(simple, adds(93))['dmg'], {'phys': [12, 27]})
        got = wd.count(simple, adds(40, 6))
        self.assertEqual((got['dmg'], round(got['aps'], 2)), ({'phys': [8, 20]}, 2.02))
        got = wd.count({'dmg': {'phys': [8, 21]}, 'aps': 1.7007}, adds(83, 8))
        self.assertEqual((got['dmg'], round(got['aps'], 2)), ({'phys': [15, 38]}, 1.84))
        self.assertEqual(wd.number(got, ('phys',)), 26.5 * 1.84)
        got = wd.count({'dmg': {'phys': [4, 9], 'cold': [1, 3]}, 'aps': 1.7986}, adds(phys=(6, 7)))
        self.assertEqual(got['dmg'], {'phys': [10, 16], 'cold': [1, 3]})
        self.assertAlmostEqual(wd.number(got, ('phys',)), 23.4)                # холод планом не назван — в счёт не идёт
        self.assertAlmostEqual(wd.number(got, ('phys', 'cold')), 27.0)

    def test_quality_multiplies_physical_only(self):
        """Качество умножает физический урон вместе с процентами свойств; урон стихий и скорость оно не меняет."""
        got = wd.count({'dmg': {'phys': [10, 20], 'cold': [5, 9]}, 'aps': 2.0}, adds(50), 1.2)
        self.assertEqual((got['dmg'], got['aps']), ({'phys': [18, 36], 'cold': [5, 9]}, 2.0))

    def test_a_line_taken_off_and_put_back(self):
        """Снять строку и вернуть её — числа прежние; без вставок — числа без них; нечего снимать — None."""
        white = {'dmg': {'phys': [8, 21]}, 'aps': 1.7007}
        rec = wd.record({'dmg': {'phys': [16.0, 42.0]}, 'aps': 1.84}, adds(83, 8), adds(20), white)
        self.assertEqual(rec['white'], white)
        off = wd.changed(rec, adds(0, 8))
        self.assertEqual(off['dmg'], {'phys': [10, 25]})
        self.assertEqual(wd.changed(off, adds(83, 8))['dmg'], {'phys': [16, 43]})
        self.assertEqual(wd.bare(rec)['dmg'], {'phys': [15, 38]})
        self.assertIsNone(wd.bare(wd.record({'dmg': {'phys': [15.0, 38.0]}, 'aps': 1.84}, adds(83, 8), adds(), white)))

    def test_unknown_line_counts_white_backwards(self):
        """Числа подсказки с базой не сходятся (на предмете строка, которой программа не знает): белые числа — обратным
        счётом, и предмет остаётся со своими числами."""
        have = {'dmg': {'phys': [30.0, 60.0]}, 'aps': 2.2}
        rec = wd.record(have, adds(50, 10), adds(), {'dmg': {'phys': [8, 21]}, 'aps': 1.7})
        self.assertEqual(rec['white']['dmg'], {'phys': [20.0, 40.0]})
        self.assertAlmostEqual(rec['white']['aps'], 2.0)
        self.assertEqual(wd.changed(rec)['dmg'], {'phys': [30, 60]})

    def test_printed_lines(self):
        """Строки подсказки: виды урона, стихии одной строкой (пары чисел), скорость; без скорости атаки — не оружие."""
        names = {'Physical Damage': 'phys_damage', 'Elemental Damage': 'elem_damage', 'Attacks per Second': 'attacks_per_second'}
        plain = [{'text': 'Physical Damage: 8-21', 'values': [8.0, 21.0]},
                 {'text': 'Elemental Damage: 5-9, 1-30', 'values': [5.0, 9.0, 1.0, 30.0]},
                 {'text': 'Attacks per Second: 1.70', 'values': [1.7]}]
        got = wd.printed(names, plain)
        self.assertEqual(got, {'dmg': {'phys': [8.0, 21.0], 'elem': [6.0, 39.0]}, 'aps': 1.7})
        self.assertAlmostEqual(wd.number(got, ('phys',)), 14.5 * 1.7)
        self.assertAlmostEqual(wd.number(got, ('phys', 'fire')), 37 * 1.7)
        self.assertIsNone(wd.printed(names, plain[:2]))

    def test_own_numbers_for_the_hero(self):
        """Собственные числа оружия, от которых зависит урон героя: урон вида — средний, крит — прибавкой и процентом, прочие свойства самого
        оружия — своим кодом, чужие — нет; качество — только физическому."""
        base = {'weapon': {'dmg': {'phys': [10, 20], 'cold': [5, 9]}, 'aps': 2.0, 'crit': 5.0}}
        sums = {wd.PCT: 50, wd.SPEED: 10, wd.CRIT: 20, wd.CRIT_ADD: 5, 'local_minimum_added_fire_damage': 3, 'local_maximum_added_fire_damage': 5,
                'local_accuracy_rating': 40, 'base_maximum_life': 30}
        self.assertEqual({k: round(v, 3) for k, v in wd.numbers(base, sums, 1.2).items() if v},
                         {'phys': 27.0, 'fire': 4.0, 'cold': 7.0, 'speed': 2.2, 'crit': 12.0, 'local_accuracy_rating': 40})
        self.assertIsNone(wd.numbers({}, sums))
        self.assertEqual([wd.number_of(c) for c in (wd.PCT, 'local_maximum_added_fire_damage', wd.SPEED, wd.CRIT, wd.CRIT_ADD, 'local_accuracy_rating')],
                         ['phys', 'fire', 'speed', 'crit', 'crit', 'local_accuracy_rating'])

    def test_numbers_shown_to_the_player(self):
        self.assertEqual([wd.whole(v) for v in (48.76, 9.44, 9.96, 0, None, 12.5)], [49, 9.4, 10, 0, 0, 12])
        self.assertEqual([wd.seen(v) for v in (31.45, 34.2, 9.96, 0, None, 99.96, 148.76)], [31.4, 34.2, 10, 0, 0, 100, 149])


class World(unittest.TestCase):
    def setUp(self):
        self.cat = current()
        if self.cat is None:
            self.skipTest(pinned.NEW_WORLD)

    def dagger(self, base, dmg, aps, *mods, lang='ru', rarity=None):
        """Кинжал, как его пишет клиент языка lang: строки урона, скорости, свойства."""
        L = self.cat['lang'][lang]
        word = {k: w for w, k in L['props'].items()}
        ru = lang == 'ru'
        cls = next(w for w, c in L['classes'].items() if c == 'Dagger')
        name = (L.get('bases') or {}).get(base) or base
        rare = rarity or (('Редкий' if ru else 'Rare') if mods else ('Обычный' if ru else 'Normal'))
        head = ['%s: %s' % ('Класс предмета' if ru else 'Item Class', cls), '%s: %s' % ('Редкость' if ru else 'Rarity', rare)]
        head += ['Проба', name] if mods else [name]
        out = head + ['--------', '%s: %s' % (word['phys_damage'], dmg), '%s: %s' % (word['attacks_per_second'], aps), '--------',
                      '%s: 33' % ('Уровень предмета' if ru else 'Item Level')]
        if mods:
            out += ['--------'] + list(mods)
        return itemcopy.identify(self.cat, itemcopy.parse('\n'.join(out) + '\n'))

    def step(self, *order, slot='weapon', gear='Dagger', **more):
        """Билд на шаге с одним слотом и своим списком статов у него."""
        lists = {slot: {'order': [{'id': s} for s in order], 'sum': [], 'tie': []}}
        return dict({'slots': [{'id': slot, 'name': 'Оружие', 'gear': gear, 'specs': [gear]}], 'keys': {slot: slot + '/'},
                     'lists': lists, 'stats': [], 'goals': [], 'floors': {}}, **more)

    def table(self, *refs):
        return gamedata.with_stats(self.cat, None, refs)[0]


class MeasuredTest(World):
    """Список слота: статы, что меняют само оружие, — одним статом «Урон оружия»."""

    def test_weapon_lines_become_one_stat(self):
        """Процент и скорость атаки встают одним статом на место первого; прочие статы слота — на своих местах; порог автора
        на физический урон в сравнении не решает; исходные каталог и билд — прежние."""
        cat = self.table(PCT, SPEED)
        at = self.step('crit', PCT, SPEED, 'res_fire', floors={'weapon/': [{'stat': PCT, 'min': 80}, {'stat': 'crit', 'min': 5}]})
        before = copy.deepcopy(at)
        arm, plan = wd.measured(cat, at)
        self.assertEqual([x['id'] for x in plan['lists']['weapon']['order']], ['crit', 'weapon_damage', 'res_fire'])
        self.assertEqual(plan['floors']['weapon/'], [{'stat': 'crit', 'min': 5}])
        self.assertEqual(at, before)
        self.assertNotIn('weapon_damage', cat['stats']['stats'])
        st = arm['stats']['stats']['weapon_damage']
        self.assertEqual((st['weapon'], st['ids']), (('phys',), []))
        self.assertEqual(set(st['parts']), {PCT, SPEED, FLAT})          # число урона план не назвал — в счёт оно идёт
        self.assertIs(wd.measured(cat, at)[0], arm)                     # один и тот же каталог: его кэши живут
        self.assertEqual(wd.part_for(arm, 'weapon_damage', ['local_attack_speed_+%']), SPEED)
        self.assertEqual(wd.part_for(arm, 'weapon_damage', ['base_maximum_life']), 'weapon_damage')

    def test_types_follow_the_list(self):
        """Виды урона — те, что назвал план: урон стихий на оружии — вместе с физическим и скоростью атаки."""
        cat = self.table(PCT)
        arm, plan = wd.measured(cat, self.step(PCT, 'weapon_elem'))
        self.assertEqual([x['id'] for x in plan['lists']['weapon']['order']], ['weapon_damage_phys_fire_cold_lightning'])
        self.assertEqual(arm['stats']['stats']['weapon_damage_phys_fire_cold_lightning']['weapon'], ('phys', 'fire', 'cold', 'lightning'))

    def test_nothing_to_merge_is_the_same_plan(self):
        """Одна скорость атаки без вида урона, слот без оружия, жезл, план без списков — список как был."""
        cat = self.table(PCT, SPEED)
        for at in (self.step(SPEED, 'crit'), self.step(PCT, slot='gloves', gear='Gloves'), self.step(PCT, gear='Wand'),
                   dict(self.step(PCT), lists=None)):
            got = wd.measured(cat, at)
            self.assertIs(got[0], cat)
            self.assertIs(got[1], at)

    def test_name_in_every_language(self):
        """Название — на каждом языке страниц, у которого есть слова подсказки: «Урон оружия: физический урон × атак в
        секунду»."""
        arm, _ = wd.measured(self.table(PCT, SPEED), self.step(PCT, SPEED))
        self.assertEqual(arm['lang']['ru']['statNames']['weapon_damage'],
                         ['Урон оружия: физический урон × атак в секунду', 'Урон оружия'])
        self.assertEqual(arm['lang']['en']['statNames']['weapon_damage'],
                         ['Weapon damage: physical damage × attacks per second', 'Weapon damage'])
        for code in (x['code'] for x in i18n.languages()):
            if code in arm['lang']:
                full, short = arm['lang'][code]['statNames']['weapon_damage']
                self.assertIn(' × ', full, code)
                self.assertTrue(full.startswith(short), code)
                self.assertTrue(code == 'ru' or 'Урон' not in full, code)


class CompareTest(World):
    """Сравнение кинжалов: решает урон, а не проценты на предмете."""

    def answer(self, worn, new):
        cat = self.table(PCT, SPEED)
        arm, plan = wd.measured(cat, self.step(PCT, SPEED))
        return herostats.compare(arm, plan, 'weapon', 'weapon/', new, {'weapon/': {'at': 1.0, 'item': worn}}, {}, 33)

    def test_the_base_decides(self):
        """Белый Обсидиановый кинжал (10–29) против Стеклянного с 40%: процента на новом нет, а урон вдвое больше."""
        worn = self.dagger('Glass Shank', '6-10', '1.85', '40% увеличение физического урона')
        st = self.answer(worn, self.dagger('Obsidian Dagger', '10-29', '1.80'))
        self.assertEqual(st['verdict'], 'better')
        ln = st['lines'][0]
        self.assertEqual((ln['id'], ln['now'], ln['new'], ln['rel'], bool(ln.get('decides'))), ('weapon_damage', 14.8, 35.1, 137, True))

    def test_more_percent_on_a_weak_base_is_worse(self):
        """83% на Стеклянном кинжале против 40% на Обсидиановом: процент больше, урон меньше — хуже."""
        worn = self.dagger('Obsidian Dagger', '14-41', '1.80', '40% увеличение физического урона')
        st = self.answer(worn, self.dagger('Glass Shank', '7-13', '1.85', '83% увеличение физического урона'))
        self.assertEqual((st['verdict'], st['lines'][0]['now'], st['lines'][0]['new']), ('worse', 49.5, 18.5))

    def test_speed_counts(self):
        """Те же границы урона, скорость атаки выше — лучше на её процент."""
        worn = self.dagger('Skinning Knife', '15-38', '1.70', '83% увеличение физического урона')
        st = self.answer(worn, self.dagger('Skinning Knife', '15-38', '1.84', '83% увеличение физического урона',
                                           '8% повышение скорости атаки'))
        self.assertEqual((st['verdict'], st['lines'][0]['rel']), ('better', 8))

    def test_same_damage_is_not_a_difference(self):
        """Урон, что игрок видит одним числом, — одинаковый: 93% и 94% на той же базе ничего не решают."""
        one = self.dagger('Simple Dagger', '12-27', '1.90', '93% увеличение физического урона')
        two = self.dagger('Simple Dagger', '12-27', '1.90', '94% увеличение физического урона')
        st = self.answer(one, two)
        ln = st['lines'][0]
        self.assertEqual((st['verdict'], ln['now'], ln['new'], ln['delta'], bool(ln.get('decides'))), ('same', 37, 37, 0, False))

    def beside(self, worn, new, worth=None, group='sum'):
        """Уровень умений и урон оружия складываются (или уровень решает первым), меткость — «если остальное равно»;
        worth — сколько урона герою даёт единица стата (сервер: invest.Damage.worth)."""
        lists = {'order': [], 'sum': [{'id': PCT}, {'id': FLAT}, {'id': SPEED}], 'tie': [{'id': ACCURACY}]}
        lists[group] = [{'id': LEVEL}] + lists[group]
        arm, plan = wd.measured(self.table(PCT, FLAT, SPEED, LEVEL, ACCURACY), dict(self.step(), lists={'weapon': lists}))
        hero = dict(heromodel.context(arm, level=31), worth={'weapon': worth or {}})
        return herostats.compare(arm, plan, 'weapon', 'weapon/', new, {'weapon/': {'at': 1.0, 'item': worn}}, {}, 33, hero=hero)

    def test_a_skill_level_weighs_what_it_gives(self):
        """Кинжал автора: урон 37 → 25 и +1 к уровню умений. Уровень — 5,7% урона героя, треть урона кинжала — 13%:
        хуже. Долей своего лучшего аффикса уровень (целый аффикс) перевешивал. План, где уровень решает первым, — по-прежнему он."""
        worn = self.dagger('Simple Dagger', '12-27', '1.90', '93% увеличение физического урона')
        new = self.dagger('Skinning Knife', '8-21', '1.70', '+1 к уровню всех камней умений ближнего боя')
        worth = {'weapon_damage': 0.0107, LEVEL: 0.057}
        st = self.beside(worn, new, worth)
        d = {ln['id']: ln['d'] for ln in st['lines']}
        self.assertEqual((st['verdict'], st['by']['id']), ('worse', 'weapon_damage'))
        self.assertAlmostEqual(d[LEVEL] / d['weapon_damage'], 0.057 / (0.0107 * (24.65 - 37.05)), delta=0.02)
        self.assertEqual(self.beside(worn, new)['verdict'], 'better')
        self.assertEqual(self.beside(worn, new, worth, group='order')['verdict'], 'better')
        # уровень, который урона не прибавляет (умение героя — не ближнего боя), ничего и не решает
        equal = self.dagger('Simple Dagger', '12-27', '1.90', '93% увеличение физического урона', '+1 к уровню всех камней умений ближнего боя')
        self.assertEqual([self.beside(worn, equal, {'weapon_damage': 0.0107, LEVEL: v})['verdict'] for v in (0.057, 0.0)], ['better', 'same'])

    def test_five_percent_of_damage_is_a_difference(self):
        """Урон 37 → 34 (−8%) и +30 к меткости: не «почти равны», хуже; 37 → 36 (−2%) — почти так же: меткость, что стоит в «если
        остальное равно», слова не меняет."""
        worn = self.dagger('Simple Dagger', '12-27', '1.90', '93% увеличение физического урона')
        got = []
        for dmg, aps in (('11-25', '1.90'), ('12-26', '1.90'), ('13-28', '1.90')):
            st = self.beside(worn, self.dagger('Simple Dagger', dmg, aps, '+30 к меткости'))
            got.append((st['lines'][0]['new'], st['lines'][0]['rel'], st['verdict'], st['byTie']))
        self.assertEqual(got, [(34.2, -8, 'worse', False), (36.1, -2, 'same', False), (39, 5, 'better', False)])

    def test_the_percent_is_of_the_numbers_shown(self):
        """Процент у края строки сходится с числами в ней: 31,5 → 34,2 — это +9%, а «32 → 34» игрок счёл бы за +6%."""
        for one, two in (('10-23', '11-25'), ('9-17', '10-19'), ('20-45', '23-51'), ('60-140', '66-151')):
            st = self.answer(self.dagger('Simple Dagger', one, '1.90'), self.dagger('Simple Dagger', two, '1.90'))
            ln = st['lines'][0]
            self.assertTrue(ln['arm'])
            self.assertEqual(ln['rel'], round((ln['new'] / ln['now'] - 1) * 100), (one, two))
            self.assertEqual(st['verdict'], 'better')

    def test_any_client_language(self):
        """Копия английского клиента — то же число: слова подсказки берутся из слоя языка."""
        ru = self.dagger('Skinning Knife', '15-38', '1.84', '83% увеличение физического урона', '8% повышение скорости атаки')
        en = self.dagger('Skinning Knife', '15-38', '1.84', '83% increased Physical Damage', '8% increased Attack Speed', lang='en')
        a, b = (itemstats.passport(self.cat, x)['weapon'] for x in (ru, en))
        self.assertEqual((a['dmg'], a['aps'], a['add'], a['white']), (b['dmg'], b['aps'], b['add'], b['white']))
        self.assertEqual((a['add']['pct'], a['add']['speed']), (83, 8))


class DataTest(World):
    def test_every_weapon_base_has_its_numbers(self):
        """Белые числа — у каждой базы класса, что бьёт сам (границы урона, атак в секунду); у жезлов, посохов чар и
        скипетров урона в подсказке нет — нет и записи."""
        arms = wd.classes(self.cat)
        self.assertTrue({'Dagger', 'Bow', 'Crossbow', 'Spear', 'One Hand Sword', 'Two Hand Mace', 'Warstaff'} <= arms)
        self.assertFalse(arms & {'Wand', 'Staff', 'Sceptre', 'Focus', 'Quiver', 'Ring'})
        bare = []
        for b in self.cat['bases'].values():
            if b['class'] in arms:
                w = wd.white_of(b)
                self.assertTrue(w and 0.3 < w['aps'] < 4, b['name'])
                if not w['dmg']:
                    bare.append(b['name'])
                self.assertTrue(all(0 <= lo <= hi and hi > 0 for lo, hi in w['dmg'].values()), b['name'])
        self.assertEqual(set(bare), {'Energy Blade'})         # клинок умения: урон ему даёт умение, а не база
        self.assertEqual(wd.white_of(next(b for b in self.cat['bases'].values() if b['name'] == 'Simple Dagger')),
                         {'dmg': {'phys': [6, 14]}, 'aps': 1.9011})


if __name__ == '__main__':
    unittest.main()
