# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Направления свойств игры — «больше» или «меньше» лучше герою (catalog/extra/stat-ways.json, catalog/statways.py): у каждого
свойства предметов запись есть, новое без записи называют сборщик, отчёт о новой версии и проверка; каталог несёт «меньше —
лучше» своей версии. Что с ними делает программа — planner/test_statways.py.
Запуск: python -m unittest catalog.test_statways"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'planner'))
import build  # noqa: E402
import check_game  # noqa: E402
import gamedata  # noqa: E402
import pinned  # noqa: E402
import refresh  # noqa: E402
import statways  # noqa: E402

WAYS = statways.read()
FLASK, LIFE = 'flask_charges_used_+%', 'base_maximum_life'
FINAL = 'pathfinder_poison_duration_+%_final'
# «Меньше» у них — правда хуже: у монеты и самоцвета это цена
PRICES = (FINAL, 'local_jewel_small_passive_in_radius_effect_+%', 'base_life_leech_rate_+%')


def worlds():
    """{версия: каталог} — текущая и закреплённая за проверками 0.5.5.10; чего нет на диске — нет в списке."""
    out = {}
    now = gamedata.load(ROOT / 'catalog' / 'data')
    for cat in (now, pinned.catalog() if pinned.ready() else None):
        if cat:
            out.setdefault(cat.get('version'), cat)
    return out


class RecordTest(unittest.TestCase):
    """Сама запись против данных игры."""

    def setUp(self):
        self.worlds = worlds()
        if not self.worlds:
            self.skipTest('каталог данных игры не собран')

    def test_every_property_was_read(self):
        less, more, why = set(WAYS['less']), set(WAYS['more']), set(WAYS['why'])
        self.assertEqual((less & more, why - more), (set(), set()))
        self.assertEqual(len(more), len(WAYS['more']), 'повторы в more')
        self.assertEqual(sorted(WAYS['more']), WAYS['more'], 'more — по алфавиту')
        self.assertTrue(all(isinstance(x, str) and x.strip() for x in list(WAYS['less'].values()) + list(WAYS['why'].values())))
        self.assertTrue(set(PRICES) <= why)
        for name, cat in self.worlds.items():
            self.assertEqual(statways.lost(cat, WAYS), [], name)

    def test_the_catalogue_carries_its_own(self):
        """В stats.lessBetter — те «меньше — лучше», строки которых в этой версии игры есть."""
        for name, cat in self.worlds.items():
            texts = {g for key in cat['lang']['en']['stats'] for g in key.split()}
            self.assertEqual(cat['stats'].get('lessBetter'), sorted(texts & set(WAYS['less'])), name)
            self.assertFalse(set(cat['stats']['lessBetter']) & {i for s in cat['stats']['stats'].values() for f in ('ids', 'local', 'more')
                                                                for i in s.get(f) or ()}, 'готовый стат — из «меньше — лучше»: проверить его знак')

    def test_the_game_itself_only_reduces_them(self):
        """Сверка с игрой: ступени аффиксов и собственные свойства баз с этими кодами — одни уменьшения (в памяти программы — от нуля
        и больше). Появится прибавка — это цена: прочитать строку и решить заново."""
        for name, cat in self.worlds.items():
            less, seen = gamedata.less_better(cat), set()
            rows = [(s, v, m['id']) for f in cat['mods'].values() for m in f['mods'] for s, v in zip(f['stats'], m['vals'])]
            rows += [(s, v, k) for k, x in cat['implicits'].items() for s, v in zip(x.get('stats') or (), x.get('vals') or ())]
            rows += [(x[0], x[1:3], m.get('id')) for p in cat['craft']['pages'].values() for sec in p.values() if isinstance(sec, list)
                     for m in sec if isinstance(m, dict) for x in m.get('st') or ()]
            for s, v, at in rows:
                if s in less:
                    seen.add(s)
                    self.assertTrue(0 <= v[0] <= v[1], (name, at, s, v))
            self.assertGreaterEqual(len(seen), 12, name)
            # а у цены в данных 1.0 ступени с минусом есть — и минусом остались
            for s in PRICES if name != pinned.VERSION else ():
                self.assertLess(min(v[0] for x, v, _at in rows if x == s), 0, (name, s))


