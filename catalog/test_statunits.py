# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Число свойства в каталоге — число строки игры: сборщик пересчитывает сырые числа таблиц (сотые доли процента, «в минуту»,
миллисекунды) один раз и своим же описанием игры (build.stat_units, said_numbers, said_span), а единицы кладёт рядом (stats,
units). Проверки: счёт — на маленьких описаниях; каталог, что лежит в проекте, — против источников: описаний самой игры
(dat_items.describe — отдельный чтец) и готовых текстов страниц poe2db.
Запуск: python -m unittest catalog.test_statunits"""
import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build  # noqa: E402
import dat_items  # noqa: E402

LEECH = 'base_mana_leech_from_physical_attack_damage_permyriad'
REGEN = 'base_life_regeneration_rate_per_minute'
# описания игры в виде parse_csd(handlers=…): (коды, [(шаблон, условия, слова обработчиков)])
DESCS = [
    ((LEECH,), [('Leech {0}% of Physical Attack Damage as Mana', ['1|#'], ['divide_by_one_hundred', '1'])]),
    ((REGEN,), [('{0} Life Regeneration per second', ['1|#'], ['per_minute_to_per_second', '1']),
                ('Lose {0} Life per second', ['#|-1'], ['per_minute_to_per_second', '1', 'negate', '1'])]),
    (('rage_loss_delay_ms_+',), [('Rage loss starts {0} second later', ['1000'], ['milliseconds_to_seconds_2dp_if_required', '1']),
                                 ('Rage loss starts {0} seconds later', ['1|#'], ['milliseconds_to_seconds_2dp_if_required', '1'])]),
    (('damage_+%',), [('{0}% increased Damage', ['1|#'], []), ('{0}% reduced Damage', ['#|-1'], ['negate', '1'])]),
    # число — в самом тексте, стат его не показывает; два вида записи одного стата; пересчёт, которого сборщик не знает
    (('cap_is_15%',), [('Critical Hit Chance is 15%', ['#'], [])]),
    (('two_ways',), [('{0} per minute', ['1|10'], []), ('{0} per second', ['11|#'], ['per_minute_to_per_second', '1'])]),
    (('strange',), [('{0} things', ['#'], ['divide_by_a_dozen', '1'])]),
    (('cold_min', 'cold_max'), [('Adds {0} to {1} Cold Damage', ['#', '#'], [])]),
]


class StatUnitsTest(unittest.TestCase):
    def test_units_come_from_the_descriptions(self):
        """Единицы — у стата, чьё число строка пересчитывает: во сколько раз и сколько знаков пишет игра. Знак (negate) — не
        единицы; число в самом тексте — не стата; разные виды и незнакомый пересчёт — названы, а не угаданы."""
        units, odd = build.stat_units(DESCS)
        self.assertEqual(units, {LEECH: (100, 2), REGEN: (60, 1), 'rage_loss_delay_ms_+': (1000, 2)})
        self.assertEqual(sorted(odd), ['strange', 'two_ways'])
        self.assertIn('divide_by_a_dozen', odd['strange'])

    def test_a_number_as_the_line_says_it(self):
        said = build.said_number
        self.assertEqual([said(v, (100, 2)) for v in (500, 590, 755, 0)], [5, 5.9, 7.55, 0])
        self.assertEqual([said(v, (60, 1)) for v in (60, 126, 180, 20, -126)], [1, 2.1, 3, 0.3, -2.1])
        self.assertEqual([said(v, (1000, 2)) for v in (300, 1000, 1500)], [0.3, 1, 1.5])
        self.assertIsNone(said(None, (100, 2)))
        self.assertIsInstance(said(500, (100, 2)), int)          # целое — целым, как прочие числа каталога

    def test_numbers_lie_beside_the_raw_ones(self):
        """said — рядом с числами игры: по сырым игра выбирает вариант строки. Нет пересчёта — нет и said; границы, которых по
        числу строки не вернуть, — замечание (по ним считаются броски)."""
        units, odd = build.stat_units(DESCS)
        mods = {'Leech1': {'stats': [{'id': LEECH, 'min': 500, 'max': 590}, {'id': 'damage_+%', 'min': 10, 'max': 20}]},
                'Regen1': {'stats': [{'id': REGEN, 'min': 126, 'max': 180}]},
                'Rough': {'stats': [{'id': REGEN, 'min': 20, 'max': 41}]},
                'Fixed': {'stats': [{'id': REGEN, 'min': 20, 'max': 20}]},
                'Odd': {'stats': [{'id': 'strange', 'min': 12, 'max': 24}]}}
        notes = build.said_numbers(mods, units, odd)
        self.assertEqual(mods['Leech1']['stats'], [{'id': LEECH, 'min': 500, 'max': 590, 'said': [5, 5.9]},
                                                   {'id': 'damage_+%', 'min': 10, 'max': 20}])
        self.assertEqual([build.said_span(s) for s in mods['Leech1']['stats']], [[5, 5.9], [10, 20]])
        self.assertEqual(build.said_span(mods['Regen1']['stats'][0]), [2.1, 3])
        self.assertEqual(sorted(notes), ['Odd', 'Rough'])

    def test_the_catalogue_names_its_units(self):
        """stats.units каталога — только статы, что в нём есть; стат утерянного самоцвета — под своим ключом с обёрткой."""
        wrapped = 'radius_small:' + LEECH
        cat = {'mods': {'a': {'stats': [LEECH, 'damage_+%'], 'mods': [{'id': 'A1', 'vals': [[5, 5.9], [1, 2]]}]},
                        'b': {'stats': [wrapped], 'mods': [{'id': 'B1', 'vals': [[1, 2]]}]}}, 'implicits': {}, 'craft': {}}
        self.assertEqual(build.catalogue_units(cat, build.stat_units(DESCS)[0]), {LEECH: [100, 2], wrapped: [100, 2]})


RE_SPAN = re.compile(r'\((-?\d+(?:\.\d+)?)[—–-](-?\d+(?:\.\d+)?)\)|(-?\d+(?:\.\d+)?)')


def spans(text):
    """Числа готового текста: «(5—5.9)%» — (5.0, 5.9), «+40» — (40.0, 40.0); без знака."""
    return {tuple(sorted((abs(float(a or c)), abs(float(b or c))))) for a, b, c in RE_SPAN.findall(text)}


class StoredCatalogueTest(unittest.TestCase):
    """Каталоги, что лежат в проекте (текущая версия и закреплённая за проверками 0.5.5.10), против своих источников."""

    def setUp(self):
        self.found = []
        for ver in ('0.5.5.10', (HERE / 'data' / 'current.txt').read_text(encoding='utf-8').strip()):
            src, data = HERE / 'sources' / ver, HERE / 'data' / ver
            if (src / 'mods.json').is_file() and (src / 'dat').is_dir() and (data / 'stats.json').is_file():
                cat = {n: json.loads((data / (n + '.json')).read_text(encoding='utf-8'))
                       for n in ('mods', 'implicits', 'craft', 'jewels', 'flasks', 'waystones', 'stats') if (data / (n + '.json')).is_file()}
                self.found.append((ver, src, cat))
        if not self.found:
            self.skipTest('нужны catalog/sources (с dat/) и catalog/data')

    @staticmethod
    def rows(cat):
        """[(id свойства игры, стат, [от, до])] каталога: семейства, базы, страницы весов, самоцветы, флаконы."""
        out = [(m['id'], s, v) for f in cat['mods'].values() for m in f['mods'] for s, v in zip(f['stats'], m['vals'])]
        out += [(mid, s, v) for mid, r in cat['implicits'].items() for s, v in zip(r['stats'], r['vals'])]
        lists = [rs for p in cat['craft']['pages'].values() for rs in p.values() if isinstance(rs, list)]
        lists += [rs for rs in cat['jewels'].values() if isinstance(rs, list)]
        out += [(r['id'], x[0], x[1:3]) for rs in lists for r in rs if isinstance(r, dict) for x in r.get('st') or ()]
        for part in ('unique', 'legacy'):
            out += [(mid, s, v) for mid, r in ((cat.get('flasks') or {}).get(part) or {}).items() for s, v in zip(r['stats'], r['vals'])]
        return out

    def test_every_number_is_the_number_of_the_line(self):
        """Каждое число каждого свойства: у стата из units — то, что стоит в строке игры при сыром числе таблицы (обе границы);
        у прочих — сырое число как есть, и ни один обработчик описания его не пересчитывает."""
        for ver, src, cat in self.found:
            units = cat['stats']['units']
            mods = json.loads((src / 'mods.json').read_text(encoding='utf-8'))
            descs = dat_items.read_descriptions(src / 'dat' / 'stat_descriptions.csd.gz')
            scaled, checked = set(), set()
            for sid, blocks in descs.items():
                for ids, variants in blocks:
                    for v in variants:
                        mine = [h for h, i in v['handlers'] if i == ids.index(sid) + 1 and h in dat_items.HANDLERS]
                        x = 6000
                        for h in mine:
                            x = dat_items.HANDLERS[h][0](x)
                        if abs(x) != 6000 and '{%d' % ids.index(sid) in v['text'] + ('{0' if '{}' in v['text'] else ''):
                            scaled.add(sid)
            for mid, sid, (lo, hi) in self.rows(cat):
                code = build.radius_inner(sid)[1]
                raw = {s['id']: (s['min'], s['max']) for s in (mods.get(mid) or {}).get('stats') or ()}
                if code not in raw:
                    continue
                if sid not in units:
                    self.assertEqual([lo, hi], list(raw[code]), (ver, mid, sid))
                    self.assertNotIn(code, scaled - UNSAID, (ver, mid, sid))
                    continue
                checked.add(sid)
                for n, x in enumerate((lo, hi)):
                    ids = next(b for b in descs[code])[0]
                    line = dat_items.describe(descs[code][0], [raw.get(i, (0, 0))[n] for i in ids])
                    self.assertIn((abs(float(x)),) * 2, spans(line), (ver, mid, sid, line))
            self.assertEqual(checked, set(units), ver)

    def test_poe2db_says_the_same_numbers(self):
        """Готовые тексты страниц poe2db (источник, который игру не читает нашим чтецом): число ступени каталога стоит в её
        строке — «(5—5.9)% of Physical Attack Damage Leeched as Mana»."""
        for ver, src, cat in self.found:
            texts = {}

            def walk(x):
                if isinstance(x, dict):
                    if isinstance(x.get('id'), str) and isinstance(x.get('text'), str):
                        texts.setdefault(x['id'], set()).add(x['text'])
                    x = list(x.values())
                for y in x if isinstance(x, list) else ():
                    walk(y)
            for p in sorted((src / 'poe2db').glob('*.json')):
                walk(json.loads(p.read_text(encoding='utf-8')))
            units, seen = cat['stats']['units'], set()
            for mid, sid, (lo, hi) in self.rows(cat):
                if sid in units and mid in texts:
                    seen.add(mid)
                    want = tuple(sorted((abs(float(lo)), abs(float(hi)))))
                    self.assertTrue(any(want in spans(t) for t in texts[mid]), (ver, mid, sid, want, texts[mid]))
            self.assertGreater(len(seen), 40, ver)


# Статы с пересчётом в описании, которых каталог числом строки не пишет, — нет таких (список — на случай новой версии игры)
UNSAID = set()


if __name__ == '__main__':
    unittest.main()
