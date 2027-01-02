# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Файл данных программы занят, когда его читают: антивирус сразу после обновления, копирование, облачная папка. До 26.12.2026 такой миг
запоминался как «данных нет» до перезапуска: без слова пропадали удары боссов, урон героя, уровни и награды из журнала игры. Теперь занятый файл
читается при следующем обращении, а посчитанное без него считается заново (datafile, App.data_again).

Запуск: python -m unittest planner.test_busydata
"""
import contextlib
import copy
import gzip
import io
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bossdanger  # noqa: E402
import craftdesk  # noqa: E402
import datafile  # noqa: E402
import gamedata  # noqa: E402
import herodamage  # noqa: E402
import i18n  # noqa: E402
import logtext  # noqa: E402
import planlib  # noqa: E402
import server  # noqa: E402
import test_desktop  # noqa: E402
import test_page_ready as pages  # noqa: E402
import test_waystone  # noqa: E402
from test_planlib import ROUTE, Lib, area, build, ln, text  # noqa: E402
from test_refusals import held  # noqa: E402

DATA = server.ROOT / 'catalog' / 'data'
LANGS = ('ru', 'en', 'de')
LINE = 'AsalaA2DreadnoughtCutOffHisHead'          # реплика игры: «Сехема Азала: …»
SAID = 'Часть данных игры не прочитана, подсказки неполные: нет доступа к «%s» — занято другой программой или не хватает прав. ' \
       'Прочтётся сама, когда файл освободится.'
NOW = time.mktime((2026, 11, 11, 20, 12, 0, 0, 0, -1))          # минута после последней строки лога
WINDOWS = unittest.skipUnless(os.name == 'nt', 'занятые файлы Windows')


class Clock:
    """Часы чтения данных (datafile): идут, только когда их двигает проверка."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def go(self, seconds):
        self.now += seconds


class Busy(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        for name, by in (('clock', self.clock), ('sleep', self.clock.go)):
            change = mock.patch.object(datafile, name, by)
            change.start()
            self.addCleanup(change.stop)
        datafile._waits.clear()
        self.addCleanup(datafile._waits.clear)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def put(self, name, body):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode('utf-8'))
        return path

    @contextlib.contextmanager
    def held_for(self, path, tries=1):
        """Файл path держит другая программа, пока его не подождут (datafile.sleep) tries раз; отдаёт список этих ожиданий."""
        hold, waited = held(path), []

        def sleep(seconds):
            self.clock.go(seconds)
            waited.append(seconds)
            if len(waited) == tries:
                hold.__exit__(None, None, None)
        hold.__enter__()
        try:
            with mock.patch.object(datafile, 'sleep', sleep):
                yield waited
        finally:
            hold.__exit__(None, None, None)

    def released(self, path, ask):
        """Что отвечает ask(), пока файл path держит другая программа, и что — после."""
        with held(path):
            was = ask()
        self.clock.go(datafile.PAUSE)
        return was, ask()


def packed(data):
    return gzip.compress(json.dumps(data, ensure_ascii=False).encode('utf-8'))


@WINDOWS
class FileTest(Busy):
    """Правило чтения само по себе."""

    def test_absent_busy_broken(self):
        """Файла нет — данных нет; занят — «не знаю»; испорчен — данных нет, и второй раз он не читается, пока не сменится."""
        path = self.put('a.json', {'a': 1})
        self.assertEqual(datafile.read(path), ({'a': 1}, True))
        self.assertEqual(datafile.read(self.dir / 'none.json'), (None, True))
        with held(path):
            self.assertEqual(datafile.read(path), (None, False))
        self.assertEqual((datafile.read(path), datafile.waits(path)), (({'a': 1}, True), False))
        good = packed({'a': 1})
        spoiled = good[:14] + bytes(255 - b for b in good[14:20]) + good[20:]
        with self.assertRaises(zlib.error):         # не OSError и не ValueError: до 26.12.2026 программа на таком файле падала
            gzip.decompress(spoiled)
        for body in (b'not a gzip at all', good[:-6], spoiled, gzip.compress(b'{')):
            path = self.put('b.json.gz', body)
            with self.subTest(body[:12]):
                self.assertEqual((datafile.read(path, datafile.packed), datafile.waits(path)), ((None, True), False))
        store, reads = {}, []

        def parse(body):
            reads.append(len(body))
            return datafile.packed(body)
        self.assertEqual([datafile.load(store, path, parse) for _ in range(3)], [None] * 3)
        path.write_bytes(packed({'b': 22}))
        self.assertEqual([datafile.load(store, path, parse) for _ in range(3)], [{'b': 22}] * 3)
        self.assertEqual(len(reads), 2)

    def test_what_was_read_before_stays(self):
        """Файл сменили и держат: работает прочитанное раньше; отпустили — новое; убрали — данных нет."""
        store, path = {}, self.put('a.json', {'a': 1})
        ask = lambda: datafile.load(store, path, datafile.plain)            # noqa: E731
        self.assertEqual(ask(), {'a': 1})
        self.put('a.json', {'a': 'другое'})
        self.assertEqual(self.released(path, ask), ({'a': 1}, {'a': 'другое'}))
        path.unlink()
        self.assertIsNone(ask())

    def test_a_busy_file_is_not_read_at_every_question(self):
        """Ответы ждут общий замок: занятый файл пробуют сразу ещё раз, а дальше — не чаще раза в PAUSE, сколько бы раз о нём ни спросили."""
        path, reads, real = self.put('a.json', {'a': 1}), [], Path.read_bytes

        def read(file):
            reads.append(file.name)
            return real(file)
        with mock.patch.object(Path, 'read_bytes', read):
            with held(path):
                for _ in range(50):
                    self.assertEqual(datafile.read(path), (None, False))
                self.assertEqual(len(reads), 2)
                self.clock.go(datafile.PAUSE / 2)
                datafile.read(path)
                self.assertEqual(len(reads), 2)
                self.clock.go(datafile.PAUSE / 2)
                datafile.read(path)
                datafile.read(path)
                self.assertEqual(len(reads), 3)
            self.assertEqual(datafile.read(path), (None, False))        # отпустили, а пробовать ещё рано
            self.clock.go(datafile.PAUSE)
            self.assertEqual((datafile.read(path), len(reads)), (({'a': 1}, True), 4))

    def test_a_slow_refusal(self):
        """Облачная папка отказывает не сразу: чем дольше ждали отказа, тем позже следующая попытка — больше одиннадцатой части времени это не берёт."""
        path = self.put('a.json', {'a': 1})

        def slow(file):
            self.clock.go(0.3)
            raise OSError(22, 'Invalid argument', str(file))
        with mock.patch.object(Path, 'read_bytes', slow):
            datafile.read(path)
            began, tries = self.clock.now, 0
            while self.clock.now < began + 30:
                was = self.clock.now
                datafile.read(path)
                tries += self.clock.now > was
                self.clock.go(0.05)
            self.assertLessEqual(tries, 10)
            began = self.clock.now
            self.assertRaises(OSError, datafile.Patient(), path)            # и запуск программы такие отказы не растягивают
            self.assertLess(self.clock.now - began, datafile.PATIENCE + 1)

    def test_who_waits_and_who_is_free(self):
        """again пробует занятые файлы сам; отпущенный — в freed, один раз. busy — кого не дождались дольше срока, soon — кого ещё ждут."""
        a, b, at = self.put('clips/a.json', {}), self.put('b.json', {}), len(datafile.freed)
        with held(a):
            with held(b):
                datafile.read(a)
                datafile.read(b)
                self.assertEqual((datafile.busy(datafile.LONG), datafile.soon(), datafile.waits(a.parent), datafile.waits(self.dir / 'clip')),
                                 ([], True, True, False))
                self.clock.go(datafile.LONG)
                self.assertEqual([p for p, _ in datafile.busy(datafile.LONG)], [str(b), str(a)])
                self.assertFalse(datafile.soon())
                datafile.again()
                self.assertEqual(datafile.freed[at:], [])
            self.clock.go(datafile.PAUSE)
            datafile.again()
            datafile.again()
            self.assertEqual((datafile.freed[at:], [p for p, _ in datafile.busy()]), ([str(b)], [str(a)]))
            a.with_name('c.json').write_bytes(b'{}')
        a.unlink()                      # пока ждали, файл убрали — ждать нечего
        self.clock.go(datafile.PAUSE)
        datafile.again()
        self.assertEqual((datafile.freed[at:], datafile.busy()), ([str(b), str(a)], []))

    def test_patience_is_one_for_all(self):
        """То, без чего не начать, ждут (Patient) — но на все файлы вместе не дольше срока, а отпустили раньше — читают сразу."""
        paths = [self.put('%d.json' % i, {'n': i}) for i in range(5)]
        read, began = datafile.Patient(note=True), self.clock.now
        with held(*paths):
            for path in paths:
                self.assertRaises(PermissionError, read, path)
        self.assertAlmostEqual(self.clock.now - began, datafile.PATIENCE, delta=0.01)
        self.assertEqual(len(datafile.busy(datafile.PATIENCE - 0.01)), 1)       # первого ждали всё это время
        self.assertEqual(len(datafile.busy()), 5)
        with self.held_for(paths[0], tries=3) as waited:
            self.assertEqual(json.loads(datafile.Patient()(paths[0])), {'n': 0})
        self.assertEqual(len(waited), 3)
        self.assertRaises(FileNotFoundError, datafile.Patient(), self.dir / 'none')


