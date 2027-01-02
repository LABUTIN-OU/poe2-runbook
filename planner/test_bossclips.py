# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Петли ударов боссов в программе (задание work/bestiary/TASK-hit-clips-system-2026-12-20.md, часть Б; формат набора —
договор work/bestiary/boss-clips/CONTRACT.md, формат 1): набор static/clips/<связка>/ (server.clip_index, clip_sets), у
боя, у боя найденной карты и у карты окна камня — clips (App._clips_of), у строки удара — ключ расчёта, адрес
/clips/<связка>/<файл> отдаёт ролик и кусками (byte_range), политика страницы пускает видео (media-src). Набор программы
(planner/static/clips) проверяется на настоящем каталоге: каждая петля читается, у каждого удара каждой страницы связки —
запись, вид петель один (server.CLIP_KIND).

Запуск: python -X utf8 -m unittest planner.test_bossclips"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bossdanger  # noqa: E402
import gamedata  # noqa: E402
import server  # noqa: E402
from test_bossview import CATALOG, PLAN, WEAK, Desk, area  # noqa: E402

HERE = Path(__file__).resolve().parent
KIND = server.CLIP_KIND
OTHER = 'h264' if KIND == 'av1' else 'av1'
STANCES = [{'key': 'calm', 'names': {'ru': 'спокойная', 'en': 'calm'}},
           {'key': 'rage', 'names': {'ru': 'в ярости', 'en': 'enraged', 'de': 'wütend'}}]


def bundle(root, name, pages, hits, files=(), stances=STANCES, **extra):
    """Связка набора в папке root/name: index.json формата 1 и файлы (пустые байты — содержимое серверу не важно)."""
    folder = Path(root) / name
    folder.mkdir(parents=True, exist_ok=True)
    idx = dict({'format': 1, 'game': '0.5.5.10', 'bundle': name, 'pages': pages,
                'accepted': {'date': '2026-12-20', 'game': '0.5.5.10'},
                'frame': {'side': 480, 'bg': '#1b1e21', 'glow': {'rgb': [127, 178, 255], 'alpha': 0.07, 'to': 0.8}},
                'files': {'av1': '{file}.av1.mp4', 'h264': '{file}.h264.mp4'}, 'stances': stances, 'hits': hits}, **extra)
    (folder / 'index.json').write_text(json.dumps(idx, ensure_ascii=False), encoding='utf-8')
    for f in files:
        (folder / f).write_bytes(b'\0\0\0\x18ftypisom')
    return folder


def loops(*parts):
    return {'loops': [{'stance': s, 'file': f, 'len': n, 'hits': h} for s, f, n, h in parts]}


