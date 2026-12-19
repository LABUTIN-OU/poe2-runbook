# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Картинки боссов в данных страницы (задание work/bestiary/TASK-boss-pictures-2026-12-19.md, вариант 2 макета): у боя,
строк карт поля «Карта или босс» и карточки путевого камня — pics, слаги боссов, у которых лежит
planner/static/icons/boss-<слаг>.webp; страница ставит картинку перед именем только им. Нет файла — нет и слага.
Имена boss-… в общий список картинок страницы (icons) не идут. Кадр в развёрнутых ударах (задание
work/bestiary/TASK-boss-big-picture-2026-12-19.md): shots — те картинки боя, рядом с которыми лежит boss-<имя>-512.webp.

Запуск: python -X utf8 -m unittest planner.test_bosspics"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bossdanger  # noqa: E402
import server  # noqa: E402
from test_bossview import CATALOG, PLAN, WEAK, Desk, area  # noqa: E402


class BossPicsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs, self.icons = root / 'Client.txt', root / 'plan.json', root / 'runs', root / 'icons'
        self.plan.write_text(json.dumps(PLAN, ensure_ascii=False), encoding='utf-8')
        self.icons.mkdir()
        # картинки есть у Сиворы, у Актхи (пара с Анундром — у него нет) и у Руджи; рядом — картинки другого рода
        for name in ('boss-syvora', 'boss-akthi', 'boss-rudja', 'art-ring', 'type-ring'):
            (self.icons / (name + '.webp')).write_bytes(b'RIFF')

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, log):
        self.log.write_text(log, encoding='utf-8')
        if CATALOG is None:
            self.skipTest('нет каталога 0.5.5.10 (catalog/data/0.5.5.10)')
        app = server.App(self.log, self.plan, self.runs, catalog_dir=CATALOG, icons_dir=self.icons)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        if bossdanger.load(app.catalog) is None:
            self.skipTest('в каталоге нет файла ударов (catalog/build_bosses.py)')
        app._desk_args['ru'] = ('stub',)
        app.desk_for = lambda lang: Desk(WEAK)
        return app

    def test_fight_and_map_rows(self):
        """Бой босса карты, где герой, — pics его картинки; строки карт тира — картинки их боссов, у пары — только тех,
        у кого файл есть, по порядку имени; бой найденной карты (/api/bz) — то же; в общий список картинок boss-… не идут."""
        app = self.start(area('20:00:00', 65, 'MapRugosa', 'Кораллы'))
        with app.cond:
            app.move_to('maps-65')
            v = app.view()
            found = app.bz_view('ru', 65)['maps']
        z = v['bz']['zone'][0]
        self.assertEqual((z['key'], z['pics']), ('syvora', ['syvora']))
        self.assertEqual(v['icons'], ['type-ring'])
        maps = v['bz']['tiers']['maps-65']['danger']['maps']
        self.assertTrue(all('pics' in m and 'keys' not in m for m in maps))
        coral = [m for m in maps if m['map'] == 'Кораллы']
        self.assertEqual([m['pics'] for m in coral], [['syvora']])
        # пара Актхи и Анундр (карты «Засушливые равнины» и «Арройо»): картинка есть только у Актхи
        pair = [m for m in maps if 'Актхи' in m['boss'] and 'Анундр' in m['boss']]
        self.assertTrue(pair)
        self.assertTrue(all(m['pics'] == ['akthi'] for m in pair))
        # у остальных карт картинок нет — и строка без них
        self.assertTrue(all(m['pics'] == [] for m in maps if 'Сивора' not in m['boss'] and 'Актхи' not in m['boss']))
        fights = {m['map']: m['fight'] for m in found}
        self.assertEqual(fights['Кораллы']['pics'], ['syvora'])
        self.assertEqual([m['fight']['pics'] for m in found if 'Актхи' in str(m['fight']['name'])][:1], [['akthi']])

    def test_boss_of_the_step_and_no_file(self):
        """Бой босса шага — тоже с pics (страница ставит картинку, когда у строки есть имя); файла нет — pics пуст.
        Картинка появилась в папке — она в следующем состоянии."""
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))
        with app.cond:
            v = app.view()
        self.assertEqual(v['bz']['goals']['boss-rudja']['pics'], ['rudja'])
        self.assertEqual(v['bz']['goals']['boss-asinia']['pics'], [])
        (self.icons / 'boss-asinia.webp').write_bytes(b'RIFF')
        with app.cond:
            v = app.view()
        self.assertEqual(v['bz']['goals']['boss-asinia']['pics'], ['asinia'])

    def test_several_named_bosses_of_one_record(self):
        """Запись из нескольких названных боссов («Ранбу… и Гаркам…») — картинка на каждого по порядку имени:
        boss-<слаг>.webp, boss-<слаг>--2.webp; бой отдаёт обе."""
        self.assertEqual(server.boss_pictures(['boss-ranbu', 'boss-ranbu--2', 'boss-ranbu--10', 'art-ring', 'boss-b-c']),
                         {'ranbu': ['ranbu', 'ranbu--2', 'ranbu--10'], 'b-c': ['b-c']})
        (self.icons / 'boss-rudja--2.webp').write_bytes(b'RIFF')
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))
        with app.cond:
            v = app.view()
        self.assertEqual(v['bz']['goals']['boss-rudja']['pics'], ['rudja', 'rudja--2'])

    def test_waystone_maps(self):
        """Карты окна путевого камня (/api/way) — pics их боссов, как у строк блока боссов."""
        from test_waystone import MOCK_STONE
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))
        with app.cond:
            app.load_know()
            app.take_copy(MOCK_STONE, ts=100.0)
            app.view()
            body = json.loads(app.way_json('ru'))
        coral = [m for m in body['maps'] if m['map'] == 'Кораллы']
        self.assertEqual([m['pics'] for m in coral], [['syvora']])
        self.assertTrue(all(m['pics'] == [s for s in m['keys'] if s in ('syvora', 'akthi', 'rudja')] for m in body['maps']))