@WINDOWS
class PlaceTest(Busy):
    """Каждое место, где программа читает свои данные: занятый файл читается, когда его отпустят, а не после перезапуска."""

    def cat(self, **more):
        return dict({'dir': str(self.dir), 'logs': ['ru', 'en', 'de'], 'namePacks': ['ru', 'de']}, **more)

    def test_the_hits_of_bosses(self):
        path, cat = self.put('bosses.json.gz', packed({'game': '1.0', 'langs': ['ru'], 'names': {}, 'bosses': {}})), self.cat()
        was, now = self.released(path, lambda: bossdanger.load(cat))
        self.assertEqual((was, type(now)), (None, bossdanger.Data))
        self.assertIs(bossdanger.load(cat), now)            # и дальше — из памяти

    def test_the_tables_of_hero_damage(self):
        path, cat = self.put('damage.json.gz', packed({'levels': {'experience': [1, 2]}})), self.cat()
        was, now = self.released(path, lambda: herodamage.load_cat(cat))
        self.assertEqual((was, now), (None, {'levels': {'experience': [1, 2]}}))
        self.assertIs(herodamage.load_cat(cat), now)

    def test_the_texts_of_the_log(self):
        """Тексты журнала игры: занят файл своего языка — читается потом; занят английский, которым дополняются прочие, — дополнится потом."""
        own, en = self.put('log-de.json.gz', packed({'stat': {'a': ['eins']}})), self.put('log-en.json.gz', packed({'stat': {'a': ['one'], 'b': ['two']}}))
        cat = self.cat()
        self.assertEqual(self.released(own, lambda: gamedata.log_pack(cat, 'de')), (None, {'stat': {'a': ['eins'], 'b': ['two']}}))
        self.assertIs(gamedata.log_pack(cat, 'de'), gamedata.log_pack(cat, 'de'))
        other = self.put('two/log-de.json.gz', own.read_bytes())
        en = self.put('two/log-en.json.gz', en.read_bytes())
        cat = self.cat(dir=str(other.parent))
        ask = lambda: (gamedata.log_pack(cat, 'de') or {}).get('stat')      # noqa: E731
        self.assertEqual(self.released(en, ask), ({'a': ['eins']}, {'a': ['eins'], 'b': ['two']}))
        msg = self.put('log-msg.json', {'level': {'de': 'x'}})
        was, now = self.released(msg, lambda: gamedata.log_msgs(self.cat()))
        self.assertEqual((bool(was), bool(now)), (False, True))

    def test_the_names(self):
        path, cat = self.put('names-de.json.gz', packed({'names': {'Ring': 'Ring'}, 'nodes': {'n1': 'Knoten'}})), self.cat()
        was, now = self.released(path, lambda: gamedata.names_pack(cat, 'de'))
        self.assertEqual((was, (now or {}).get('nodes')), (None, {'n1': 'Knoten'}))
        self.assertIs(gamedata.names_pack(cat, 'de'), now)

    def test_frames_of_the_figures(self):
        """Рамки фигур: занят файл — пока прежние (сначала никаких)."""
        path = self.put(server.SHOT_BOXES, {'miller': [0, 1, 2, 3]})
        app = SimpleNamespace(icons_dir=self.dir, _boxes_seen=None, _shot_boxes={})
        self.assertEqual(self.released(path, lambda: server.App._boxes_now(app)), ({}, {'miller': [0, 1, 2, 3]}))
        self.put(server.SHOT_BOXES, {'smith': [10, 11, 12, 13]})
        self.assertEqual(self.released(path, lambda: server.App._boxes_now(app)), ({'miller': [0, 1, 2, 3]}, {'smith': [10, 11, 12, 13]}))

    def test_clips_of_the_hits(self):
        """Петли ударов: занят index.json связки — остальные связки на месте, а эта встанет, когда его отпустят."""
        from test_bossclips import KIND, bundle, loops
        for name in ('crow', 'miller'):
            bundle(self.dir, name, [name], {'slam': loops(('calm', 'slam', 2.5, []))}, files=['slam.%s.mp4' % KIND])
        app = SimpleNamespace(clips_dir=self.dir, _clips_seen=None, _clips={}, _clip_pages={})
        self.assertEqual(self.released(self.dir / 'crow' / 'index.json', lambda: sorted(server.App._clips_now(app))), (['miller'], ['crow', 'miller']))
        with mock.patch.object(server, 'clip_sets', side_effect=AssertionError('папка перечитана')):
            server.App._clips_now(app)

    def test_the_knowledge_of_waystones(self):
        """База знаний о путевых камнях: занята — программа о ней молчит и читает её следующим проходом; прочитанное раньше работает."""
        path = self.put('waystones.json', dict(test_waystone.KNOW))
        app = SimpleNamespace(catalog=test_waystone.CAT, know_path=path, _know_mtime=None, know=None, know_problems=[])
        read = lambda: (server.App.load_know(app), sorted((app.know or {}).get('mods') or ()) != [])        # noqa: E731
        self.assertEqual(self.released(path, read), ((False, False), (True, True)))
        self.assertEqual(read(), (False, True))
        was = app.know
        self.put('waystones.json', dict(test_waystone.KNOW, levels={'fair': 1, 'hard': 2, 'deadly': 3}))
        os.utime(path, (4102444800, 4102444800))
        with held(path):
            self.assertEqual((read(), app.know), ((False, True), was))
        self.clock.go(datafile.PAUSE)
        self.assertEqual((read(), app.know['levels']['deadly']), ((True, True), 3))

    def test_the_program_stats_of_a_plan_file(self):
        """Готовые статы программы: по ним файл плана получает номер версии. Занятый каталог — не «своих статов нет»."""
        self.put('catalog/data/current.txt', b'1.0')
        path = self.put('catalog/data/1.0/stats.json', {'stats': {'life': {}, 'es': {}}})
        for busy in (path.parent.parent / 'current.txt', path):
            with self.subTest(busy.name), mock.patch.object(planlib, '_READY', []), mock.patch.object(sys, '_MEIPASS', str(self.dir), create=True):
                self.assertEqual(self.released(busy, planlib.ready_stats), (None, frozenset({'life', 'es'})))

    def test_the_texts_of_the_page(self):
        """Перевод страницы и строки узлов дерева на её языке."""
        path = self.put('de.json', {'lang': 'de', 'texts': {'да': 'ja'}})
        with mock.patch.object(i18n, 'LANG_DIR', self.dir), mock.patch.object(i18n, '_tables', {}):
            was, now = self.released(path, lambda: i18n.table('de'))
        self.assertEqual((was, now['texts']), (None, {'да': 'ja'}))
        path = self.put('treestats.de.json', {'n1': ['+5 Stärke']})
        with mock.patch.object(i18n, 'STATIC_DIR', self.dir), mock.patch.object(i18n, '_node_lines', {}):
            self.assertEqual(self.released(path, lambda: i18n.node_lines('de')), ({}, {'n1': ['+5 Stärke']}))