class ClipIndexTest(unittest.TestCase):
    """index.json связки — как его читает сервер: что не сходится с договором, не в счёт."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_records_of_three_kinds(self):
        """Петли (по порядку стоек, с моментами попадания), «по названию» с кадром still и «приём выбирает сервер»."""
        folder = bundle(self.root, 'crow', ['crow', 'crow-map'], {
            'slam': loops(('calm', 'calm-slam', 2.5, [1.306]), ('rage', 'rage-slam', 4.5, [1.734, 2.216])),
            'charge': {'silent': {'reason': 'name', 'part_of': 'slam', 'still': 'still-calm-slam.webp'}},
            'ultimate': {'silent': {'reason': 'server'}}},
            files=['calm-slam.%s.mp4' % KIND, 'rage-slam.%s.mp4' % KIND, 'still-calm-slam.webp'])
        got = server.clip_index(folder)
        self.assertEqual(got['pages'], ['crow', 'crow-map'])
        self.assertEqual(got['stances']['rage'], {'ru': 'в ярости', 'en': 'enraged', 'de': 'wütend'})
        self.assertEqual(got['hits']['slam'], {'loops': [
            {'file': 'calm-slam.%s.mp4' % KIND, 'stance': 'calm', 'len': 2.5, 'hits': [1.306]},
            {'file': 'rage-slam.%s.mp4' % KIND, 'stance': 'rage', 'len': 4.5, 'hits': [1.734, 2.216]}]})
        self.assertEqual(got['hits']['charge'], {'silent': 'name', 'part_of': 'slam', 'still': 'still-calm-slam.webp'})
        self.assertEqual(got['hits']['ultimate'], {'silent': 'server'})
        self.assertEqual(server.clip_sets(self.root), {'crow': got})

    def test_what_does_not_fit_is_left_out(self):
        """Петля без файла этого вида, с незнакомой стойкой, с отметкой позже конца больше чем на кадр, с именем-путём —
        не петля; отметка позже конца не больше чем на кадр — на конце; удар без единой петли — без записи; кадра still
        нет — still None; неизвестная причина тишины — без записи."""
        folder = bundle(self.root, 'b', ['b'], {
            'one': loops(('calm', 'gone', 2.0, [1.0]), ('rage', 'ok', 2.0, [2.02, 0.5])),
            'two': loops(('bell', 'ok', 2.0, [1.0]), ('calm', 'ok', 2.0, [2.1]), ('calm', '../x', 2.0, []),
                         ('calm', 'other', 2.0, [])),
            'three': loops(('calm', 'ok', 0, []), ('calm', 'ok', 2.0, ['1'])),
            'four': {'silent': {'reason': 'name', 'part_of': 'one', 'still': 'still-gone.webp'}},
            'five': {'silent': {'reason': 'guess'}},
            'six': {'silent': {'reason': 'name'}}},
            files=['ok.%s.mp4' % KIND, 'other.%s.mp4' % OTHER])
        got = server.clip_index(folder)
        self.assertEqual(got['hits']['one'], {'loops': [{'file': 'ok.%s.mp4' % KIND, 'stance': 'rage', 'len': 2.0,
                                                         'hits': [2.0, 0.5]}]})
        self.assertEqual(got['hits']['four'], {'silent': 'name', 'part_of': 'one', 'still': None})
        self.assertEqual(sorted(got['hits']), ['four', 'one'])
        # другой вид петель — те же записи с файлами того вида
        self.assertEqual(server.clip_index(folder, OTHER)['hits']['two'],
                         {'loops': [{'file': 'other.%s.mp4' % OTHER, 'stance': 'calm', 'len': 2.0, 'hits': []}]})

    def test_bundle_not_accepted(self):
        """index.json нет, не читается, формат не 1, связка названа не по папке — петель у связки нет."""
        (self.root / 'none').mkdir()
        bundle(self.root, 'old', ['old'], {}, format=2)
        bundle(self.root, 'mine', ['mine'], {}, bundle='theirs')
        (self.root / 'bad').mkdir()
        (self.root / 'bad' / 'index.json').write_text('{', encoding='utf-8')
        bundle(self.root, 'Upper', ['x'], {})
        for name in ('none', 'old', 'mine', 'bad'):
            self.assertIsNone(server.clip_index(self.root / name), name)
        self.assertEqual(server.clip_sets(self.root), {})
        self.assertEqual(server.clip_sets(self.root / 'missing'), {})
        self.assertIsNone(server.clip_stamp(self.root / 'missing'))

    def test_byte_range(self):
        """Range: один промежуток байтов — кусок; несколько, не байты, конец раньше начала — весь файл; вне файла — 416."""
        br = server.byte_range
        self.assertEqual([br('bytes=0-', 100), br('bytes=10-20', 100), br('bytes=90-500', 100), br('bytes=-5', 100),
                          br('bytes=-500', 100), br(' bytes = 3 - 4 ', 100)],
                         [(0, 99), (10, 20), (90, 99), (95, 99), (0, 99), (3, 4)])
        self.assertEqual([br(None, 100), br('', 100), br('bytes=0-1,5-6', 100), br('items=0-1', 100),
                          br('bytes=5-1', 100), br('bytes=-', 100)], [None] * 6)
        self.assertEqual([br('bytes=100-', 100), br('bytes=-0', 100), br('bytes=0-', 0)], ['bad'] * 3)


class FightClipsTest(unittest.TestCase):
    """clips у боёв страницы: бой босса карты, бой найденной карты (/api/bz), карта окна камня (/api/way)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        self.icons, self.clips = root / 'icons', root / 'clips'
        self.plan.write_text(json.dumps(PLAN, ensure_ascii=False), encoding='utf-8')
        self.icons.mkdir()
        # связка Сиворы (её страница и страница-двойник): две петли, «по названию», «решает сервер»
        bundle(self.clips, 'syvora', ['syvora', 'syvora-twin'], {
            'water-spout': loops(('calm', 'calm-spout', 2.5, [1.25]), ('rage', 'rage-spout', 3.0, [0.5, 1.5])),
            'geyser': loops(('rage', 'rage-geyser', 1.833, [])),
            'water-jet': {'silent': {'reason': 'name', 'part_of': 'water-spout', 'still': 'still-calm-spout.webp'}},
            'screech': {'silent': {'reason': 'server'}},
            'not-her-hit': loops(('calm', 'calm-spout', 2.5, []))},
            files=['calm-spout.%s.mp4' % KIND, 'rage-spout.%s.mp4' % KIND, 'rage-geyser.%s.mp4' % KIND,
                   'still-calm-spout.webp'])

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, log):
        self.log.write_text(log, encoding='utf-8')
        if CATALOG is None:
            self.skipTest('нет каталога 0.5.5.10 (catalog/data/0.5.5.10)')
        app = server.App(self.log, self.plan, self.runs, catalog_dir=CATALOG, icons_dir=self.icons, clips_dir=self.clips)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        if bossdanger.load(app.catalog) is None:
            self.skipTest('в каталоге нет файла ударов (catalog/build_bosses.py)')
        app._desk_args['ru'] = ('stub',)
        app.desk_for = lambda lang: Desk(WEAK)
        return app

    def test_fight_of_the_map(self):
        """Бой босса карты — clips его связки: адреса роликов и кадра, стойки и имя удара, частью которого назван
        удар без движения, на языке страницы; ключ удара связки, которого у босса нет, — не в clips; у строк ударов —
        ключи расчёта, записи clips — у ударов из строк."""
        app = self.start(area('20:00:00', 65, 'MapRugosa', 'Кораллы'))
        with app.cond:
            app.move_to('maps-65')
            ru, en = app.view()['bz']['zone'][0], app.view('en')['bz']['zone'][0]
        data = bossdanger.load(app.catalog)
        name = {a['key']: data.names[a['n']] for a in data.bosses['syvora']['attacks']}
        lru, len_ = data.lang('ru'), data.lang('en')
        self.assertEqual(sorted(ru['clips']), ['geyser', 'screech', 'water-jet', 'water-spout'])
        self.assertEqual(ru['clips']['water-spout'], {'loops': [
            {'src': '/clips/syvora/calm-spout.%s.mp4' % KIND, 'stance': 'спокойная', 'len': 2.5, 'hits': [1.25]},
            {'src': '/clips/syvora/rage-spout.%s.mp4' % KIND, 'stance': 'в ярости', 'len': 3.0, 'hits': [0.5, 1.5]}]})
        self.assertEqual(ru['clips']['water-jet'], {'silent': 'name', 'part': name['water-spout'][lru],
                                                    'still': '/clips/syvora/still-calm-spout.webp'})
        self.assertEqual(ru['clips']['screech'], {'silent': 'server'})
        self.assertEqual([x['stance'] for x in en['clips']['water-spout']['loops']], ['calm', 'enraged'])
        self.assertEqual(en['clips']['water-jet']['part'], name['water-spout'][len_])
        keys = [r['key'] for r in ru['danger']['rows']]
        self.assertEqual(sorted(keys), sorted(name))
        self.assertTrue(set(ru['clips']) <= set(keys))
        # строки — те же, что без петель, плюс ключ
        self.assertEqual(sorted(ru['danger']['rows'][0]), sorted(['key', 'name', 'unit', 'pct', 'cls', 'why', 'a', 'b', 'lo', 'types']))

    def test_found_map_and_waystone(self):
        """Бой найденной карты (/api/bz) и карта окна камня (/api/way) — те же clips; у боссов без связки — None; строки
        ударов окна камня — с ключами."""
        from test_waystone import MOCK_STONE
        app = self.start(area('20:00:00', 65, 'MapRugosa', 'Кораллы'))
        with app.cond:
            app.move_to('maps-65')
            zone = app.view()['bz']['zone'][0]['clips']
            found = app.bz_view('ru', 65)['maps']
            app.load_know()
            app.take_copy(MOCK_STONE, ts=100.0)
            app.view()
            body = json.loads(app.way_json('ru'))
        fights = {m['map']: m['fight'] for m in found}
        self.assertEqual(fights['Кораллы']['clips'], zone)
        self.assertTrue(all(m['fight']['clips'] is None for m in found if 'syvora' not in str(m['fight']['key'])))
        coral = [m for m in body['maps'] if m['map'] == 'Кораллы']
        self.assertEqual([m['clips'] for m in coral], [zone])
        self.assertTrue(all(m['clips'] is None for m in body['maps'] if 'syvora' not in m['keys']))
        self.assertTrue(all('key' in r for rows in body['hits'].values() for r in rows))

    def test_set_follows_the_folder(self):
        """Набор читается по папке: связку убрали — у боя петель нет; файла петли нет — нет и петли; папки нет — нет."""
        app = self.start(area('20:00:00', 65, 'MapRugosa', 'Кораллы'))

        def clips():
            with app.cond:
                return app.view()['bz']['zone'][0]['clips']
        with app.cond:
            app.move_to('maps-65')
        self.assertEqual(len(clips()['water-spout']['loops']), 2)
        (self.clips / 'syvora' / ('rage-spout.%s.mp4' % KIND)).unlink()
        self.assertEqual([x['stance'] for x in clips()['water-spout']['loops']], ['спокойная'])
        (self.clips / 'syvora' / 'index.json').unlink()
        self.assertIsNone(clips())

    def test_pair_with_one_key_in_two_bundles(self):
        """Пара одной карты: ключ, который есть у обоих боссов из разных связок, — без записи (чья петля, по ключу не
        сказать); ключ одного из них — его записью; связка двух страниц пары — общая запись."""
        names = [['Удар', 'Strike'], ['Укус', 'Bite'], ['Рёв', 'Roar']]
        data = SimpleNamespace(langs=['ru', 'en'], names=names, bosses={
            'a': {'attacks': [{'key': 'strike', 'n': 0}, {'key': 'bite', 'n': 1}]},
            'b': {'attacks': [{'key': 'strike', 'n': 0}, {'key': 'roar', 'n': 2}]}})
        rec = {'loops': [{'file': 'x.%s.mp4' % KIND, 'stance': 'calm', 'len': 1.0, 'hits': []}]}
        own = {'pages': [], 'stances': {'calm': {'ru': 'спокойная'}}}
        sets = {'ba': dict(own, hits={'strike': rec, 'bite': rec}), 'bb': dict(own, hits={'strike': rec, 'roar': rec})}
        me = SimpleNamespace(_clips=sets, _clip_pages={'a': 'ba', 'b': 'bb'}, _clip_hit=server.App._clip_hit)
        got = server.App._clips_of(me, data, ['a', 'b'], 0)
        self.assertEqual(sorted(got), ['bite', 'roar'])
        self.assertEqual(got['bite']['loops'][0]['src'], '/clips/ba/x.%s.mp4' % KIND)
        me._clip_pages = {'a': 'ba', 'b': 'ba'}
        self.assertEqual(sorted(server.App._clips_of(me, data, ['a', 'b'], 0)), ['bite', 'strike'])
        me._clip_pages = {}
        self.assertIsNone(server.App._clips_of(me, data, ['a', 'b'], 0))