class BossShotsTest(BossPicsTest):
    """Кадр босса в развёрнутых ударах (задание work/bestiary/TASK-boss-big-picture-2026-12-19.md, макет 3): shots —
    те картинки боя (pics), рядом с которыми лежит boss-<имя>-512.webp (снимок набора как есть); страница ставит кадр
    только им. Нет файла 512 — shots пуст, голова боя прежняя. Проверки значков (BossPicsTest) идут и здесь — с
    картинками 512 рядом: pics и общий список картинок те же."""

    def setUp(self):
        super().setUp()
        # картинки 512 есть у Сиворы и Руджи; у Актхи (пара с Анундром) — только значок
        for name in ('boss-syvora-512', 'boss-rudja-512'):
            (self.icons / (name + '.webp')).write_bytes(b'RIFF')

    def test_shots_of_fights(self):
        """Бой босса карты, где герой, и бой найденной карты (/api/bz) — shots есть ↔ файл 512 есть; у пары, где файла
        512 нет, — пусто; картинки 512 — не в общем списке картинок страницы."""
        app = self.start(area('20:00:00', 65, 'MapRugosa', 'Кораллы'))
        with app.cond:
            app.move_to('maps-65')
            v = app.view()
            found = app.bz_view('ru', 65)['maps']
        z = v['bz']['zone'][0]
        self.assertEqual((z['pics'], z['shots']), (['syvora'], ['syvora']))
        self.assertEqual(v['icons'], ['type-ring'])
        fights = {m['map']: m['fight'] for m in found}
        self.assertEqual((fights['Кораллы']['pics'], fights['Кораллы']['shots']), (['syvora'], ['syvora']))
        pair = [m['fight'] for m in found if 'Актхи' in str(m['fight']['name'])]
        self.assertTrue(pair)
        self.assertTrue(all(f['pics'] == ['akthi'] and f['shots'] == [] for f in pair))
        self.assertTrue(all(m['fight']['shots'] == [] for m in found if m['map'] != 'Кораллы'))

    def test_shots_follow_the_files(self):
        """Бой босса шага: файл 512 появился в папке — кадр в следующем состоянии, убрали — кадра нет; файл 512 без
        значка — кадра нет (картинки боя — по значкам)."""
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))

        def goal(key):
            with app.cond:
                x = app.view()['bz']['goals'][key]
            return x['pics'], x['shots']
        self.assertEqual(goal('boss-rudja'), (['rudja'], ['rudja']))
        self.assertEqual(goal('boss-asinia'), ([], []))
        (self.icons / 'boss-asinia-512.webp').write_bytes(b'RIFF')
        self.assertEqual(goal('boss-asinia'), ([], []))
        (self.icons / 'boss-asinia.webp').write_bytes(b'RIFF')
        self.assertEqual(goal('boss-asinia'), (['asinia'], ['asinia']))
        (self.icons / 'boss-rudja-512.webp').unlink()
        self.assertEqual(goal('boss-rudja'), (['rudja'], []))

    def test_shots_of_waystone_maps(self):
        """Карты окна путевого камня (/api/way): shots — картинки боссов карты с файлом 512 (в карточке камня кадр
        берётся из строки выбранной карты)."""
        from test_waystone import MOCK_STONE
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))
        with app.cond:
            app.load_know()
            app.take_copy(MOCK_STONE, ts=100.0)
            app.view()
            body = json.loads(app.way_json('ru'))
        coral = [m for m in body['maps'] if m['map'] == 'Кораллы']
        self.assertEqual([(m['pics'], m['shots']) for m in coral], [(['syvora'], ['syvora'])])
        self.assertTrue(all(m['shots'] == [s for s in m['keys'] if s in ('syvora', 'rudja')] for m in body['maps']))

    def test_shots_of_several_named_bosses(self):
        """Запись из двух названных боссов: картинка 512 у каждого — обе фигуры в одном кадре, по порядку имени; у
        второго её нет — кадр одного. Имена: boss-<имя значка>-512, значками они не считаются."""
        names = ['boss-ranbu', 'boss-ranbu--2', 'boss-ranbu-512', 'boss-ranbu--2-512', 'boss-b-c', 'boss-x-512',
                 'art-ring']
        self.assertEqual(server.boss_pictures(names), {'ranbu': ['ranbu', 'ranbu--2'], 'b-c': ['b-c']})
        self.assertEqual(server.boss_shots(names), {'ranbu', 'ranbu--2', 'x'})
        (self.icons / 'boss-rudja--2.webp').write_bytes(b'RIFF')
        app = self.start(area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))
        with app.cond:
            x = app.view()['bz']['goals']['boss-rudja']
        self.assertEqual((x['pics'], x['shots']), (['rudja', 'rudja--2'], ['rudja']))
        (self.icons / 'boss-rudja--2-512.webp').write_bytes(b'RIFF')
        with app.cond:
            x = app.view()['bz']['goals']['boss-rudja']
        self.assertEqual((x['pics'], x['shots']), (['rudja', 'rudja--2'], ['rudja', 'rudja--2']))