def small_catalog(to):
    """Копия каталога проекта на трёх языках: файл, который держит проверка, — её собственный, соседние проверки свой читают."""
    version = (DATA / 'current.txt').read_text(encoding='utf-8').strip()
    folder = to / version
    folder.mkdir(parents=True)
    shutil.copyfile(DATA / 'current.txt', to / 'current.txt')
    for path in (DATA / version).iterdir():
        part, _, lang = path.name.partition('.')[0].partition('-')
        if part not in ('lang', 'log', 'names') or lang in (*LANGS, 'msg'):
            shutil.copyfile(path, folder / path.name)
    meta = json.loads((folder / 'meta.json').read_text(encoding='utf-8'))
    for key in ('languages', 'log', 'names'):
        meta[key] = [x for x in meta.get(key) or () if x in LANGS]
    (folder / 'meta.json').write_text(json.dumps(meta), encoding='utf-8')
    return folder


WORN = '\n--------\n'.join(('Класс предмета: Кольца\nРедкость: Волшебный\nЖелезное кольцо', 'Уровень предмета: 5',
                             '+7(6-10)% к сопротивлению огню')) + '\n'
RING = '\n--------\n'.join(('Класс предмета: Кольца\nРедкость: Редкий\nТёмный виток\nРубиновое кольцо', 'Требуется: Уровень 8',
                            '+25(20-30)% к сопротивлению огню (implicit)', 'Уровень предмета: 66', '+31 к силе\n+45 к максимуму здоровья')) + '\n'


class Program(Busy, Lib):
    """Программа на своём каталоге; её цикл проходит, когда его зовёт проверка."""

    def setUp(self):
        super().setUp()
        if not (DATA / 'current.txt').is_file():
            self.skipTest('каталог данных игры не собран')
        self.plan('dov', 'Первый')
        home = self.root / 'catalog'
        self.data = next(p for p in home.iterdir() if p.is_dir()) if home.is_dir() else small_catalog(home)
        clock = mock.patch('time.time', lambda: NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.addCleanup(self.forget)

    def forget(self):
        """Прочитанное с каталога проверки: он сейчас уйдёт с диска."""
        for store in (gamedata._LOG_PACKS, gamedata._LOG_ALONE, gamedata._NAME_PACKS, bossdanger._FILES, herodamage._FILES):
            for key in [k for k in store if str(k[0] if isinstance(k, tuple) else k).startswith(str(self.root))]:
                del store[key]

    def run_program(self, **more):
        self.said = io.StringIO()
        with contextlib.redirect_stdout(self.said):
            return self.start(catalog_dir=self.data.parent, **more)

    def passes(self, app, seconds=0.5, count=1):
        """Проходы цикла программы (App.loop)."""
        with contextlib.redirect_stdout(self.said):
            for _ in range(count):
                self.clock.go(seconds)
                app.again()
                app.tick()

    def said_about(self, app):
        with contextlib.redirect_stdout(self.said):
            return [r['say'] for r in json.loads(app.view_json('ru'))['kept'] if 'say' in r]

    def answers(self, app):
        with app.cond, contextlib.redirect_stdout(self.said):
            out = {'%s %s' % (name, lang): ask(lang) for lang in ('ru', 'de') for name, ask in (
                ('игра', lambda x: json.loads(app.view_json(x))), ('редактор', lambda x: app.answer(app.build_view(x), x)), ('реплики', app.speech_lines),
                ('награды', app.stat_lines))}
            for lang in ('ru', 'de'):
                (out['игра ' + lang]['copy'] or {}).pop('took', None)               # сколько миллисекунд считался ответ
        with contextlib.redirect_stdout(self.said):
            out.update({'крафт ' + lang: app.craft_json(lang) for lang in ('ru', 'de')})
        for path in (app.tree_path, app.atlas_path, app.ascendancy_path):
            out[path.name] = app.geo_file(path, 'de')
        return dict(out, прочее=[app.client_lang, app.xp_exp, app.variants, app.no_return, app.tiers, app.zone_levels, sorted(app._names)])


@WINDOWS
class HealTest(Program):
    """Файлы заняты, пока программа запускается и отвечает; отпустили — она отвечает слово в слово как та, что занятых не встречала."""
    want = None
    # Что App помнит не по данным игры: журнал, планы, фильтры, картинки, часы. Когда данные дочитали, это остаётся
    OWN = ('_pos', '_zone_tags', '_lib', '_fnames', '_boss_pics', '_boss_shots', '_shot_boxes', '_clips', '_clip_pages', '_copy_mono')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.home = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.home.cleanup)

    def setUp(self):
        with mock.patch.object(tempfile, 'TemporaryDirectory', lambda: SimpleNamespace(name=self.home.name, cleanup=lambda: None)):
            super().setUp()
        if not (self.root / 'runs').is_dir():
            app = self.run_program()
            with app.cond, contextlib.redirect_stdout(self.said):
                app.take_copy(WORN, NOW - 20)
                app.view_json('ru')
                self.assertTrue(app.wear({'row': 'slot:ring1:'}))           # записано в забег: на героях остальных программ кольцо уже надето

    def plan(self, *args, **more):          # планы, журнал и каталог у проверок этого класса одни
        if self.plans.is_dir():
            return
        path = super().plan(*args, **more) / 'build.json'
        body = json.loads(path.read_text(encoding='utf-8'))
        body['slots'].append({'id': 'ring1', 'name': 'Кольцо', 'classes': ['Ring'], 'gear': 'Ring'})
        body['stages'] = [{'id': 'start', 'name': 'Старт', 'stats': ['res_fire', 'res_cold', 'life']}]
        path.write_text(text(body), encoding='utf-8')

    def begin(self):
        """Программа, где на герое кольцо, а скопировано другое."""
        app = self.run_program()
        with app.cond, contextlib.redirect_stdout(self.said):
            app.take_copy(RING, NOW - 10)
        return app

    def alike(self, *names):
        cls = type(self)
        if cls.want is None:
            cls.want = self.answers(self.begin())
            self.forget()
        with held(*(self.data / n for n in names)):
            app = self.begin()
            got = None
            with contextlib.suppress(Exception):            # без каталога редактору отвечать нечего
                got = self.answers(app)
            self.assertNotEqual(got, self.want)
            self.passes(app, 3, count=2)
            turn = app._data_turn
        self.passes(app)
        self.assertEqual((app._data_turn, app._unread(), datafile.busy()), (turn + 1, (), []))
        got = self.answers(app)
        for key, want in self.want.items():
            self.assertEqual(got[key], want, key)

    def test_every_memory_is_known(self):
        """Всё, что программа запомнила, пока отвечала, либо посчитано по данным игры и считается заново, когда их дочитали (App.FROM_DATA), либо
        названо в OWN. Новая память идёт в один из двух списков: забытая показывала бы и дальше посчитанное без данных."""
        was, init = {}, server.App.__init__

        def noted(app, *args, **more):
            init(app, *args, **more)
            was.update({k: copy.copy(v) if isinstance(v, (dict, list, set)) else v for k, v in vars(app).items()})
        with mock.patch.object(server.App, '__init__', noted):
            app = self.begin()
        self.answers(app)
        new = {k for k, v in vars(app).items() if k.startswith('_') and v != was.get(k)}
        self.assertEqual(sorted(new - {*app.FROM_DATA, *self.OWN}), [])

    def test_a_count_that_began_before(self):
        """Строки «под крафт» считает свой поток, без общего замка (App._path_loop): начатый по неполным данным, он кончает и после того, как их
        дочитали, и кладёт ответы в память модулей. Нынешние счета их не берут: в подписи (Desk.memo_sig) стоит и номер чтения данных."""
        def sig(app):
            with app.cond, contextlib.redirect_stdout(self.said):
                app.view_json('ru')
                return app._path_sig('ru')
        with held(self.data / 'implicits.json'):
            app = self.begin()
            was = sig(app)
            desk = craftdesk.Desk(*app._desk_args['ru'], lang='ru', **dict(app._desk_kw['ru'], grow={}))
            self.passes(app, 3, count=2)
            self.assertEqual(sig(app), was)                 # пока файл ждут, счёт не начинается заново
        self.passes(app)
        desk.plain_word('ring1', 'ring1', app.copied)
        late = {k[0] if isinstance(k[0], str) else k[0][0] for memory in (craftdesk._CHEAP, craftdesk._DEAR) for k in memory}
        self.assertEqual(late, {was})
        self.assertNotIn(sig(app), late)

    def test_names_of_the_game(self):
        self.alike('names-ru.json.gz', 'names-de.json.gz')

    def test_texts_of_the_log(self):
        self.alike('log-ru.json.gz', 'log-de.json.gz')

    def test_bosses_and_damage(self):
        self.alike('bosses.json.gz', 'damage.json.gz')

    def test_a_part_of_the_catalog(self):
        self.alike('gems.json', 'coins.json', 'stats.json')

    def test_the_catalog_itself(self):
        self.alike('bases.json')