class ServeTest(unittest.TestCase):
    """Адрес /clips/<связка>/<файл>: ролик целиком и кусками, кадр still; чужой путь и несуществующий файл — нет;
    политика страницы пускает видео с самого сервера."""

    def test_served(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'Client.txt').write_text(area('20:00:00', 1, 'G1_1', 'Берег реки'), encoding='utf-8')
            (root / 'plan.json').write_text(json.dumps(PLAN, ensure_ascii=False), encoding='utf-8')
            folder = root / 'clips' / 'crow'
            folder.mkdir(parents=True)
            body = bytes(range(256)) * 4
            (folder / 'calm-slam.av1.mp4').write_bytes(body)
            (folder / 'still-a.webp').write_bytes(b'RIFF1234WEBP')
            app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs', clips_dir=root / 'clips')
            httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app, 0))
            port = httpd.server_address[1]
            httpd.RequestHandlerClass = server.make_handler(app, port)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            url = 'http://127.0.0.1:%d' % port

            def get(path, **headers):
                return urllib.request.urlopen(urllib.request.Request(url + path, headers=headers))
            try:
                with get('/clips/crow/calm-slam.av1.mp4') as r:
                    self.assertEqual((r.status, r.headers['Content-Type'], r.headers['Accept-Ranges']), (200, 'video/mp4', 'bytes'))
                    self.assertEqual(r.read(), body)
                with get('/clips/crow/calm-slam.av1.mp4', Range='bytes=100-199') as r:
                    self.assertEqual((r.status, r.headers['Content-Range'], r.headers['Content-Length']),
                                     (206, 'bytes 100-199/1024', '100'))
                    self.assertEqual(r.read(), body[100:200])
                with get('/clips/crow/calm-slam.av1.mp4', Range='bytes=0-') as r:
                    self.assertEqual((r.status, r.headers['Content-Range']), (206, 'bytes 0-1023/1024'))
                with get('/clips/crow/still-a.webp') as r:
                    self.assertEqual((r.headers['Content-Type'], r.read()), ('image/webp', b'RIFF1234WEBP'))
                for path, code, headers in (('/clips/crow/calm-slam.av1.mp4', 416, {'Range': 'bytes=5000-'}),
                                            ('/clips/crow/missing.av1.mp4', 404, {}),
                                            ('/clips/crow/..%2Findex.json', 404, {}),
                                            ('/clips/Crow/calm-slam.av1.mp4', 404, {}),
                                            ('/clips/crow/calm-slam.av1.txt', 404, {})):
                    with self.assertRaises(urllib.error.HTTPError) as e:
                        get(path, **headers)
                    self.assertEqual(e.exception.code, code, path)
                with get('/') as r:
                    self.assertIn("media-src 'self'", r.headers['Content-Security-Policy'])
            finally:
                httpd.shutdown()
                httpd.server_close()