# рамки фигур настоящих картинок 512 (catalog/boss_pics.py: write_boxes): есть в папке программы — проверки идут и на них
REAL_BOXES = Path(server.__file__).resolve().parent / 'static' / 'icons' / server.SHOT_BOXES


class ShotStandTest(unittest.TestCase):
    """Пара и тройка в кадре (правка ведущей 2026-12-19, задание work/bestiary/TASK-boss-big-picture-2026-12-19.md):
    каждая фигура — по своей рамке (непрозрачные точки картинки 512), все одной высоты, ноги на нижнем крае, слева
    направо в порядке имён; не помещаются в ширину кадра — нахлёст соседей не больше четверти ширины фигуры (узкой из
    двух); высота — наибольшая, при которой все входят в квадрат кадра."""

    def check(self, boxes, st):
        """Общие правила: одна высота, в кадре, по порядку, нахлёст ≤ четверти узкой; рамка фигуры — её точки (низ
        рамки фигуры — низ кадра: страница ставит фигуру bottom:0)."""
        self.assertEqual(len(st), len(boxes))
        self.assertEqual(len({f['h'] for f in st}), 1)
        self.assertLessEqual(st[0]['h'], 100)
        eps = 0.01
        self.assertGreaterEqual(st[0]['x'], -eps)
        self.assertLessEqual(st[-1]['x'] + st[-1]['w'], 100 + eps)
        for f, b in zip(st, boxes):
            bw, bh = b[2] - b[0], b[3] - b[1]
            self.assertAlmostEqual(f['w'] / f['h'], bw / bh, places=3)
            # картинка 512 в рамке фигуры: её точки x0..x1, y0..y1 — ровно рамка (0..100 %)
            self.assertAlmostEqual(f['ix'] + f['iw'] * b[0] / 512, 0, places=1)
            self.assertAlmostEqual(f['ix'] + f['iw'] * b[2] / 512, 100, places=1)
            self.assertAlmostEqual(f['iy'] + f['ih'] * b[1] / 512, 0, places=1)
            self.assertAlmostEqual(f['iy'] + f['ih'] * b[3] / 512, 100, places=1)
        laps = []
        for f, g in zip(st, st[1:]):
            self.assertLess(f['x'], g['x'])
            lap = f['x'] + f['w'] - g['x']
            self.assertLessEqual(lap, 0.25 * min(f['w'], g['w']) + eps)
            laps.append(lap)
        return laps

    def test_room_enough(self):
        """Две узкие фигуры входят во всю высоту кадра без нахлёста — по середине кадра."""
        boxes = [[200, 0, 300, 512], [180, 100, 330, 512]]
        st = server.shot_stand(boxes)
        laps = self.check(boxes, st)
        self.assertEqual(st[0]['h'], 100)
        self.assertTrue(all(lap <= 0 for lap in laps))
        self.assertAlmostEqual(st[0]['x'], 100 - (st[1]['x'] + st[1]['w']), places=2)

    def test_overlap_as_much_as_needed(self):
        """Во всю высоту не входят рядом, но входят с нахлёстом меньше четверти — высота вся, нахлёст — сколько нужно,
        группа — во всю ширину."""
        boxes = [[0, 0, 280, 512], [0, 0, 280, 512]]      # ширина 0,55 высоты: рядом — 1,09 кадра
        st = server.shot_stand(boxes)
        laps = self.check(boxes, st)
        self.assertEqual(st[0]['h'], 100)
        self.assertGreater(laps[0], 0)
        self.assertLess(laps[0], 0.25 * st[0]['w'])
        self.assertAlmostEqual(st[1]['x'] + st[1]['w'], 100, places=2)

    def test_wide_group_shrinks(self):
        """Широкие фигуры: нахлёст — четверть узкой из двух, высота — наибольшая, при которой входят: группа во всю
        ширину кадра, выше — уже не вошла бы."""
        boxes = [[0, 49, 512, 512], [109, 0, 403, 512], [0, 34, 512, 512]]
        st = server.shot_stand(boxes)
        laps = self.check(boxes, st)
        self.assertLess(st[0]['h'], 100)
        for lap, f, g in zip(laps, st, st[1:]):
            self.assertAlmostEqual(lap, 0.25 * min(f['w'], g['w']), places=2)
        self.assertAlmostEqual(st[0]['x'], 0, places=2)
        self.assertAlmostEqual(st[-1]['x'] + st[-1]['w'], 100, places=2)

    def test_not_a_group(self):
        """Одна фигура или рамки хоть одной нет — None: страница ставит картинки как есть."""
        self.assertIsNone(server.shot_stand([[0, 0, 512, 512]]))
        self.assertIsNone(server.shot_stand([[0, 0, 512, 512], None]))
        self.assertIsNone(server.shot_stand([]))

    def test_box_file(self):
        """Файл рамок: чужое и неверное не в счёт (не список из четырёх целых, вне картинки, пустая рамка); нет файла
        или он не читается — {}."""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / server.SHOT_BOXES
            self.assertEqual(server.shot_boxes(p), {})
            p.write_text('{"a":[0,1,2,3],"b":[0,0,513,10],"c":[5,5,5,9],"d":[0,0,true,4],"e":"x","f":[1,2,3]}',
                         encoding='utf-8')
            self.assertEqual(server.shot_boxes(p), {'a': [0, 1, 2, 3]})
            p.write_text('[1, 2]', encoding='utf-8')
            self.assertEqual(server.shot_boxes(p), {})
            p.write_text('{', encoding='utf-8')
            self.assertEqual(server.shot_boxes(p), {})

    @unittest.skipUnless(REAL_BOXES.is_file(), 'нет рамок картинок 512 в папке программы (planner/static/icons)')
    def test_real_groups(self):
        """Настоящие пары и тройка: Актхи и Анундр, Маноки, Ранбу и Гаркам, Магманор и Сульфирокс — правила те же;
        фигуры выше, чем в своей доле кадра (каждая была квадратом шириной в долю)."""
        boxes = server.shot_boxes(REAL_BOXES)
        for names in (['akthi', 'anundr'], ['manoki', 'manoki-the-defiled', 'manoki-the-fevered'],
                      ['ranbu-the-pale-shaman', 'ranbu-the-pale-shaman--2'], ['magmanore', 'magmanore--2']):
            group = [boxes.get(n) for n in names]
            self.assertTrue(all(group), names)
            st = server.shot_stand(group)
            self.check(group, st)
            share = 100 / len(names)
            for b in group:
                self.assertGreater(st[0]['h'], share * (b[3] - b[1]) / 512)