@WINDOWS
class CatalogTest(Program):
    def test_a_moment_at_the_start(self):
        """Файл каталога держали доли секунды: каталог дочитан сразу — и обязательная часть, и остальные."""
        for name in ('mods.json', 'gems.json', 'lang-de.json'):
            with self.subTest(name), self.held_for(self.data / name):
                cat = gamedata.load(self.data.parent)
                self.assertTrue(cat and cat['mods'] and cat['gems'] and cat['lang']['de'])
                self.assertEqual((cat.get('_unread'), datafile.busy()), (None, []))

    def test_an_old_folder(self):
        """В папке данных постарше части нет совсем: каталог принят как всегда — ни замечания, ни ожидания, и план записывается."""
        (self.data / 'coins.json').unlink()
        app = self.run_program()
        self.assertEqual((app.base_catalog['coins'], app._unread(), datafile.busy(), self.clock.now), ({}, (), [], 1000.0))
        self.passes(app, 3, count=3)
        self.assertEqual((self.said_about(app), app._data_turn), ([], 0))
        self.assertTrue(app.save_page('', {'stamp': app.plan_stamp(), 'title': 'Второй'})[0])

    def test_the_page_says_it(self):
        """Файл не читается дольше LONG: «Игра» говорит об этом там же, где о файлах игрока, журнал — одной строкой. Отпустили — строка ушла, а
        данные прочитаны."""
        for name, empty in (('gems.json', lambda app: not app.base_catalog['gems']), ('mods.json', lambda app: app.base_catalog is None)):
            with self.subTest(name):
                with held(self.data / name):
                    app = self.run_program()
                    self.assertTrue(empty(app))
                    self.assertEqual(self.said_about(app), [])          # пока его просто ждут
                    was = app.state_version
                    self.passes(app, datafile.LONG)
                    self.assertGreater(app.state_version, was)          # страница перерисуется
                    self.assertEqual(self.said_about(app), [SAID % name])
                    was = app.state_version
                    self.passes(app, count=20)
                    self.assertEqual((app.state_version, self.said.getvalue().count(name)), (was, 1), self.said.getvalue())
                    for lang in ('de', 'ja'):
                        row = next(r['say'] for r in json.loads(app.view_json(lang))['kept'])
                        self.assertIn(name, row)
                        self.assertNotRegex(row, i18n.CYR)
                self.passes(app)
                self.assertEqual((self.said_about(app), empty(app), app._data_turn), ([], False, 1))
                self.assertGreater(app.state_version, was)

    def test_the_game_reference(self):
        """Справочник игры занят при запуске: плана ещё нет, и журнал прочитан без его реплик. Отпустили — план на месте, и услышанное раньше
        засчитано."""
        know, config = self.root / 'knowledge', self.root / 'poe2_production_Config.ini'
        shutil.copytree(server.ROOT / 'knowledge', know)
        config.write_text('[LANGUAGE]\nlanguage=ru\n', encoding='utf-8')
        (self.plans / 'dov' / 'route.json').write_text(text(dict(ROUTE, goals=[
            {'id': 'said', 'kind': 'boss', 'title': 'Сказавший', 'need': 'clearfell', 'heard': LINE}])), encoding='utf-8')
        self.more_log(ln('20:11:00', self.run_program().speech_lines('ru')[LINE]))
        whole = self.run_program(knowledge_dir=know, config_path=config)
        self.passes(whole)
        self.assertEqual([b['closedBy'] for b in json.loads(whole.view_json('ru'))['bosses']], ['phrase'])
        with held(know / 'landmarks.json'):
            app = self.run_program(knowledge_dir=know, config_path=config)
            self.passes(app, 3, count=2)
            self.assertIn('landmarks.json', str(app.plan_error))
            self.assertEqual(self.said_about(app), [])          # это уже сказано о плане
        self.passes(app)
        self.passes(whole)          # список отпущенных файлов у программ одного процесса общий: и этой надо его прочесть
        self.assertEqual(self.answers(app), self.answers(whole))

    def test_the_plan_is_not_rewritten_without_the_catalog(self):
        """Каталог неполон: правка редактора не записывается, этапы прежнего вида не переводятся в файле. Прочитан — и то и другое идёт."""
        path = self.plans / 'dov' / 'build.json'
        path.write_text(text(dict(build('Первый'), stages=[{'id': 'start', 'name': 'Кампания', 'stats': ['life']}])), encoding='utf-8')
        was = path.read_bytes()
        for name in ('stats.json', 'gems.json'):
            with self.subTest(name):
                with held(self.data / name):
                    app = self.run_program()
                    with contextlib.redirect_stdout(self.said):
                        ok, answer = app.save_page('', {'stamp': app.plan_stamp(), 'title': 'Второй'})
                    self.assertEqual((ok, path.read_bytes()), (False, was))
                    self.assertIn('план не записан: нет доступа к «%s»' % name, answer)
                self.passes(app, 3)
                self.assertIsInstance(json.loads(path.read_bytes())['stages'][0]['stats'], dict)
                with contextlib.redirect_stdout(self.said):
                    self.assertTrue(app.save_page('', {'stamp': app.plan_stamp(), 'title': 'Второй'})[0])
                path.write_bytes(was)

    def test_the_plan_is_not_judged_without_data(self):
        """Файл, по которому судят план, занят с самого запуска: судить нечем, и о плане страницы молчат, а «Проверка билда» говорит, чего не хватает.
        До 26.12.2026 «Игра» и «Редактор» показывали в эти секунды ложные замечания. Отпустили — замечания те же, что у программы, которая занятых не
        встречала; занятый позже файл их не отменяет."""
        (self.plans / 'dov' / 'build.json').write_text(text({
            'version': 3, 'title': 'Первый', 'routeId': 'campaign', 'hero': {'class': 'Sorceress'},
            'stages': [{'id': 'start', 'name': 'Старт', 'attrs': ['int'], 'stats': {'order': ['life'], 'sum': ['res_fire'], 'tie': []}}],
            'goals': [{'id': 'spark', 'kind': 'skill', 'group': 'Навыки', 'title': 'Искра (Spark)', 'gemFrom': 3, 'need': 'clearfell'},
                      {'id': 'lost', 'kind': 'resource', 'group': 'Ресурсы', 'title': '7000 золота', 'need': 'nowhere'}]}), encoding='utf-8')
        tree, init = self.root / 'tree.json', server.App.__init__
        shutil.copyfile(server.HERE / 'static' / 'tree.json', tree)

        def own_tree(app, *args, **more):
            init(app, *args, **more)
            app.tree_path = tree

        def said(app, *drafts):
            with app.cond, contextlib.redirect_stdout(self.said):
                page = app.build_view('ru')
                checks = [[str(f['text']) for f in x.get('findings') or ()] for x in (page, *map(app.check_page, drafts))]
                return json.loads(app.view_json('ru'))['planProblems'], [str(x) for x in page.get('problems') or ()], checks
        lost = 'Цель «lost»: нет шага «nowhere»'
        with mock.patch.object(server.App, '__init__', own_tree):
            whole = said(self.run_program())
            self.assertEqual((whole[:2], lost in whole[2][0]), (([lost], [lost]), True))
            for path, drafts in ((self.data / 'stats.json', ({}, {'title': 'Другой'})), (tree, ()), (self.data / 'bases.json', ())):
                with self.subTest(path.name):
                    with held(path):
                        app = self.run_program()
                        # без каталога редактор не открывается вовсе — и проверять билд негде
                        silent = [], [], [[SAID % path.name] if app.base_catalog else []] * (1 + len(drafts))
                        self.assertEqual(said(app, *drafts), silent)
                        self.passes(app, count=2)
                    self.clock.go(0.5)
                    datafile.again()            # отпустили и прочли, а пересчитать ещё не успели
                    self.assertEqual(datafile.busy(), [])
                    self.assertEqual(said(app, *drafts), silent)
                    self.passes(app)
                    self.assertEqual(said(app), whole)
            with held(tree, *self.data.iterdir()):
                self.passes(app, count=2)
                self.assertEqual(said(app), whole)

    def test_zones_and_trees(self):
        """Что читается с базой знаний и деревьями: зоны одного названия, зоны без возврата, дерево героя и атласа, что дают узлы."""
        know = self.root / 'knowledge'
        shutil.copytree(server.ROOT / 'knowledge', know)
        files = [know / n for n in ('area-variants.json', 'no-return.json', 'waystones.json')]
        with held(*files):
            app = self.run_program(knowledge_dir=know)
            self.assertEqual((dict(app.variants), set(app.no_return), app.know), ({}, set(), None))
        self.passes(app, 3)
        self.assertTrue(app.variants and app.no_return and app.know)
        app = self.run_program()
        static = self.root / 'static'
        static.mkdir()
        for name in ('tree.json', 'atlas.json', 'ascendancy.json', 'treestats.json', 'treevalues.json', 'atlasstats.json'):
            shutil.copyfile(server.HERE / 'static' / name, static / name)
        app.tree_path, app.atlas_path, app.ascendancy_path = (static / n for n in ('tree.json', 'atlas.json', 'ascendancy.json'))
        app.treestats_path, app.atlasstats_path = static / 'treestats.json', static / 'atlasstats.json'
        ask = lambda: [bool(x) for x in (app.tree_geo('tree'), app.tree_geo('ascendancy'), app.tree_lines(), app.tree_values(),        # noqa: E731
                                         (app.tree_geo('atlas') or {}).get('opts'))]
        app._geo, app._tree_lines, app._tree_values = {}, (None, {}), (None, {})
        with held(*static.iterdir()):
            self.assertEqual(ask(), [False] * 5)
        self.passes(app, 3)
        self.assertEqual(ask(), [True] * 5)
        app._geo.clear()
        with held(app.atlasstats_path):                     # дерево атласа прочитано, а варианты его узлов — нет
            self.assertEqual(ask(), [True] * 4 + [False])
        self.passes(app, 3)
        self.assertEqual(ask(), [True] * 5)

    def test_the_names_of_flask_stats(self):
        """Названия готовых статов флаконов каталог берёт из переводов, когда его читают. Файл перевода отпустили — каталог читается заново, а если как раз
        тогда занят его собственный файл, то когда отпустят и его."""
        folder = self.root / 'lang'
        shutil.copytree(i18n.LANG_DIR, folder)
        with mock.patch.object(i18n, 'LANG_DIR', folder), mock.patch.object(i18n, '_tables', {}):
            with held(folder / 'de.json'):
                app = self.run_program()
                self.passes(app, datafile.LONG)
            said = [app.base_catalog['lang']['de']['statNames']['flask_life'][0]]
            with held(self.data / 'mods.json'):
                self.passes(app, count=2)
                said.append(app.base_catalog['lang']['de']['statNames']['flask_life'][0])
            self.passes(app, count=2)
            said.append(app.base_catalog['lang']['de']['statNames']['flask_life'][0])
        self.assertEqual(said, ['Life Recovery', 'Life Recovery', 'Lebenswiederherstellung'])

    def test_the_name_of_a_filter(self):
        """Файл фильтра игры занят, когда программа читала его название: оно встаёт, как только файл отпустят, а о самом файле страница молчит."""
        filters = self.root / 'filters'
        filters.mkdir()
        path = filters / 'abc'
        path.write_text('%s\n#name:Мой\n' % server.FILTER_HEAD, encoding='utf-8')
        with held(path):
            app = self.run_program(filters_dir=filters)
            self.passes(app, 3, count=2)
            self.assertEqual((app.filter_names()['abc']['name'], self.said_about(app)), ('', []))
        self.passes(app)
        self.assertEqual(app.filter_names()['abc']['name'], 'Мой')
        self.assertEqual(app._data_turn, 0)                 # это файл игрока: данные игры заново не считаются


