# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Качество флакона «Стекольной массой»: что она даст, кому её советуют окно надетого и ответ о ней самой."""
import sys
import types
import unittest
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import flaskplaces  # noqa: E402
import flasks  # noqa: E402
import invest  # noqa: E402
import server  # noqa: E402
import test_flaskplaces as tf  # noqa: E402


class PolishTest(unittest.TestCase):
    def setUp(self):
        self.cat = tf.catalogue()
        if not self.cat or not self.cat.get('flasks'):
            self.skipTest('нет каталога с флаконами')

    def flask(self, base='Ultimate Life Flask', **more):
        return dict(tf.item(tf.flask_copy(self.cat, base)), **more)

    def test_full_quality_is_a_fifth_more(self):
        item = self.flask()
        now = flasks.numbers(self.cat, item)['recover']
        got = flaskplaces.polish(self.cat, item, 'ru')
        self.assertEqual((got['was'], got['top']), (0, 20))
        self.assertRegex(str(got['said']), r'^восстановление здоровья %d → \d+$' % now)
        self.assertAlmostEqual(int(str(got['said']).split()[-1]) / now, 1.2, delta=0.01)
        self.assertIn('восстановление маны', str(flaskplaces.polish(self.cat, self.flask('Ultimate Mana Flask'), 'ru')['said']))

    def test_nothing_to_polish(self):
        item = self.flask()
        full = dict(item, plain=(item.get('plain') or []) + [{'sec': 0, 'text': 'Качество: +20% (augmented)', 'shape': 'Качество: +#%', 'values': [20.0], 'mark': 'augmented'}])
        self.assertIsNone(flaskplaces.polish(self.cat, full, 'ru'))
        self.assertIsNone(flaskplaces.polish(self.cat, dict(item, corrupted=True), 'ru'))
        self.assertIsNone(flaskplaces.polish(self.cat, {'cls_id': 'UtilityFlask', 'identified': True}, 'ru'))        # оберег: игра зовёт её средством для флаконов
        self.assertIsNone(flaskplaces.polish(self.cat, None, 'ru'))

    def test_the_window_and_the_resource_say_the_same(self):
        item = self.flask()
        game = types.SimpleNamespace(name=lambda x: x)
        desk = types.SimpleNamespace(cat=self.cat, lang='ru', ilvl=77, game=game, icons_of=lambda xs: [{'name': x} for x in xs], window={'worn': {'flask-life/': {'item': item}, 'body/': {'item': {}}}})
        app = types.SimpleNamespace(catalog=self.cat)
        line = server.App._flask_line(app, desk, item, 'ru')
        self.assertEqual((line['kind'], line['step']['tool'], [str(r['text']) for r in line['rows']][1]), ('next', flaskplaces.BAUBLE, 'качество 0 → 20%'))
        self.assertIsNone(server.App._flask_line(app, types.SimpleNamespace(**dict(vars(desk), ilvl=40)), item, 'ru'))         # в кампании флакон меняют раньше
        self.assertEqual(invest.kind_of(self.cat, flaskplaces.BAUBLE), ('flask', None))
        inv = invest.Invest.__new__(invest.Invest)
        inv.__dict__.update(d=desk, cat=self.cat, res={'en': flaskplaces.BAUBLE, 'kind': 'flask'}, only=None)
        got = inv.do_flask()
        self.assertEqual((got['verdict'], [o['key'] for o in got['opts']], str(got['opts'][0]['polish']['said'])), ('put', ['flask-life/'], str(line['rows'][0]['text'])))
        desk.window = {'worn': {}}
        self.assertEqual(inv.do_flask()['verdict'], 'needless')


if __name__ == '__main__':
    unittest.main()