class BossGroupTest(unittest.TestCase):
    """stand в данных страницы: у боя пары (бой найденной карты, /api/bz) и у строк карт карточки камня (/api/way); у
    одной фигуры и без файла рамок — None; файл рамок поменялся — в следующем состоянии."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs, self.icons = root / 'Client.txt', root / 'plan.json', root / 'runs', root / 'icons'
        self.plan.write_text(json.dumps(PLAN, ensure_ascii=False), encoding='utf-8')
        self.icons.mkdir()
        for name in ('boss-akthi', 'boss-anundr', 'boss-syvora'):
            for tail in ('', '-512'):
                (self.icons / (name + tail + '.webp')).write_bytes(b'RIFF')

    def tearDown(self):
        self.tmp.cleanup()

    def boxes(self, **kw):
        (self.icons / server.SHOT_BOXES).write_text(json.dumps(kw), encoding='utf-8')

    def found(self):
        """Бой босса карты, где герой (Кораллы, Сивора), и бои карт тира (/api/bz) свежим экземпляром программы."""
        app = BossPicsTest.start(self, area('20:00:00', 65, 'MapRugosa', 'Кораллы'))
        with app.cond:
            app.move_to('maps-65')
            v = app.view()
            found = app.bz_view('ru', 65)['maps']
        return v['bz']['zone'][0], [m['fight'] for m in found if 'Актхи' in str(m['fight']['name'])]

    def test_pair_and_single(self):
        """Пара Актхи и Анундр: stand на две фигуры по их рамкам; Сивора одна — None."""
        self.boxes(akthi=[0, 49, 512, 512], anundr=[0, 34, 512, 512], syvora=[100, 0, 400, 512])
        zone, pair = self.found()
        self.assertIsNone(zone['stand'])
        self.assertTrue(pair)
        for f in pair:
            self.assertEqual(f['shots'], ['akthi', 'anundr'])
            self.assertEqual(f['stand'], server.shot_stand([[0, 49, 512, 512], [0, 34, 512, 512]]))

    def test_no_box(self):
        """Рамки одной из фигур нет или нет файла рамок — None (картинки — каждая в своей доле кадра)."""
        self.boxes(akthi=[0, 49, 512, 512], syvora=[100, 0, 400, 512])
        _zone, pair = self.found()
        self.assertTrue(pair)
        self.assertTrue(all(f['shots'] == ['akthi', 'anundr'] and f['stand'] is None for f in pair))
        (self.icons / server.SHOT_BOXES).unlink()
        _zone, pair = self.found()
        self.assertTrue(all(f['stand'] is None for f in pair))

    def test_box_file_changes(self):
        """Файл рамок поменялся — бой босса шага (запись из двух названных боссов) в следующем состоянии по новым."""
        for name in ('boss-rudja', 'boss-rudja--2'):
            for tail in ('', '-512'):
                (self.icons / (name + tail + '.webp')).write_bytes(b'RIFF')
        self.boxes(rudja=[100, 0, 300, 512], **{'rudja--2': [0, 100, 512, 512]})
        app = BossPicsTest.start(self, area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))
        with app.cond:
            x = app.view()['bz']['goals']['boss-rudja']
        self.assertEqual(x['shots'], ['rudja', 'rudja--2'])
        self.assertEqual(x['stand'], server.shot_stand([[100, 0, 300, 512], [0, 100, 512, 512]]))
        self.boxes(rudja=[100, 0, 300, 512])
        with app.cond:
            x = app.view()['bz']['goals']['boss-rudja']
        self.assertIsNone(x['stand'])
        self.boxes(rudja=[50, 0, 450, 512], **{'rudja--2': [0, 0, 512, 512]})
        with app.cond:
            x = app.view()['bz']['goals']['boss-rudja']
        self.assertEqual(x['stand'], server.shot_stand([[50, 0, 450, 512], [0, 0, 512, 512]]))

    def test_waystone_maps(self):
        """Строки карт карточки камня: stand у пары, у одной фигуры — None."""
        from test_waystone import MOCK_STONE
        self.boxes(akthi=[0, 49, 512, 512], anundr=[0, 34, 512, 512], syvora=[100, 0, 400, 512])
        app = BossPicsTest.start(self, area('20:00:00', 18, 'G2_10_2', 'Шахта Маудун'))
        with app.cond:
            app.load_know()
            app.take_copy(MOCK_STONE, ts=100.0)
            app.view()
            body = json.loads(app.way_json('ru'))
        pair = [m for m in body['maps'] if m['shots'] == ['akthi', 'anundr']]
        self.assertTrue(pair)
        self.assertTrue(all(m['stand'] == server.shot_stand([[0, 49, 512, 512], [0, 34, 512, 512]]) for m in pair))
        self.assertTrue(all(m['stand'] is None for m in body['maps'] if len(m['shots']) < 2))

if __name__ == '__main__':
    unittest.main()