@WINDOWS
class PlanTest(Program):
    """Файлы плана заняты, когда программа запускается: лог она читает без плана. Отпустили — план на месте, а реплики, которых он ждёт, засчитаны, где бы
    в логе они ни стояли. До 26.12.2026 их засчитывал только следующий запуск."""

    def setUp(self):
        super().setUp()
        self.config = self.root / 'poe2_production_Config.ini'
        self.config.write_text('[LANGUAGE]\nlanguage=ru\n', encoding='utf-8')
        self.waits('dov')
        self.said_line = self.run_program().speech_lines('ru')[LINE]

    def waits(self, pid):
        """План pid ждёт реплику LINE: она закрывает босса."""
        (self.plans / pid / 'route.json').write_text(text(dict(ROUTE, goals=[
            {'id': 'said', 'kind': 'boss', 'title': 'Сказавший', 'need': 'clearfell', 'heard': LINE}])), encoding='utf-8')

    def launch(self):
        """Программа, запущенная настоящим порядком (server.prepare)."""
        args = {'port': 0, 'log': self.log, 'plans': self.plans, 'runs': self.root / 'runs', 'archive': self.root / 'archive', 'config': self.config,
                'filters': self.root / 'none', 'settings': self.root / 'settings.json', 'catalog': self.data.parent}
        self.said = io.StringIO()
        with contextlib.redirect_stdout(self.said):
            app, httpd, _url, _args = server.prepare([x for k, v in args.items() for x in ('--' + k, str(v))] + ['--offline', '--no-clip'])
        httpd.server_close()
        return app

    def state(self, app):
        """Ответ «Игры», забеги с их событиями и что о текущем герое записано на диск."""
        with app.cond, contextlib.redirect_stdout(self.said):
            view = json.loads(app.view_json('ru'))
        return view, {rid: run.events for rid, run in app.runs.items()}, json.loads(app._run_path(app.run).read_text(encoding='utf-8'))

    def heard(self, app):
        return [[e['type'] for e in run.events].count('say') for run in app.runs.values()]

    def alike(self, *files, late=()):
        """Файлы files заняты при запуске, late — строки лога, которые легли в него, пока их держат: отпустили — всё как у программы, которая
        занятых не встречала."""
        saved = {p: p.read_bytes() for p in (self.root / 'runs').rglob('*') if p.is_file()} if (self.root / 'runs').is_dir() else {}
        with held(*files):
            app = self.launch()
            app.replay = mock.Mock(wraps=app.replay)
            self.passes(app, 3, count=2)
            was = self.heard(app)
            self.more_log(*late)
            self.passes(app)
        self.passes(app, count=4)
        got = self.state(app)
        for p in list((self.root / 'runs').rglob('*')):     # второй запуск — на тех же файлах, что были у первого
            if p.is_file() and p not in saved:
                p.unlink()
        for p, body in saved.items():
            p.write_bytes(body)
        whole = self.launch()
        self.passes(whole)
        self.assertEqual((got, app.replay.call_count), (self.state(whole), 1))      # и лог перечитан один раз: когда файл отпустили
        return was, self.heard(app)

    def test_any_file_of_the_plan(self):
        self.more_log(ln('20:11:00', self.said_line))
        for name in ('plan.json', 'route.json', 'build.json'):
            with self.subTest(name):
                self.assertEqual(self.alike(self.plans / 'dov' / name), ([0], [1]))

    def test_a_line_while_it_waits(self):
        """Реплика прозвучала, когда программа уже работала, а файл плана ещё занят."""
        self.assertEqual(self.alike(self.plans / 'dov' / 'route.json', late=[ln('20:11:00', self.said_line)]), ([0], [1]))

    def test_the_plan_of_another_hero(self):
        """Героев в логе двое, и план у каждого свой: занят план того, кем играли раньше, — реплика находится в его забеге."""
        app = self.launch()
        self.plan('a', 'Без реплик', goal='spark')          # первый в библиотеке: с ним программа начинает читать лог
        with app.cond, contextlib.redirect_stdout(self.said):
            self.assertTrue(app.bind_plan('dov')[0])
        self.more_log(ln('20:11:00', self.said_line), area('20:20:00', 1, 'G1_1', 'Берег реки'), area('20:21:00', 2, 'G1_2', 'Клирфелл'))
        self.passes(app)
        with app.cond, contextlib.redirect_stdout(self.said):
            self.assertTrue(app.bind_plan('a')[0])
        self.assertEqual(self.alike(self.plans / 'dov' / 'route.json'), ([0, 0], [1, 0]))

    def test_whose_plan_is_busy(self):
        """Занят runs/plans.json, а копии рядом с ним нет: по какому плану идёт герой, программа узнаёт, только когда файл отпустили."""
        self.plan('a', 'Без реплик', goal='spark')          # первый в библиотеке: по нему идёт герой, о котором слова нет
        app = self.launch()
        with app.cond, contextlib.redirect_stdout(self.said):
            self.assertTrue(app.bind_plan('dov')[0])
        self.more_log(ln('20:11:00', self.said_line))
        path = app._run_plans_path()
        for copy_ in path.parent.glob(path.name + '.*'):
            copy_.unlink()
        self.assertEqual(self.alike(path), ([0], [1]))

    def test_a_plan_read_before(self):
        """План уже прочитан, а его файл заняли позже: лог из-за этого не перечитывается."""
        app = self.launch()
        self.passes(app)
        with mock.patch.object(app, 'replay', wraps=app.replay) as again:
            path = self.plans / 'dov' / 'build.json'
            path.write_text(path.read_text(encoding='utf-8').replace('Первый', 'Второй'), encoding='utf-8')
            with held(path):
                self.passes(app, count=2)
                self.more_log(ln('20:11:00', self.said_line))
                self.passes(app, count=2)
            self.passes(app, count=2)
        self.assertEqual((again.call_count, app.plan['title'], self.heard(app)), (0, 'Второй', [1]))