class LostTest(unittest.TestCase):
    """Свойство без записи: кто и как его называет."""

    def setUp(self):
        self.cat = gamedata.load(ROOT / 'catalog' / 'data')
        if not self.cat:
            self.skipTest('каталог данных игры не собран')

    def test_named_with_its_line_and_numbers(self):
        short = dict(WAYS, less={k: v for k, v in WAYS['less'].items() if k != 'self_poison_duration_+%'}, more=[x for x in WAYS['more'] if x != LIFE])
        cat = copy.copy(self.cat)
        got = statways.lost(cat, short)
        self.assertEqual([x.split(' — ')[0] for x in got], [LIFE, 'self_poison_duration_+%'])
        self.assertRegex(got[0], r'^base_maximum_life — «\+?# to maximum Life» \(числа от \d+ до \d+\): нет направления$')
        self.assertIn('Poison Duration on you»', got[1])
        self.assertEqual(len(statways.lost(cat, {})), len({g for ids in gamedata.affix_lines(cat).values() for g in ids}))
        self.assertEqual(statways.lost(None, WAYS), [])

    def test_a_multiplier_cannot_be_less(self):
        """«#% less …» программа не перемножает уменьшениями: такое направление — замечание, а не молчаливый неверный счёт."""
        got = statways.lost(self.cat, dict(WAYS, less=dict(WAYS['less'], **{FINAL: 'яд короче'})))
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].startswith(FINAL + ' — «') and got[0].endswith('у множителя программа не считает'), got)

    def test_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(statways.read(tmp), {})
            (Path(tmp) / statways.FILE).write_text('{битый', encoding='utf-8')
            self.assertEqual(statways.read(tmp), {})
            (Path(tmp) / statways.FILE).write_text('[]', encoding='utf-8')
            self.assertEqual(statways.read(tmp), {})

    def test_report_of_a_new_version(self):
        """Отчёт refresh.py о новой версии: счёт и сами свойства; записаны все — одна строка «0»."""
        cat = {'version': '1.0.9', 'mods': {'F': {'gen': 'suffix', 'stats': ['brand_new_drain_+%'], 'lines': ['brand_new_drain_+%'], 'fmt': ['#%'],
                                                  'mods': [{'id': 'F1', 'level': 1, 'vals': [[-20, -10]], 'on': {}}]}},
               'lang': {'en': {'stats': {'brand_new_drain_+%': ['#% increased Drain', '#% reduced Drain']}, 'less': {}}}}
        rep = refresh.compare({'version': '1.0.0'}, cat)
        self.assertEqual(rep['waysLost'], ['brand_new_drain_+% — «#% increased Drain» (числа от -20 до -10): нет направления'])
        text = refresh.report_text(rep)
        self.assertIn('Свойства без направления («больше» или «меньше» лучше герою): 1 — прочитать строку и внести в catalog/extra/stat-ways.json', text)
        self.assertIn('\n  НОВОЕ — brand_new_drain_+% — «#% increased Drain»', text)
        text = refresh.report_text(refresh.compare({'version': '1.0.0'}, {'version': '1.0.9'}))
        self.assertIn('Свойства без направления («больше» или «меньше» лучше герою): 0\n', text + '\n')
        # отчёт читается и из файла прежнего вида, где этой части нет
        rep = json.loads(json.dumps(rep, ensure_ascii=False))
        rep.pop('waysLost')
        self.assertIn('лучше герою): 0', refresh.report_text(rep))

    def test_game_check(self):
        """Проверка check_game.py: свойство без записи входит в счёт «чего нет» и названо."""
        self.assertEqual(check_game.missing_ways({'cat': self.cat}, WAYS), [])
        self.assertEqual(check_game.missing_ways({}, WAYS), [])
        rows = check_game.missing_ways({'cat': self.cat}, dict(WAYS, more=[x for x in WAYS['more'] if x != LIFE]))
        self.assertEqual([(r['where'], r['what']) for r in rows], [('catalog/extra/stat-ways.json', 'направление свойства')])
        res = {'version': '1', 'old': None, 'reference_game': '1', 'new': {'zones': {'added': [], 'all': None}, 'bosses': [], 'classes': []},
               'missing': {'template': [], 'reference': [], 'waystones': [], 'plans': {}, 'ways': rows}}
        self.assertEqual(check_game.count_missing(res), 1)
        res['missing']['ways'] = []
        self.assertEqual(check_game.count_missing(res), 0)


class BuilderTest(unittest.TestCase):
    """Сборщик каталога: список своей версии — в часть stats, фраза уменьшения — из описаний самой игры."""

    def test_stats_part(self):
        texts = {'a_+%': ['#% increased A'], 'b_+%': ['#% increased B'], 'life': ['# to maximum Life']}
        table = {'stats': {'life': {'ids': ['life']}}, 'order': ['life']}
        got = build.build_stats(table, texts, {'less': {'b_+%': 'b', 'a_+%': 'a', 'gone_+%': 'нет в этой версии'}, 'more': ['life']})
        self.assertEqual(got['lessBetter'], ['a_+%', 'b_+%'])
        for none in (None, {}, {'less': {'gone_+%': 'нет'}}):
            self.assertNotIn('lessBetter', build.build_stats(table, texts, none))

    def test_hero_layers_pass_as_they_are(self):
        """Слои модели героя, строки узлов и герой без снаряжения — как в таблице: их свойства — и из описаний дерева умений, которых
        среди текстов предметов нет."""
        layers = {'inc': ['x_+%'], 'from': {'Helmet': ['x_from_helmet_+%']}, 'fromMore': {'Helmet': {'x_doubled': 100}},
                  'byItem': {'x_per_8_y_on_boots': {'of': 'y', 'on': ['Boots'], 'per': 8}}, 'notFromGear': ['Cannot gain X from Equipment'],
                  'zero': ['no_x'], 'convertAll': {'mana': ['x_to_mana']}, 'gain': {'mana': ['mana_%_as_x']}, 'pure': ['x_pure'],
                  'byHero': {'x_per_y': {'of': 'y', 'per': 'x'}}, 'times': {'x_doubled': 2}, 'inherent': {'x_halved': {'str': 0.5}},
                  'capSet': ['x_is_%'], 'perLevel': {'x_per_level': -1}}
        parts = {'passives': {'small_+%': {'of': ['small']}}, 'taken': {'bypass_%': {'as': 'bypass'}}}
        got = build.build_stats(dict(parts, order=['life'], hero={'life': {'start': 7}}, stats={'life': dict(layers, ids=['life'])}),
                                {'life': ['# to maximum Life']})
        self.assertEqual(got, dict(parts, stats={'life': dict(layers, ids=['life'], local=[])}, order=['life'], missing=[],
                                   hero={'life': {'start': 7}}))

    def test_reduction_has_words_in_every_language(self):
        """Собранный каталог: у каждого «меньше — лучше» фраза уменьшения есть на каждом языке и узнаётся (стоит и среди написаний)."""
        for name, cat in worlds().items():
            for lang, pack in cat['lang'].items():
                for gid in gamedata.less_better(cat):
                    back = pack['less'].get(gid) or []
                    self.assertTrue(set(back) & set(pack['stats'][gid]), (name, lang, gid))


if __name__ == '__main__':
    unittest.main()
