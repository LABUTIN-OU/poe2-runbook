# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Копии предметов для проверок (itemtext.py): на каждом языке клиента программа узнаёт в них то, что в них положено. Копия, в
которой свойство не узнано, показала бы страницы без него, и «чисто» о них ничего бы не говорило.

Запуск: python -m unittest planner.test_itemtext
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamedata  # noqa: E402
import invest  # noqa: E402
import itemcopy  # noqa: E402
import itemtext  # noqa: E402
import lang_pages as lp  # noqa: E402
import waystone  # noqa: E402

CATALOG = Path(__file__).resolve().parent.parent / 'catalog' / 'data'


class CopyTest(unittest.TestCase):
    """Вещи проверки языка (lang_pages.THINGS) глазами программы."""

    @classmethod
    def setUpClass(cls):
        if not (CATALOG / 'current.txt').is_file():
            raise unittest.SkipTest('каталог данных игры не собран')
        cls.cat = gamedata.load(CATALOG)
        itemcopy.use_catalog(cls.cat)

    def read(self, name, lang):
        item = itemcopy.parse(lp.THINGS[name](itemtext.Client(self.cat, lang)))
        self.assertIsNotNone(item, (name, lang))
        itemcopy.identify(self.cat, item)
        return item

    def mods(self, item):
        """Свойства предмета: (место, чем дано, семейство) — у каждого, кроме собственного свойства базы."""
        return [(m.get('gen'), 'veiled' if itemcopy.veiled(m) else m.get('how'), m.get('fam')) for m in item['mods'] if m['kind'] == 'explicit']

    def test_every_client_reads_the_same_item(self):
        for name in lp.GEAR:
            want = self.read(name, 'en')
            for lang in self.cat['lang']:
                got = self.read(name, lang)
                with self.subTest(name, lang=lang):
                    self.assertEqual(got['lang'], lang)
                    for k in ('rarity', 'cls_id', 'base_en', 'ilvl', 'corrupted'):
                        self.assertEqual(got.get(k), want.get(k), k)
                    self.assertEqual(self.mods(got), self.mods(want))

    def test_every_property_is_known(self):
        """Предметы — разные: у каждого узнано всё, что в нём нарочно."""
        have = {name: self.mods(self.read(name, 'en')) for name in lp.GEAR}
        for name, mods in have.items():
            if name != 'unique':
                self.assertEqual([m for m in mods if not m[2] and m[1] != 'veiled'], [], name)
        how = lambda name: {m[1] for m in have[name]}         # noqa: E731
        self.assertEqual(have['normal'], [])
        self.assertEqual(len(have['rare']), 6)
        self.assertIn('crafted', how('crafted'))
        self.assertLessEqual({'desecrated', 'veiled'}, how('desecrated'))
        self.assertIn('fractured', how('fractured'))

    def test_resources_and_waystone(self):
        """Клиенты — те, на которых идёт проверка языка: имён путевых камней в слое языка у остальных нет."""
        for lang in ('ru', 'en'):
            kinds = {name: invest.read(self.cat, self.read(name, lang))['kind'] for name in lp.ORES}
            self.assertEqual(len(set(kinds.values())), len(kinds), kinds)
            self.assertEqual([n for n, kind in kinds.items() if kind == 'other'], ['omen'])     # что даёт знамение, программа не считает
            stone = waystone.read(self.cat, self.read('waystone', lang))
            self.assertEqual((stone['tier'], len(stone['mods']), all(m['fam'] for m in stone['mods'])), (4, 3, True), lang)

    def test_unknown_is_told(self):
        """Чего в каталоге нет, того проверка не выдумывает."""
        words = itemtext.Client(self.cat, 'en')
        with self.assertRaises(LookupError):
            words.item('Full Plate', 'rare', 'NoSuchKind')
        with self.assertRaises(LookupError):
            words.rune('Glacial Rune', 'Nowhere')


if __name__ == '__main__':
    unittest.main()