class LangTest(Program):
    """Язык клиента игры называет файл её настроек, а нет его — сам журнал. До 26.12.2026 без файла настроек язык не узнавался вовсе, и из журнала
    не брались ни уровни, ни награды."""
    LEVEL = ln('20:40:00', ': Varra (Sorceress) is now level 9')

    def setUp(self):
        super().setUp()
        self.config = self.root / 'poe2_production_Config.ini'

    def levels(self, app):
        return app.client_lang, [e['level'] for e in app.run.events if e['type'] == 'level']

    def settings(self, words, at):
        self.config.write_text(words, encoding='utf-8')
        os.utime(self.config, (at, at))

    def test_no_settings_file(self):
        self.more_log(self.LEVEL)
        app = self.run_program(config_path=self.config)
        self.passes(app)
        self.assertEqual((self.levels(app), app.page_lang('auto')), (('en', [9]), 'en'))

    def test_the_line_comes_later(self):
        """Строки, по которой виден язык, в журнале ещё нет: программа ждёт её и смотрит только новые строки, а не весь журнал каждые полсекунды."""
        for words in (None, '[UI]\nitem_filter=None\n'):           # файла нет — и файл есть, а языка в нём нет
            if words:
                self.settings(words, 4102444800)
            size = self.log.stat().st_size
            app = self.run_program(config_path=self.config)
            self.passes(app)
            with self.subTest(words), mock.patch.object(logtext, 'detect', wraps=logtext.detect) as look:
                self.passes(app, count=5)
                self.assertEqual((app.client_lang, look.call_count), (None, 0))
                self.more_log(*[ln('20:39:00', '#Сосед: %d' % i) for i in range(200)])
                self.passes(app, count=5)
                self.assertEqual((app.client_lang, look.call_count), (None, 1))
                self.more_log(self.LEVEL)
                self.passes(app, count=5)
                self.assertEqual((self.levels(app), look.call_count), (('en', [9]), 2))
                self.assertLess(len(look.call_args.args[0]), 60)
            with open(self.log, 'r+b') as f:                       # журнал — как был до проверки
                f.truncate(size)

    @WINDOWS
    def test_the_settings_are_believed(self):
        """Файл настроек появился или его отпустила другая программа: язык — тот, что назван в нём."""
        self.more_log(self.LEVEL)
        app = self.run_program(config_path=self.config)
        self.passes(app)
        self.assertEqual(app.client_lang, 'en')
        self.settings('[LANGUAGE]\nlanguage=de\n', 4102444800)
        self.passes(app)
        self.assertEqual((app.client_lang, app.log_text.lang), ('de', 'de'))
        with held(self.config):
            app = self.run_program(config_path=self.config)
            self.passes(app)
            self.assertEqual(app.client_lang, 'en')
        self.passes(app)
        self.assertEqual(app.client_lang, 'de')

    @WINDOWS
    def test_the_marks_of_languages_were_busy(self):
        """Файл, по которому язык узнаётся, был занят в тот миг, когда о языке спросили."""
        self.more_log(self.LEVEL)
        with held(self.data / 'log-msg.json'):
            app = self.run_program(config_path=self.config)
            self.passes(app)
            self.assertIsNone(app.client_lang)
        self.passes(app, 3)
        self.assertEqual(self.levels(app), ('en', [9]))


