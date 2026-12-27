# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Файл ударов боссов каталога (catalog/build_bosses.py): собирается одинаково, тот, что в каталоге, — свежая сборка из
сохранённого расчёта сайта, имена и числа — те же, что у сайта.

Запуск: python -X utf8 -m unittest catalog.test_build_bosses"""
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import build_bosses  # noqa: E402

SRC = ROOT / 'work' / 'site' / 'src' / 'bosses'


@unittest.skipUnless((SRC / 'current.txt').is_file() and (ROOT / 'work' / 'site' / 'tools' / 'bosses' / 'pages.py').is_file(),
                     'нет расчёта сайта рядом (work/site)')
class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.body, cls.count = build_bosses.build(ROOT)
        except SystemExit as e:
            # сборщик отказал (у новой версии ещё нет карт раздела и т. п.): выход из программы в подготовке класса
            # unittest не ловит — он оборвал бы весь прогон без итога; этот класс — пропуск, причина — в нём
            raise unittest.SkipTest('файл ударов не собирается: %s' % e)
        cls.data, _raw = build_bosses.pack(cls.body)

    def test_same_bytes_every_time(self):
        """Те же источники — те же байты (gzip без времени и имени)."""
        body, _count = build_bosses.build(ROOT)
        self.assertEqual(build_bosses.pack(body)[0], self.data)

    def test_catalog_file_is_current(self):
        """Файл в каталоге — свежая сборка из сохранённого расчёта сайта той же версии."""
        # каталог версии игры лежит в папке «<версия>», а ранний (catalog/refresh.py --early) — в «<версия>-early»:
        # его файл ударов собран из расчёта сайта той же версии
        folder = ROOT / 'catalog' / 'data'
        path = next((p for p in (folder / self.body['game'] / 'bosses.json.gz',
                                 folder / (self.body['game'] + '-early') / 'bosses.json.gz') if p.is_file()), None)
        if path is None:
            self.skipTest('файла ударов в каталоге нет')
        # Биомы карт сборщик берёт из итога таблиц игры (work/bestiary/biomes — в открытый репозиторий не идёт, как и
        # сами таблицы): файл каталога собран с ним, свежая сборка без него — без биомов, то есть другая.
        if not (ROOT / 'work' / 'bestiary' / 'biomes' / ('maps-biomes-%s.json' % self.body['game'])).is_file():
            self.skipTest('нет таблицы биомов рядом (work/bestiary/biomes): файл каталога собран с ней')
        self.assertEqual(path.read_bytes(), self.data, 'пересобрать: python -X utf8 catalog/build_bosses.py')

    def test_content(self):
        """Все боссы и удары расчёта; имена на всех языках сайта; у удара — числа на каждом уровне расчёта, а у удара из
        нескольких кусков четвёртым — остальные куски в том же виде."""
        calc = json.loads((SRC / ('calc-%s.json' % self.body['game'])).read_text(encoding='utf-8'))
        self.assertEqual(set(self.body['bosses']), set(calc['bosses']))
        self.assertEqual(self.count['attacks'] + self.count['held'], sum(len(b['attacks']) for b in calc['bosses'].values()))
        langs = self.body['langs']
        self.assertEqual(langs[:2], ['en', 'ru'])
        self.assertTrue(all(len(n) == len(langs) and all(n) for n in self.body['names']))
        for slug, b in self.body['bosses'].items():
            self.assertEqual(len(b['name']), len(langs), slug)
            for a in b['attacks']:
                self.assertTrue(a['lv'], (slug, a['key']))
                self.assertTrue(all(len(e) == 3 or len(e) == 4 and e[3] for e in a['lv'].values()), (slug, a['key']))
                # низ разброса — по тем же типам, не больше верха
                for how, hi, lo in [x for e in a['lv'].values() for x in [e[:3]] + (e[3] if len(e) > 3 else [])]:
                    self.assertIn(how, ('hit', 'dot', 'beam', 'often'), (slug, a['key']))
                    self.assertEqual(set(lo), set(hi), (slug, a['key']))
                    self.assertTrue(all(0 <= lo[t] <= hi[t] for t in hi), (slug, a['key']))
        self.assertEqual(self.body['version'], 2)
        rudja = self.body['bosses']['rudja']
        self.assertEqual((rudja['key'], rudja['ids'], rudja['levels']), ('boss-rudja', ['RudjaDreadEngineer'], [18]))
        self.assertEqual(rudja['name'][langs.index('ru')], 'Руджа, инженер ужаса')
        self.assertEqual(self.body['units']['u_sec'][langs.index('ru')], 'в секунду')
        self.assertEqual(json.loads(gzip.decompress(self.data).decode('utf-8')), self.body)

    def test_a_beam_that_hits_often(self):
        """Луч, что бьёт чаще OFTEN раз в секунду (rate расчёта), — «often», числа за секунду, верх и низ; остальные — как в
        расчёте, слово в слово: и луч без известной частоты, и редкий (Сосуд Кулемака — раз в 0,6 с)."""
        calc = json.loads((SRC / ('calc-%s.json' % self.body['game'])).read_text(encoding='utf-8'))['bosses']
        often, k = set(), None
        for slug, b in self.body['bosses'].items():
            theirs = {a['key']: a for a in calc[slug]['attacks']}
            for a in b['attacks']:
                rate = theirs[a['key']].get('rate')
                for level, (how, hi, lo, *_more) in a['lv'].items():
                    e = theirs[a['key']]['levels'][level]
                    k = 1 / rate if rate and e['how'] == 'beam' and 1 / rate > build_bosses.OFTEN else 1
                    self.assertEqual(how, 'often' if k != 1 else e['how'], (slug, a['key']))
                    self.assertEqual({t: [lo[t], hi[t]] for t in hi}, {t: [round(x * k, 1) for x in v] if k != 1 else v for t, v in e['types'].items()},
                                     (slug, a['key'], level))
                    often |= {(slug, a['key'])} if how == 'often' else set()
        self.assertEqual(often, {(s, 'glass-sword-fence') for s in ('jamanra-the-abomination', 'jamanra-the-abomination-map')} if
                         any(a.get('rate') == 0.1 for a in calc['jamanra-the-abomination']['attacks']) else set())

    def test_resist_and_low_end(self):
        """Сопротивления босса — из расчёта сайта: числа как есть; пусто — сопротивлений нет; null расчёта (у монстров
        боя разные) — ключа нет. Низ разброса удара — тот же, что в расчёте (Тецкатль, уровень 65, удар треугольником)."""
        calc = json.loads((SRC / ('calc-%s.json' % self.body['game'])).read_text(encoding='utf-8'))['bosses']
        for slug, b in self.body['bosses'].items():
            res = calc[slug].get('resist')
            if isinstance(res, dict):
                self.assertEqual(b['resist'], res, slug)
            else:
                self.assertNotIn('resist', b, slug)
        tz = self.body['bosses']['tetzcatl']
        self.assertEqual(tz['resist'], {'cold': 45, 'fire': 45, 'lightning': -15})
        slam = next(a for a in tz['attacks'] if a['key'] == 'triangle-slam')['lv']['65']
        self.assertEqual(slam, ['hit', {'lightning': 630.5, 'physical': 808.3}, {'lightning': 420.3, 'physical': 538.9}])
        self.assertTrue(any(b.get('resist') == {} for b in self.body['bosses'].values()))
        self.assertTrue(any('resist' not in b for b in self.body['bosses'].values()))

    def test_a_rare_boss_is_marked(self):
        """Редкость пишется только тому, кого игра ставит не уникальным монстром: по ней программа считает его здоровье."""
        calc = json.loads((SRC / ('calc-%s.json' % self.body['game'])).read_text(encoding='utf-8'))['bosses']
        self.assertEqual({slug: b['rarity'] for slug, b in self.body['bosses'].items() if 'rarity' in b},
                         {slug: b['rarity'] for slug, b in calc.items() if b.get('rarity')})

    def test_part_of_the_catalogue_build(self):
        """Часть «боссы» сборки каталога (catalog/build.py → build_into): в папку версии — те же байты, что у сборщика;
        ранний каталог из тех же данных (early.json: основа — эта версия) — те же байты; расчёта сайта нет — файла нет,
        сборка идёт дальше, строка вывода говорит почему."""
        game = self.body['game']
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            line = build_bosses.build_into(ROOT, game, tmp)
            self.assertEqual((tmp / 'bosses.json.gz').read_bytes(), self.data, line)
            early, src = tmp / 'early', tmp / 'src'
            early.mkdir()
            src.mkdir()
            (src / 'early.json').write_text(json.dumps({'base': game}), encoding='utf-8')
            line = build_bosses.build_into(ROOT, '9.9.9.1-early', early, src)
            self.assertEqual((early / 'bosses.json.gz').read_bytes(), self.data, line)
            none = tmp / 'none'
            line = build_bosses.build_into(ROOT, '0.0.0.0', none)
            self.assertIn('0.0.0.0', line)
            self.assertFalse(none.exists())
        build = (HERE / 'build.py').read_text(encoding='utf-8')
        self.assertIn('print(boss_part(out, cat[\'version\'], folder))', build)    # сборка каталога зовёт эту часть

    def test_biomes_and_icon_names(self):
        """Биомы карт и название значка «мощный босс карты» — из таблиц игры на каждом языке (выгрузка рядом с файлом
        биомов); значок — только когда его название есть на каждом языке."""
        if 'biomes' not in self.body:
            self.skipTest('нет файла биомов (work/bestiary/biomes)')
        langs, ru = self.body['langs'], self.body['langs'].index('ru')
        names = {b['id']: b['name'] for b in self.body['biomes']}
        self.assertTrue(all(len(n) == len(langs) and all(n) for n in names.values()))
        self.assertEqual(names['Forest'][ru], 'Лес')
        self.assertTrue(self.body['mapBiomes'] and all(self.body['mapBiomes'].values()))
        if (ROOT / 'work' / 'bestiary' / 'biomes' / ('names-%s.json' % self.body['game'])).is_file():
            self.assertEqual(names['BreachCity'][ru], 'Крепость Разлома')
            self.assertEqual(self.body['powerful'][ru], 'Могучий босс карты')
            self.assertTrue(all(self.body['powerful']))
        else:
            self.assertNotIn('powerful', self.body)


if __name__ == '__main__':
    unittest.main()