class ClipSetToolTest(unittest.TestCase):
    """planner/clipset.py: в папку программы — ровно принятые связки набора, петли одного вида и кадры still; чего-то нет —
    отказ, ничего не записано."""

    def test_tool(self):
        import clipset
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            src, dst = root / 'set', root / 'program'
            hits = {'slam': loops(('calm', 'calm-slam', 2.5, [1.0])),
                    'charge': {'silent': {'reason': 'name', 'part_of': 'slam', 'still': 'still-calm-slam.webp'}}}
            bundle(src, 'crow', ['crow'], hits, files=['calm-slam.av1.mp4', 'calm-slam.h264.mp4', 'still-calm-slam.webp',
                                                      'manifest.json'])
            (src / 'not-accepted').mkdir()
            (src / 'not-accepted' / ('calm-x.%s.mp4' % KIND)).write_bytes(b'x')
            # в папке программы — старая связка и чужой файл: уходят
            (dst / 'old').mkdir(parents=True)
            (dst / 'old' / 'index.json').write_text('{}', encoding='utf-8')
            self.assertEqual(clipset.main([str(src), '--check', '--to', str(dst)]), 0)
            self.assertTrue((dst / 'old').is_dir())
            self.assertEqual(clipset.main([str(src), '--to', str(dst)]), 0)
            self.assertEqual(sorted(p.name for p in dst.iterdir()), ['crow'])
            self.assertEqual(sorted(p.name for p in (dst / 'crow').iterdir()),
                             sorted(['index.json', 'calm-slam.%s.mp4' % KIND, 'still-calm-slam.webp']))
            self.assertEqual((dst / 'crow' / 'index.json').read_bytes(), (src / 'crow' / 'index.json').read_bytes())
            self.assertEqual(server.clip_sets(dst)['crow']['hits']['slam']['loops'][0]['file'], 'calm-slam.%s.mp4' % KIND)
            # петли нет файлом нужного вида — отказ, в программе всё как было
            (src / 'crow' / ('calm-slam.%s.mp4' % KIND)).unlink()
            before = sorted(p.name for p in (dst / 'crow').iterdir())
            with self.assertRaises(SystemExit) as e:
                clipset.main([str(src), '--to', str(dst)])
            self.assertIn('no calm-slam.%s.mp4' % KIND, str(e.exception))
            self.assertEqual(sorted(p.name for p in (dst / 'crow').iterdir()), before)


