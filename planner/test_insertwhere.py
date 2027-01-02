# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Вставки, что не падают просто так: где их берут (insertwhere), сколько их бывает у героя (sockets.spent) и как из них выбирают ту, что искать
(invest.Measure.inserts). Запуск: python -m unittest planner.test_insertwhere"""

import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftplan  # noqa: E402
import gamedata  # noqa: E402
import i18n  # noqa: E402
import insertwhere  # noqa: E402
import invest  # noqa: E402
import sockets  # noqa: E402

CAT = gamedata.load(Path(HERE).parent / 'catalog' / 'data')


@unittest.skipUnless(CAT and (CAT.get('craft') or {}).get('sockets'), 'каталог данных игры не собран')
class WhereTest(unittest.TestCase):
    def names(self):
        return {a['name']: a.get('type') for a in CAT['augments'].values() if a.get('name')}

    def test_every_name_is_of_the_game(self):
        """Каждая вставка таблиц есть в данных игры, а места и термины переведены на все языки программы."""
        known, langs = self.names(), [x['code'] for x in i18n.languages()]
        for name in (*insertwhere.SPIRITS, *insertwhere.AT, *insertwhere.REMNANT):
            self.assertIn(name, known)
        for words in (*insertwhere.SPIRITS.values(), *insertwhere.TERMS.values()):
            self.assertEqual([x for x in langs if not words.get(x)], [])
        self.assertTrue(all(any(n.startswith(x) for n in known) for x in insertwhere.REMNANT_OF))

    def test_the_words(self):
        at = lambda name, lang='ru': str(insertwhere.where(craftplan.Game(CAT, lang), name) or '')         # noqa: E731
        self.assertEqual(at('Primate Idol'), 'Дух азмири · «Преследуем Ревущей обезьяной»')
        self.assertEqual(at('Greater Rune of Leadership'), 'Мегалиты эзомитов (The Ezomyte Megaliths)')
        self.assertEqual((at('Rune of Vitality'), at('Ancient Rune of the Horde')), ('Веризиевый реликт',) * 2)
        self.assertEqual((at('Soul Core of Jiquani'), at('Hawk Idol')), ('Испытание Хаоса (The Trial of Chaos)', 'Дух азмири · Карты'))
        self.assertEqual(at('Rune of Vitality', 'en'), 'Verisium Remnant')
        # руны эндгейма: падают на картах, но вставить можно одну — в шаги не идут, а искать их стоит (случай автора 01.01.2027: «Руна воли
        # Великого волка», 15% урона из маны, — выживаемость +12% на его герое, а окно её не называло)
        for name in ("The Greatwolf's Rune of Willpower", "Farrul's Rune of the Hunt"):
            self.assertEqual(at(name), 'Карты')
        self.assertIsNone(insertwhere.where(craftplan.Game(CAT, "ru"), 'Greater Iron Rune'))         # падает всюду: искать нечего

    def test_what_a_hero_may_have(self):
        """«Ограничение: 1» — второй такой же не вставить, пока первый не уйдёт; «Древнее усиление» — одно на героя, каким бы ни было."""
        spent = lambda name, *worn, out=None: sockets.spent(CAT, name, dict.fromkeys(worn, 1), out)         # noqa: E731
        self.assertEqual((spent('Hawk Idol'), spent('Hawk Idol', 'Hawk Idol'), spent('Hawk Idol', 'Hawk Idol', out='Hawk Idol')), (False, True, False))
        self.assertFalse(spent('Primate Idol', 'Primate Idol'))
        kin = sorted(n for n, x in CAT['craft']['sockets']['family'].items() if x == 'Ancient')[:2]
        self.assertEqual((spent(kin[0], kin[1]), spent(kin[0], kin[1], out=kin[1]), spent(kin[0], 'Primate Idol')), (True, False, False))


class ChoiceTest(unittest.TestCase):
    """Что из вставок — шаг, а что — «искать»: счёт подменён, правило — настоящее."""
    # название -> (падает ли вокруг, прибавка)
    ALL = {'Near': (True, 0.03), 'Weak': (True, 0.01), 'Far': (False, 0.05), 'Nowhere': (False, 0.5), 'Limited': (False, 0.4)}

    def pick(self, armour=False, **gains):
        rows = {n: (near, gains.get(n.lower(), g)) for n, (near, g) in self.ALL.items()}
        d = types.SimpleNamespace(worn={'k': {'item': {'cls_id': 'Sceptre'}}}, items=lambda: [('k', {})], _rune_parts=lambda x: [], _rune_body=lambda n, i: True,
                                  insert_falls=lambda n: rows[n][0], game=None, memo_sig=lambda: str(sorted(rows.items())) + str(armour))
        m = invest.Measure.__new__(invest.Measure)
        m.h, m.known, m.memo, m.maps = types.SimpleNamespace(d=d, cat={}, meter=None), {n: ('rune', None) for n in rows}, {}, True
        inv = lambda n: types.SimpleNamespace(res={'en': n}, gain=lambda o: rows[n][1])          # noqa: E731
        with mock.patch.object(m, 'ask', lambda key, n, quick=False: (inv(n), {'verdict': 'put' if rows[n][1] >= 0.005 else 'hold', 'reason': None, 'opts': [{'sure': True}]})), \
                mock.patch.object(m, 'step', lambda i, got: i.res['en']), mock.patch.object(m, 'sought', lambda _d, i, got: i.res['en']), \
                mock.patch.object(sockets, 'count', lambda *_a: (1, 0)), mock.patch.object(sockets, 'spent', lambda cat, n, worn, out: n == 'Limited'), \
                mock.patch.object(invest.runeset, 'takes', lambda *_a: armour), mock.patch.object(insertwhere, 'where', lambda game, n: None if n == 'Nowhere' else 'там'):
            got = m.inserts('k')
            m.memo.clear()              # другое состояние программы, герой тот же: ответ — готовый (invest._INSERTS), не спрашивая заново
            with mock.patch.object(m, '_inserts', side_effect=AssertionError('посчитано дважды')):
                self.assertIs(m.inserts('k'), got)
            return got

    def test_the_step_and_what_to_look_for(self):
        """Шаг — сильнейшая из падающих; искать — та, что сильнее её хоть на процент. Места не знаем или предел выбран — такую не зовём."""
        self.assertEqual(self.pick(), ('Near', 'Far'))
        self.assertEqual(self.pick(far=0.035), ('Near', None))          # на полпроцента лучше — не ищут
        self.assertEqual(self.pick(near=0.0, weak=0.0), (None, 'Far'))
        self.assertEqual(self.pick(near=0.0, weak=0.0, far=0.007), (None, None))
        self.assertEqual(self.pick(armour=True), (None, 'Far'))         # гнёзда брони делит расстановка рун


if __name__ == '__main__':
    unittest.main()
