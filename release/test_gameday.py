# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки репетиции дня выхода (release/gameday.py): что копируется, как источники «становятся» новой версией и
что нынешняя программа предложит обновиться на версию под новую игру.

    python -X utf8 -m unittest release.test_gameday
"""
import base64
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gameday  # noqa: E402
import publish  # noqa: E402


class CopyTest(unittest.TestCase):
    def test_what_is_copied(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'src'
            for rel in ('planner/server.py', 'packaging/build.py', 'packaging/.venv/x', 'packaging/build/y',
                        'packaging/dist/z', 'runs/r.json', 'filters/f', 'backup/b', 'work/w', 'dist/d.exe',
                        'catalog/stage/s', 'catalog/build.py', 'planner/__pycache__/c.pyc', 'authorship/a', '.claude/l'):
                (src / rel).parent.mkdir(parents=True, exist_ok=True)
                (src / rel).write_text('x', encoding='utf-8')
            dst = Path(tmp) / 'dst'
            gameday.copy_project(src, dst)
            got = sorted(str(p.relative_to(dst)).replace('\\', '/') for p in dst.rglob('*') if p.is_file())
            self.assertEqual(got, ['catalog/build.py', 'packaging/build.py', 'planner/server.py'])

    def test_sources_under_a_new_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '0.5.5.10' / 'dat').mkdir(parents=True)
            (root / '0.5.5.10' / 'version.txt').write_text('0.5.5.10', encoding='utf-8')
            (root / '0.5.5.10' / 'SOURCE.txt').write_text('head\n', encoding='utf-8')
            (root / '0.5.5.10' / 'dat' / 'WorldAreas.json.gz').write_bytes(b'x')
            (root / 'current.txt').write_text('0.5.5.10\n', encoding='utf-8')
            old, dst = gameday.simulate_version(root, '1.0.0.0')
            self.assertEqual(old, '0.5.5.10')
            self.assertEqual((dst / 'version.txt').read_text(encoding='utf-8'), '1.0.0.0')
            self.assertTrue((dst / 'dat' / 'WorldAreas.json.gz').is_file())
            self.assertIn('РЕПЕТИЦИЯ', (dst / 'SOURCE.txt').read_text(encoding='utf-8'))
            self.assertEqual((root / '0.5.5.10' / 'SOURCE.txt').read_text(encoding='utf-8'), 'head\n')
            self.assertEqual((root / 'current.txt').read_text(encoding='utf-8').strip(), '1.0.0.0')


class BossTablesTest(unittest.TestCase):
    def test_tables_under_a_new_version_with_other_numbers(self):
        """Таблицы бестиария прежней версии под видом новой: числа монстров × factor, остальное — как было."""
        import gzip
        import json
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / 'work' / 'bestiary' / 'gamedata' / '0.5.5.10'
            old.mkdir(parents=True)
            rows = [{'_index': 0, 'DisplayLevel': '1', 'Damage': 10.0, 'MinionDamage': 3.0, 'MonsterLife': 20, 'Armour': 3,
                     'Experience': 30}]
            (old / 'DefaultMonsterStats.json.gz').write_bytes(gzip.compress(json.dumps(rows).encode('utf-8')))
            (old / 'Mods.json.gz').write_bytes(gzip.compress(b'[]'))
            (old / 'SOURCE.txt').write_text('head\n', encoding='utf-8')
            biomes = Path(tmp) / 'work' / 'bestiary' / 'biomes'
            biomes.mkdir(parents=True)
            (biomes / 'maps-biomes-0.5.5.10.json').write_text('{"game": "0.5.5.10", "maps": 1}', encoding='utf-8')
            dst = gameday.simulate_tables(tmp, '0.5.5.10', '1.0.0.0', 1.1)
            self.assertEqual(json.loads((biomes / 'maps-biomes-1.0.0.0.json').read_text(encoding='utf-8')),
                             {'game': '1.0.0.0', 'maps': 1})
            got = json.loads(gzip.decompress((dst / 'DefaultMonsterStats.json.gz').read_bytes()))
            self.assertAlmostEqual(got[0]['Damage'], 11.0)
            self.assertAlmostEqual(got[0]['MinionDamage'], 3.3)
            self.assertEqual((got[0]['MonsterLife'], got[0]['Experience'], got[0]['Armour']), (22, 33, 3))
            self.assertEqual((dst / 'Mods.json.gz').read_bytes(), (old / 'Mods.json.gz').read_bytes())
            self.assertIn('× 1.1', (dst / 'SOURCE.txt').read_text(encoding='utf-8'))
            self.assertEqual((old / 'SOURCE.txt').read_text(encoding='utf-8'), 'head\n')

    def test_module_that_aborts_the_run_is_named(self):
        """Модуль, чья подготовка класса выходит из программы, обрывает прогон без итога — это и называется."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'probe').mkdir()
            (Path(tmp) / 'probe' / 'test_abort.py').write_text(
                'import unittest\n\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n'
                '        raise SystemExit("нет слов раздела")\n\n    def test_x(self):\n        pass\n', encoding='utf-8')
            (Path(tmp) / 'probe' / 'test_fail.py').write_text(
                'import unittest\n\nclass T(unittest.TestCase):\n    def test_y(self):\n        self.assertEqual(1, 2)\n',
                encoding='utf-8')
            aborted = gameday.module_run(tmp, 'probe.test_abort')
            self.assertEqual((aborted['ran'], aborted['aborted']), (None, 'нет слов раздела'))
            failed = gameday.module_run(tmp, 'probe.test_fail')
            self.assertEqual((failed['ran'], failed['failed'], failed['aborted']),
                             (1, ['FAIL test_y (probe.test_fail.T)'], None))

    def test_failed_tests_of_the_last_run(self):
        log = ('$ python -m unittest a\nFAIL: test_old (planner.test_x.T.test_old)\n'
               '$ python -m unittest b\nFAIL: test_mock_cases (planner.test_bossdanger.CaseTest.test_mock_cases)\n'
               'ERROR: test_tiers (planner.test_heroinput.TiersTest)\n')
        self.assertEqual(gameday.failed_tests(log), [('test_mock_cases', 'planner.test_bossdanger.CaseTest'),
                                                     ('test_tiers', 'planner.test_heroinput.TiersTest')])