class ProgramSetTest(unittest.TestCase):
    """Набор программы (planner/static/clips): то, что идёт в установщик, — на настоящем каталоге."""

    def catalogue(self):
        cat = gamedata.load(HERE.parent / 'catalog' / 'data')
        data = bossdanger.load(cat) if cat else None
        if data is None:
            self.skipTest('нет каталога с файлом ударов')
        return data

    def check_bundle(self, folder, data):
        """Связка набора программы: в папке ровно index.json, петли вида CLIP_KIND и кадры still; сервер берёт каждую
        петлю и каждый удар index.json; имена стоек — на всех языках файла ударов
        (у единственной стойки имени может не быть вовсе: строка стоек пустая); страницы связки есть в файле ударов; у
        каждой страницы все её удары — в hits, записи hits — объединение ударов страниц (договор, п. 1.1 и п. 2: у
        страниц связки удары могут быть разные), а сверх него — только «другие приёмы» её страниц на сайте (числа урона нет); удар «по названию» — часть удара с петлями."""
        name = folder.name
        idx = server.clip_index(folder)
        self.assertIsNotNone(idx, name)
        raw = json.loads((folder / 'index.json').read_text(encoding='utf-8'))
        need = {'index.json'}
        for key, rec in raw['hits'].items():
            for lp in rec.get('loops') or ():
                need.add(raw['files'][KIND].replace('{file}', lp['file']))
            if (rec.get('silent') or {}).get('still'):
                need.add(rec['silent']['still'])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), sorted(need), name)
        self.assertEqual(len(idx['hits']), len(raw['hits']), name)
        self.assertEqual(sum(len(r.get('loops') or ()) for r in idx['hits'].values()),
                         sum(len(r.get('loops') or ()) for r in raw['hits'].values()), name)
        self.assertEqual(sorted(idx['stances']), sorted(s['key'] for s in raw['stances']), name)
        for s in raw['stances']:
            named = [bool(s['names'].get(lg)) for lg in data.langs]
            self.assertTrue(all(named) or (len(raw['stances']) == 1 and not any(named)), (name, s['key']))
        pages = [p for p in idx['pages'] if p in data.bosses]
        self.assertEqual(pages, idx['pages'], name)
        have = set()
        for page in pages:
            own = {a['key'] for a in data.bosses[page]['attacks']}
            self.assertLessEqual(own, set(idx['hits']), (name, page))
            have |= own
        more, calc = set(idx['hits']) - have, HERE.parent / 'work' / 'site' / 'src' / 'bosses' / ('calc-%s.json' % raw['game'])
        if more and calc.is_file():                 # запись приёма без числа урона: карточка у него есть только на сайте
            rows = json.loads(calc.read_text(encoding='utf-8'))['bosses']
            self.assertLessEqual(more, {o['key'] for page in pages for o in rows[page].get('others') or ()}, name)
        for key, rec in idx['hits'].items():
            if rec.get('silent') == 'name':
                self.assertIn('loops', idx['hits'][rec['part_of']], (name, key))

    def test_program_set(self):
        """Каждая связка набора программы — check_bundle; у страниц связки удары могут быть разные — у каждой все её
        удары в hits, записей ровно на объединение."""
        folder = HERE / 'static' / 'clips'
        sets = server.clip_sets(folder)
        if not sets:
            self.skipTest('в программе нет набора петель (planner/static/clips)')
        data = self.catalogue()
        for name in sets:
            self.check_bundle(folder / name, data)

    def test_union_bundle(self):
        """Связка, у страниц которой удары разные (договор, п. 1.1: «Граф Жеонор» акта и карт — одна связка), — на
        временной связке baronphase2, в программу ничего не кладётся: hits — объединение ударов страниц — check_bundle
        принимает, сервер даёт каждой странице ровно её удары; без удара одной из страниц или с ключом, которого нет ни
        на одной, — не принимает."""
        data = self.catalogue()
        pages = ['count-geonor', 'count-geonor-map']
        if not all(p in data.bosses for p in pages):
            self.skipTest('в файле ударов нет страниц «Графа Жеонора»')
        own = {p: {a['key'] for a in data.bosses[p]['attacks']} for p in pages}
        union = set().union(*own.values())
        if all(keys == union for keys in own.values()):
            self.skipTest('у страниц «Графа Жеонора» удары одинаковые — объединения нет')
        stances = [{'key': 'calm', 'names': {lg: 'calm' for lg in data.langs}}]

        def make(root, keys):
            hits = {k: loops(('calm', 'calm-' + k, 2.0, [1.0])) for k in keys}
            return bundle(root, 'baronphase2', pages, hits, files=['calm-%s.%s.mp4' % (k, KIND) for k in keys],
                          stances=stances)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.check_bundle(make(root / 'union', union), data)
            me = SimpleNamespace(_clips=server.clip_sets(root / 'union'), _clip_pages={p: 'baronphase2' for p in pages},
                                 _clip_hit=server.App._clip_hit)
            for p in pages:
                self.assertEqual(set(server.App._clips_of(me, data, [p], data.lang('ru'))), own[p], p)
            for case, keys in (('missing', set(sorted(union)[1:])), ('extra', union | {'not-a-hit'})):
                with self.assertRaises(self.failureException, msg=case):
                    self.check_bundle(make(root / case, keys), data)

if __name__ == '__main__':
    unittest.main()