class PagesTest(Program):
    """Что получает страница, пока файл занят: «спроси ещё раз» (503), а не «такого нет» (404) и не ответ без данных."""

    def serve(self, app):
        httpd = server.PageServer(('127.0.0.1', 0), server.make_handler(app, 0))
        self.port = httpd.server_address[1]
        httpd.RequestHandlerClass = server.make_handler(app, self.port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return httpd

    def get(self, path):
        try:
            with urllib.request.urlopen('http://127.0.0.1:%d%s' % (self.port, path)) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    @WINDOWS
    def test_the_page_asks_again(self):
        static, names = self.root / 'static', ('tree.json', 'treestats.json', 'treestats.de.json', 'atlasstats.json')
        static.mkdir()
        for name in names:
            shutil.copyfile(server.HERE / 'static' / name, static / name)
        app = self.run_program()
        app.tree_path, app.treestats_path, app.atlasstats_path = static / 'tree.json', static / 'treestats.json', static / 'atlasstats.json'
        app.ascendancy_path = static / 'none.json'
        self.serve(app)
        self.assertEqual(self.get('/ascendancy.json')[0], 404)              # файла нет — нет и карты
        for name in names:
            path = '/%s?lang=en' % name
            with self.subTest(name):
                with held(static / name):
                    self.assertEqual(self.get(path)[0], 503)
                self.assertEqual(self.get(path), (200, (static / name).read_bytes()))
        self.passes(app)
        with held(static / 'treestats.de.json'):            # этот файл берёт только страница — но и о нём «Игра» скажет
            self.get('/treestats.de.json')
            self.passes(app, datafile.LONG)
            self.assertEqual((self.get('/treestats.de.json')[0], self.said_about(app)), (503, [SAID % 'treestats.de.json']))

    @WINDOWS
    def test_pictures_and_clips(self):
        """Картинку или ролик держит другая программа — «спроси ещё раз»: «такого нет» страница запоминает и больше картинку не просит."""
        icons, clips = self.root / 'icons', self.root / 'clips'
        files = {'/icons/skill-companion-0.webp': icons / 'skill-companion-0.webp', '/clips/miller/slam.mp4': clips / 'miller' / 'slam.mp4'}
        for path in files.values():
            path.parent.mkdir(parents=True)
            path.write_bytes(b'RIFF')
        app = self.run_program()
        app.icons_dir, app.clips_dir = icons, clips
        self.serve(app)
        for ask, path in files.items():
            with self.subTest(ask):
                with held(path):
                    self.assertEqual(self.get(ask)[0], 503)
                self.assertEqual(self.get(ask), (200, b'RIFF'))
                path.unlink()
                self.assertEqual(self.get(ask)[0], 404)

    @WINDOWS
    def test_names_and_texts(self):
        """Ответ, посчитанный без занятого файла, страница не получает, пока его ждут; не дождались — получает какой есть."""
        asked = {'/tree.json?lang=de': lambda x: x.get('here'), '/api/build?lang=de': lambda x: x.get('title'),
                 '/api/speech?lang=de': lambda x: x[LINE] != 'Sekhema Asala: It is done.',
                 '/api/stats?lang=de': lambda x: any('Stärke' in t for t in x.values())}
        app = self.run_program()
        self.serve(app)
        with held(self.data / 'names-de.json.gz', self.data / 'log-de.json.gz'):
            self.assertEqual({path: self.get(path)[0] for path in asked}, dict.fromkeys(asked, 503))
            self.clock.go(datafile.LONG)
            self.assertEqual({path: self.get(path)[0] for path in asked}, dict.fromkeys(asked, 200))
        self.clock.go(datafile.PAUSE)
        datafile.again()            # отпустили, а посчитанное без файлов программа ещё не сменила — она сделает это следующим проходом
        self.assertEqual((datafile.busy(), {path: self.get(path)[0] for path in list(asked)[1:]}), ([], dict.fromkeys(list(asked)[1:], 503)))
        self.passes(app)
        for path, whole in asked.items():
            code, body = self.get(path)
            self.assertEqual((path, code, bool(whole(json.loads(body)))), (path, 200, True))

    @WINDOWS
    def test_the_language_of_the_page(self):
        """Перевод занят: страница не открывается на чужом языке, а ждёт своего."""
        folder = self.root / 'lang'
        shutil.copytree(i18n.LANG_DIR, folder)
        with mock.patch.object(i18n, 'LANG_DIR', folder), mock.patch.object(i18n, '_tables', {}):
            self.serve(self.run_program())
            i18n._tables.clear()
            with held(folder / 'de.json'):
                self.assertEqual(self.get('/api/lang?lang=de')[0], 503)
                self.clock.go(datafile.LONG)
                self.assertEqual(self.get('/api/lang?lang=de')[0], 200)         # не дождались — на том языке, что есть
            self.clock.go(datafile.PAUSE)
            code, body = self.get('/api/lang?lang=de')
            self.assertEqual((code, json.loads(body)['lang']), (200, 'de'))

    @WINDOWS
    def test_the_page_itself(self):
        """Окно программы открывает страницу один раз: её файл держат доли секунды — она дождётся его."""
        folder = self.root / 'pages'
        folder.mkdir()
        for name in ('index.html', 'pick.html'):
            shutil.copyfile(server.HERE / 'static' / name, folder / name)
        want = server.page_body('index.html', folder)
        for name in ('index.html', 'pick.html'):
            with self.subTest(name), self.held_for(folder / name):
                self.assertEqual(server.page_body('index.html', folder), want)

    def test_both_pages_know_the_answer(self):
        """Обе страницы ждут данные одним и тем же кодом."""
        pages = [(server.HERE / 'static' / n).read_text(encoding='utf-8') for n in ('index.html', 'admin.html')]
        for start, end in (('// Данные', '\nconst askData'), ('const askData', ', 2000)); });\n'), ('async function loadLang', '\n}\n')):
            parts = [p[p.index(start):p.index(end, p.index(start)) + len(end)] for p in pages if start in p]
            with self.subTest(start):
                if parts:
                    self.assertEqual(parts, [parts[0]] * 2)
        for page in pages:
            self.assertEqual(page.count('r.status === 503'), 2)

    def test_a_page_that_left(self):
        """Страница закрыла соединение посреди ответа — её закрыли, ролик больше не нужен: журнал молчит. Ошибка самой программы — в нём, как и была."""
        app = self.run_program()
        httpd, gone, over = self.serve(app), threading.Event(), threading.Event()
        app.tree_path = self.root / 'tree.json'
        app.tree_path.write_bytes(b' ' * 30_000_000)
        real, handle = app.geo_file, httpd.handle_error

        def slow(path, lang):
            gone.wait(30)
            return real(path, lang)

        def seen(*args):
            handle(*args)
            over.set()
        app.geo_file, httpd.handle_error, said = slow, seen, io.StringIO()
        with contextlib.redirect_stderr(said):
            with socket.create_connection(('127.0.0.1', self.port)) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('hh', 1, 0))      # закрыть сразу, не дожидаясь ответа
                s.sendall(('GET /tree.json?lang=en HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n' % self.port).encode('ascii'))
            gone.set()
            self.assertTrue(over.wait(30))
        self.assertEqual(said.getvalue(), '')
        app.geo_file = mock.Mock(side_effect=KeyError('zz'))
        over.clear()
        with contextlib.redirect_stderr(said), self.assertRaises(Exception):
            self.get('/tree.json?lang=en')
        self.assertTrue(over.wait(30))
        self.assertIn("KeyError: 'zz'", said.getvalue())


