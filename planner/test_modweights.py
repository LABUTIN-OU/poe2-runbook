# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Шансы свойств колец и амулетов — по частоте игры 1.0.1. GGG сменила её в заметках к 1.0.1: скорость сотворения чар на кольцах и
амулетах — чаще на 25%, урон огнём, холодом, молнией и хаосом на кольцах — чаще примерно на 50%, регенерация здоровья на кольцах и
амулетах — реже на 20%. poe2db этих чисел ещё не показывал — вес взят прежний, умноженный (catalog/poe2db_digest.py: CHANGES).

Данные — каталог, на котором стоит программа. Числа — по весам выжимки poe2db от 24.12.2026 с этой поправкой; новая выжимка сменит
веса — числа здесь пересчитать.

Запуск: python -X utf8 -m unittest planner.test_modweights"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftdesk  # noqa: E402
import modsref  # noqa: E402
import pinned  # noqa: E402
import test_craftdesk  # noqa: E402
import test_modsref  # noqa: E402

DAMAGE = ('fire_damage_+%', 'cold_damage_+%', 'lightning_damage_+%', 'chaos_damage_+%')
CAST, REGEN = 'base_cast_speed_+%', 'base_life_regeneration_rate_per_minute'


class FrequencyTest(unittest.TestCase):
    def setUp(self):
        if not pinned.new_world():
            self.skipTest(pinned.NEW_WORLD)
        self.cat = test_craftdesk.current()
        if self.cat is None:
            self.skipTest('нет каталога с частью о крафте')

    def test_share_of_a_side(self):
        """Доля свойства на своей стороне — вес его ступеней к весу всех ступеней стороны. Посчитано по выжимке отдельно: урон
        огнём кольца — 6 ступеней по 750 из 75 500, скорость сотворения чар — 5 по 1250 из 91 950, регенерация — 7 по 800 оттуда же;
        на амулете — 6 по 1250 и 10 по 800 из 103 000. На прежних весах выходило 4,3%, 5,4%, 7,6%, 5,8% и 9,7%."""
        for slug, side, want in (('Rings', 'P', dict.fromkeys(DAMAGE, (4500, 75500, '6,0%'))),
                                 ('Rings', 'S', {CAST: (6250, 91950, '6,8%'), REGEN: (5600, 91950, '6,1%')}),
                                 ('Amulets', 'S', {CAST: (7500, 103000, '7,3%'), REGEN: (8000, 103000, '7,8%')})):
            rows = {r['key']: r for r in modsref.side_rows(self.cat, self.cat['craft']['pages'][slug], side, (), 'ru')['rows']}
            for key, (mine, total, said) in want.items():
                self.assertAlmostEqual(rows[key]['share'], mine / total, 9, (slug, key))
                self.assertEqual(craftdesk.luck_words(rows[key]['share']), said, (slug, key))

    def test_the_card_of_a_copied_ring(self):
        """«Возможные свойства» скопированного кольца (F2 и «Крафт») — по тем же весам: белому кольцу сфера кладёт свойство любой
        стороны, 4500 и 6250 из 167 450."""
        text = test_modsref.copy_text(self.cat, 'Кольца', 'Обычный', 'Проба', 'Sapphire Ring', 82)
        card = modsref.block(self.cat, test_modsref.item_of(self.cat, text))
        self.assertIsNone(card['dead'])
        odds = {r['key']: r['odds'] for side in 'PS' for r in card['sides'][side]['rows'] if r['odds']}
        self.assertEqual({k: odds[k] for k in DAMAGE + (CAST, REGEN)}, dict(dict.fromkeys(DAMAGE, '2,7%'), **{CAST: '3,7%', REGEN: '3,3%'}))


if __name__ == '__main__':
    unittest.main()