class OldProgramTest(unittest.TestCase):
    """Нынешняя программа (её код — planner/ проекта) и подписанный файл обновления на версию под новую игру: она
    предлагает обновиться и считает игру новее себя."""

    def test_offer_to_the_new_game_version(self):
        try:
            publish.openssl()
        except publish.Stop:
            self.skipTest('нет openssl')
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / 'planner').mkdir()
            der, _ = publish.keygen(tmp / 'key.pem', tmp / 'planner')
            (tmp / 'key.b64').write_text(base64.b64encode(der).decode('ascii'), encoding='utf-8')
            # следующая большая версия игры после той, под которую сделана программа (0.5.5 -> 1.0.0, 1.0.0 -> 2.0.0)
            current = HERE.parent / 'catalog' / 'data' / 'current.txt'
            major = int(gameday.stem(current.read_text(encoding='utf-8').strip()).split('.')[0])
            game = '%d.0.0' % (major + 1)
            setup = tmp / 'dist' / ('PoE2Runbook-Setup-%s.1.exe' % game)
            setup.parent.mkdir()
            setup.write_bytes(b'MZ' + b'\0' * 1000)
            publish.manifest(setup, 'https://example.invalid/' + setup.name, 'Новая игра', 'New game', key=tmp / 'key.pem',
                             site=tmp / 'site', planner=tmp / 'planner', day='2026-12-11')
            res = gameday.old_program_check(HERE.parent / 'planner', tmp / 'site', tmp / 'key.b64', current, game + 'a')
            self.assertEqual(res['offer'], 'offer')
            self.assertEqual(res['version'], game + '.1')
            self.assertEqual(res['last'], 'offer')
            self.assertTrue(res['game_newer'])


if __name__ == '__main__':
    unittest.main()