class DesktopTest(Busy):
    @WINDOWS
    def test_the_first_plan(self):
        """Первый запуск сразу после установки: файл, из которого делается первый план, держит антивирус. Его ждут — без плана «Игре» нечего показать."""
        path = self.put(planlib.TEMPLATE, (server.ROOT / 'knowledge' / planlib.TEMPLATE).read_bytes())
        with self.held_for(path, 3):
            self.assertEqual(test_desktop.desktop.seed_plans(self.dir / 'data', self.dir / 'none', path, 'en'), ['new-plan'])

    def test_the_update_is_urgent_by_the_data_of_now(self):
        """Игра новее программы — обновление ищут чаще (update.Updater.urgent). Версия данных — какая сейчас: каталог могли прочитать и после запуска."""
        urgent = test_desktop.ProgramTest('run_program').run_program()[1]['urgent']
        app = next(c.cell_contents for c in urgent.__closure__ if hasattr(c.cell_contents, 'base_catalog'))
        app.game_tag, app.base_catalog = '1.0.2', None
        was = urgent()
        app.base_catalog = {'version': '1.0.1.2.2-early'}
        self.assertEqual((was, urgent()), (False, True))


class BrowserTest(pages.Pages):
    """Обе страницы в настоящем браузере: на «занято» (503) они сами спрашивают ещё раз, и данные встают без перезагрузки."""
    STAT = 'base_maximum_life'

    @classmethod
    def plan(cls):
        """В плане — настоящая реплика игры: её слова редактор покажет, когда получит список реплик."""
        route, build, groups = super().plan()
        next(g for g in route['goals'] if g['id'] == 'boss-own')['heard'] = LINE
        return route, build, groups

    def until(self, what, want):
        end = time.time() + 60
        while (got := what()) != want:
            if time.time() > end:
                self.fail('страница не дождалась: %r вместо %r' % (got, want))
            self.tab.pump(0.05)

    def test_the_answer_comes_later(self):
        self.door.close()
        handler, asked, busy, url = self.httpd.RequestHandlerClass, [], (), 'http://127.0.0.1:%d' % self.port
        real, trees = handler.do_GET, ('/tree.json', '/ascendancy.json', '/atlas.json')

        def do_GET(this):
            path = this.path.partition('?')[0]
            asked.append(path)
            return this._send(503, 'busy', 'text/plain; charset=utf-8') if path in busy and asked.count(path) == 1 else real(this)

        def words(name, key):
            with urllib.request.urlopen('%s/api/%s?lang=de' % (url, name), timeout=60) as r:
                return json.load(r)[key]
        said = [words('speech', LINE), words('stats', self.STAT)]
        self.tab.call('Page.navigate', url=url + '/api/settings')
        self.until(lambda: self.tab.js('location.pathname'), '/api/settings')
        self.tab.js("localStorage.setItem('lang', 'de')")
        self.addCleanup(self.tab.js, 'localStorage.clear()')
        with mock.patch.object(handler, 'do_GET', do_GET):
            for page, busy, presses, shown, want in (
                    ('/', ('/api/lang', *trees), (), "!!document.querySelector('.mbox svg')", True),
                    ('/admin#tree', ('/api/lang', '/api/build', *trees), (), "!!document.querySelector('#tmap .mbox svg')", True),
                    # списки свойств и реплик страница берёт, когда открыли поля своей цели шага
                    ('/admin#route', ('/api/stats', '/api/speech'),
                     ('[data-rmore="clearfell"]', '[data-more="boss-own"]', '[data-more="reward-own"]'),
                     "[...document.querySelectorAll('.says .w')].map(e => e.textContent)", said)):
                with self.subTest(page):
                    asked.clear()
                    self.tab.call('Page.navigate', url=url + page)
                    for sel in presses:
                        self.until(lambda: self.tab.js("(e => !!e && (e.click(), 1))(document.querySelector('%s'))" % sel), 1)
                    self.until(lambda: {path: asked.count(path) for path in busy}, dict.fromkeys(busy, 2))
                    self.until(lambda: self.tab.js('[document.documentElement.lang, %s]' % shown), ['de', want])


if __name__ == '__main__':
    unittest.main()
