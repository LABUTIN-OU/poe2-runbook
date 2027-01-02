# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Урон атак от щита в руке: узлы «#% увеличение урона от атак за каждые 75 брони и уклонения предмета на надетом щите»
(attack_damage_+%_per_75_armour_or_evasion_on_shield).

Правило игры. «Броня и уклонение предмета» — числа, что написаны на самом щите: с качеством, вставками и его аффиксами, но без
процентов героя. Броня и уклонение складываются, неполные 75 не в счёт — так читает строку Path of Building (ModParser: PerStat по
сумме ArmourOnWeapon 2 и EvasionOnWeapon 2, целое вниз); слова разработчика об этом нет. Баклер, тарджет, гербовый и ростовой щит —
всё щиты.

Программа: herodamage.MODS (per — shieldGuard), число щита — heroinput.shield_guard, замена предмета — invest.Damage.context. Числа в
проверках посчитаны рукой. Запуск: python -m unittest planner.test_shielddamage"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import herodamage  # noqa: E402
import heroinput  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import pinned  # noqa: E402
import test_invest as ti  # noqa: E402
from test_craftdesk import item_text  # noqa: E402

REAL = Path(HERE).parent / 'catalog' / 'data'
PER = 'attack_damage_+%_per_75_armour_or_evasion_on_shield'
TAKE = '2026/12/20 21:12:00 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: Проба\n'


def shield(armour=None, evasion=None, cls='Тарджеты', base='Серповидный тарджет'):
    """Копия щита с такими числами."""
    props = ['%s: %d' % (w, v) for w, v in (('Броня', armour), ('Уклонение', evasion)) if v is not None]
    return item_text(cls, 'Редкий', 'Проба', base, props=props, ilvl=30)


@unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
class GuardTest(unittest.TestCase):
    """Сколько полных 75 на щите."""

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(REAL)

    def guard(self, *texts):
        return heroinput.shield_guard(self.cat, [itemcopy.identify(self.cat, itemcopy.parse(t)) for t in texts])

    def test_armour_and_evasion_add_up_first(self):
        """120 + 110 = 230, это 3 раза по 75 (врозь было бы 1 + 1); 74 — ни одного, 75 — один, 149 — один, 150 — два."""
        self.assertEqual(self.guard(shield(120, 110)), 3)
        buckler = [self.guard(shield(None, v, 'Баклеры', 'Железный баклер')) for v in (74, 75, 149, 150)]
        self.assertEqual(buckler, [0, 1, 1, 2])

    def test_only_a_shield_counts(self):
        """Броня доспеха и пустая рука числа щита не дают."""
        body = item_text('Нательные доспехи', 'Редкий', 'Проба', 'Ратное облачение', props=['Броня: 900'])
        self.assertEqual((self.guard(body), self.guard(body, shield(100, 50)), heroinput.shield_guard(self.cat, [None])), (0, 2, 0))


class ScaledTest(unittest.TestCase):
    """Строка узла в счёте урона: 4% за каждые 75 при трёх полных — 12% увеличения, и складывается с другими увеличениями."""

    @staticmethod
    def one(mods, guard, tag='attack', holder='hero'):
        src = {'holder': holder, 'tags': {tag}, 'hit': {'physical': [80.0, 120.0]}, 'dot': {}, 'crit': 0.0, 'stats': {}, 'own': {},
               'time': 1.0, 'cd': 0.0, 'uses': 0}
        x = herodamage.scaled(src, mods, {'shieldGuard': guard})
        return round(x['hit']['physical'], 6), x['unknown']

    def test_attacks_of_the_hero(self):
        self.assertEqual(self.one({PER: 4}, 3), (112.0, []))
        self.assertEqual(self.one({PER: 4, 'attack_damage_+%': 30}, 3), (142.0, []))       # 30 + 12, а не 1,3 × 1,12 = 145,6
        self.assertEqual(self.one({PER: 4}, 0), (100.0, []))

    def test_spells_and_minions_are_not_attacks_of_the_hero(self):
        self.assertEqual((self.one({PER: 4}, 3, tag='spell')[0], self.one({PER: 4}, 3, holder='minion')[0]), (100.0, 100.0))


class HeroTest(ti.HeroCase):
    """Герой с кинжалом, щитом и обоими узлами дерева (4% и 2%): весь его урон — «Удар гадюки» кинжалом."""
    slots = ti.SLOTS + [{'id': 'offhand', 'name': 'Вторая рука', 'classes': ['Targe', 'Buckler'], 'gear': 'Targe'}]
    log_text = ti.LOG + TAKE % 'shield9' + TAKE % 'block17'

    def dressed(self, *numbers):
        self.wear(self.dagger())
        self.wear(shield(*numbers), 'offhand')
        return self.hero()[0]

    def item(self, *numbers):
        return itemcopy.identify(self.cat, itemcopy.parse(shield(*numbers)))

    def test_damage_of_the_hero(self):
        """Щит 120 + 110 — три раза по 75, 6% × 3 = 18% увеличения; без щита — ничего; щит 300 + 150 — шесть раз, 36%."""
        h = self.dressed(120, 110)
        off = h.keys['offhand']
        bare = h.damage({off: None})
        self.assertTrue(bare > 0)
        self.assertAlmostEqual(h.damage0 / bare, 1.18, places=6)
        self.assertAlmostEqual(h.damage({off: self.item(300, 150)}) / bare, 1.36, places=6)
        self.assertAlmostEqual(h.damage({off: self.item(40, 34)}) / bare, 1.0, places=6)

    def test_quality_of_the_shield_is_damage(self):
        """Качество щита 0 → 20%: 100 + 100 станет 120 + 120, полных 75 — три вместо двух: 1,18 / 1,12 = на 5% больше урона. Словами строка
        говорит итог героя, а под ним — из чего он: по 30 уклонения и брони к его 150."""
        self.dressed(100, 100)
        h, view = self.hero()
        places = invest.Invest(h, ti.resource(self.cat, "Armourer's Scrap"), view).answer()['opts']
        self.assertAlmostEqual(next(o for o in places if o['slot'] == 'offhand')['mid']['damage'], 1.18 / 1.12, places=6)
        row = next(r for r in self.ask("Armourer's Scrap")['rows'] if r['sub'] == 'Вторая рука')
        self.assertEqual((row['note'], row['value']), ('качество 0 → 20%', 'урон +5% · выживаемость +4%'))
        self.assertEqual({x.split()[0] for x in str(row['line']).split(' · ')}, {'уклонение', 'броня'})


if __name__ == '__main__':
    unittest.main()
