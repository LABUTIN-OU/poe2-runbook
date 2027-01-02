# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки страниц (hostile_pages.py, lang_pages.py, edit_pages.py) читают вид, когда он нарисован: пока ответ программы не
пришёл, на странице заглушка («Подключаюсь…», «Загрузка…», пустое окно), и «чисто» о ней — ложное спокойствие. Как и о виде, с
которого проверка ушла, не раскрыв его, или который она не открывает вовсе, и о чужой программе на занятом порту.

Страницы и сервер настоящие, Chrome без окна; ответы программы стоят за дверью (Door), и открывает её сам тест. Времени
в условиях нет: занятая машина тест не роняет.

Запуск: python -m unittest planner.test_page_ready
"""
import ast
import contextlib
import copy
import functools
import io
import itertools
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import about  # noqa: E402
import anoint  # noqa: E402
import buildplan  # noqa: E402
import clip  # noqa: E402
import core  # noqa: E402
import craftdesk  # noqa: E402
import edit_pages as ep  # noqa: E402
import flaskplaces  # noqa: E402
import gamedata  # noqa: E402
import hostile  # noqa: E402
import hostile_pages as hp  # noqa: E402
import i18n  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import itemtext  # noqa: E402
import jewels  # noqa: E402
import lagwatch  # noqa: E402
import landmarks  # noqa: E402
import lang_pages as lp  # noqa: E402
import plancat  # noqa: E402
import planguard  # noqa: E402
import planlib  # noqa: E402
import server  # noqa: E402
import treeplan  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / 'catalog' / 'data'
# виды обеих проверок: у hostile_pages — все, у lang_pages — по одному каждого рода (вкладка — та, что прошла пустой)
VIEWS = [(hp,) + v for v in hp.VIEWS] + [(lp,) + v[:3] for v in {
    v[2]: v for v in reversed(lp.VIEWS) if v[2] != 'admin' or v[0] == 'admin#other'}.values()]
KINDS = list({(v[0], v[3]): v for v in VIEWS}.values())
# откуда страница берёт то, что показывает: «Разбор» и редактор — запросом, остальные — потоком событий
DATA = {'/review': '/api/review', '/admin': '/api/build'}
# вместо долгих сборов проверок: текст, который видит игрок, сколько карт нарисовано, какие условия открыты
SEEN = "({text: document.body.innerText, maps: document.querySelectorAll('.mbox svg').length, about: window.__about})"
STUB = r'Подключаюсь|Загрузка|загружаю'


def data(url):
    """Запрос, без ответа на который странице по адресу url показать нечего."""
    return DATA.get(re.split('[?#]', url)[0], '/api/events')


class Door:
    """Дверь перед ответами программы: запрос к пути из shut ждёт за ней, пока её не откроют (или hold секунд); запрос
    к пути из lost ({путь: сколько раз}) ответа не получит — соединение закроется; запрос к пути из on ({путь: дело})
    сделает это дело."""

    def __init__(self):
        self.close()

    def close(self, *shut, hold=60, lost=None, on=None):
        self.shut, self.hold, self.lost, self.on = set(shut), hold, dict(lost or {}), dict(on or {})
        self.came, self.opened = threading.Event(), threading.Event()

    def guard(self, base):
        door = self

        class Guarded(base):
            def do_GET(self):
                path, opened, hold = self.path.partition('?')[0], door.opened, door.hold
                if path in door.on:
                    door.on[path]()
                if door.lost.get(path, 0) > 0:
                    door.lost[path] -= 1
                    return
                if path in door.shut:
                    door.came.set()
                    opened.wait(hold)
                super().do_GET()
        return Guarded


class Tab(hp.DevTools):
    """Вкладка проверки: пауз не отсиживает, а дверь открывает (opens) на пятом вопросе к странице с тех пор, как та
    пришла к двери. Проверка, которой хватило заглушки, к пятому вопросу её уже собрала."""
    door, opens, asked = None, True, 0

    def js(self, expr, timeout=60):
        if self.door.came.is_set():
            self.asked += 1
            if self.opens and self.asked == 5:
                self.door.opened.set()
        return super().js(expr, timeout)

    def pump(self, seconds):
        super().pump(min(seconds, 0.05))


class Pages(unittest.TestCase):
    """Пробная папка проверки с маленьким планом, сервер программы за дверью и вкладка Chrome — одни на все тесты."""

    @classmethod
    def plan(cls):
        """План пробной папки: (маршрут, билд, группы)."""
        route, build, groups = hostile.base()
        for g in build['goals']:
            g.pop('node', None)                     # узел дерева не ждёт цели: окну дерева есть что показать
        atlas = build['atlas']['phases']
        atlas[0]['nodes'] += [{'id': 'WhiteEssencesSmall', 'name': 'Сущность'}, {'id': 'AtlasRitualSmall1', 'name': 'Ритуал'}]     # два дерева
        atlas.append(dict(atlas[0], id='a2', name='Второй атлас'))
        build['slots'].append({'id': 'body', 'name': 'Нательный доспех', 'classes': ['Body Armours']})
        wand = next(g for g in build['goals'] if g['id'] == 'wand')
        build['goals'].append(dict(wand, id='plate', slot='body', title='Полные латы (Full Plate)'))
        # этапы нового вида: у каждого всё своё, списки статов — группами
        first = build['stages'][0]
        for x in build['stages']:
            x.update({k: x.get(k, first[k]) for k in ('tree', 'atlas', 'kind')}, stats={'order': x.get('stats', [])})
        own = ['life', 'armour', 'evasion', 'es', 'mana', 'str', 'dex', 'int', 'res_fire', 'res_cold', 'res_lightning', 'res_chaos']
        first['slotStats'] = {'body': {'order': own}}
        build['seek'] = [{'slot': 'body', 'stats': own[:-1]}, {'slot': 'body', 'from': 'trial', 'stats': ['life']}, {'slot': 'hero', 'stats': ['es', 'own_stat']}]
        return route, build, groups

    @classmethod
    def setUpClass(cls):
        if not any(Path(c).is_file() for c in hp.CHROMES):
            raise unittest.SkipTest('нет Chrome или Edge')
        if not (CATALOG / 'current.txt').is_file():
            raise unittest.SkipTest('каталог данных игры не собран')
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        out = cls.out = Path(tmp.name)
        pid = hp.prepare(out, *cls.plan())
        # герой стоит на шаге плана и дальше не ушёл: есть что показать и списку шага
        log = out / 'logs' / 'Client.txt'
        text = log.read_text(encoding='utf-8')
        log.write_text(text[:text.rindex('\n', 0, text.rindex('"G1_3"')) + 1], encoding='utf-8')
        app = cls.app = server.App(log, out / 'plans' / pid / planlib.MANIFEST, out / 'runs', out / 'OnlineFilters',
                                   out / 'archive', out / 'config.ini', plans_dir=out / 'plans')
        app.settings_path = out / 'settings.json'
        app.plancat.fetch = plancat.offline         # как сервер проверок (--offline): наружу ничего не уходит
        app.warm = True                             # как в программе (main): строки «под крафт» досчитает прогрев
        with app.cond:
            app.load_plan()
            app.load_know()
            app.load_config()
            app.poll_log(initial=True)
            app.use_plan(app.plan_of(app.run.id))
            app.attach_run()
        # «буфер обмена» проверок — файл; когда программа в него заглянет, решает тест (Door: on)
        cls.watcher = clip.Watcher(clip.FileClipboard(out / 'clip.txt'), app.take_copy)
        cls.door = Door()
        httpd = cls.httpd = server.PageServer(('127.0.0.1', 0), server.make_handler(app, 0))
        cls.port = httpd.server_address[1]
        httpd.RequestHandlerClass = cls.door.guard(server.make_handler(app, cls.port))
        httpd.handle_error = lambda *a: None        # страница ушла, не дождавшись ответа за дверью, — так и задумано
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        cls.addClassCleanup(httpd.server_close)
        cls.addClassCleanup(httpd.shutdown)
        try:
            chrome, ws = hp.start_chrome(out)
        except SystemExit as e:
            raise RuntimeError(e)                   # выход из программы оборвал бы весь прогон тестов
        cls.addClassCleanup(chrome.kill)
        cls.tab = Tab(ws)
        cls.addClassCleanup(cls.quit, chrome)
        cls.tab.door = cls.door
        hp.set_page(cls.tab)

    @classmethod
    def quit(cls, chrome):
        """Chrome закрывается своей командой: оборванный, он на занятой машине закрывается дольше минуты."""
        with contextlib.suppress(OSError):
            cls.tab.call('Browser.close')
        with contextlib.suppress(subprocess.TimeoutExpired):
            chrome.wait(60)

    def setUp(self):
        self.addCleanup(lambda: self.door.opened.set())     # кто остался за дверью, тест не держит
        self.copy()

    def copy(self, level=41, name='Колючий'):
        """Игрок скопировал предмет (уровня level); минута копии не выйдет, как бы долго тест ни шёл."""
        with self.app.cond:
            self.app.take_copy(hp.ITEM.format(n=level).replace('Колючий', name))
            self.app.copy_until = time.time() + 3600

    def look(self, mod, name, url, kind, wait=60, opens=True, actions='(async () => true)', item=None, collect=SEEN):
        """Вид глазами проверки mod -> (что она собрала, чего вид не дождался). wait — сколько ей ждать, opens —
        откроется ли дверь."""
        self.tab.asked, self.tab.opens = 0, opens
        with mock.patch.multiple(hp, create=True, READY_WAIT=wait, ACTIONS_WAIT=wait if wait < 60 else 600), \
                mock.patch.multiple(mod, ACTIONS=actions, COLLECT=collect):
            if mod is hp:
                res = hp.visit(self.tab, self.port, name, url, kind, item, self.out)
                return res, hp.judge(res, True)[-1]
            res = lp.visit(self.tab, self.port, url, kind, *([] if item is None else [item, self.out]))
            return res, '' if res['ready'] else res['late'] or 'не готов'


class ReadyTest(Pages):
    """Вид читается, когда он нарисован и раскрыт."""

    def test_view_is_read_when_drawn(self):
        """Ответ программы пришёл поздно: проверка дождалась его и прочитала вид, а не заглушку."""
        self.addCleanup(setattr, self.app, 'way', None)
        self.app.take_copy(itemtext.Client(self.app.catalog, 'ru').stone(4, 'MapMonsterDamageAsFire'))
        self.app.way['at'] += 3600          # окно путевого камня закрывается само, а его очередь — не первая
        for mod, name, url, kind in VIEWS:
            with self.subTest(mod.__name__, view=name):
                self.door.close(data(url))
                res, late = self.look(mod, name, url, kind)
                self.assertTrue(self.door.came.is_set(), 'страница берёт своё не из %s: поправьте DATA' % data(url))
                self.assertFalse(late)
                self.assertTrue(res['text'].strip())
                self.assertNotRegex(res['text'], STUB)

    def test_view_without_data_is_not_ready(self):
        """Ответа программы нет — вид не готов, что бы ни стояло на его месте: заглушка или пустое окно."""
        for mod, name, url, kind in KINDS:
            with self.subTest(mod.__name__, view=name):
                self.door.close(data(url))
                self.assertTrue(self.look(mod, name, url, kind, wait=0.3, opens=False)[1])

    def test_state_without_a_page_is_not_ready(self):
        """Состояние программы пришло, а страница по нему не нарисовалась: заглушка или пусто. Проверка говорит, чего на ней нет."""
        self.door.close()
        with mock.patch.object(self.app, 'view_json', lambda lang: '{}'):
            for mod, name, url, kind in ((hp, 'play', '/', 'play'), (hp, 'menu', '/', 'menu'), (lp, 'play:worn', '/', 'tiles'),
                                         (hp, 'ov=answer', '/?ov=answer', 'answer'), (lp, 'ov=way', '/?ov=way', 'way'),
                                         (lp, 'play:skills', '/', 'skills')):
                with self.subTest(kind):
                    self.assertIn('нет #', self.look(mod, name, url, kind, wait=1)[1])

    def test_late_part_is_waited_for(self):
        """Главное нарисовано, а часть вида ещё в пути — карта дерева, строки узлов: читать рано."""
        for mod in (hp, lp):
            self.door.close('/tree.json')
            res, late = self.look(mod, 'play', '/', 'play')
            self.assertFalse(late)
            self.assertTrue(res['maps'], mod.__name__)
        tree = (hp, 'ov=tree', '/?ov=tree', 'tree')
        self.door.close()
        whole = self.look(*tree)[0]['text']
        self.door.close('/treestats.ru.json')
        self.assertEqual(self.look(*tree)[0]['text'], whole)

    def test_lost_answer(self):
        """Ответ до страницы не дошёл: его спрашивают ещё; не дошёл и так — вид неполный и не готов."""
        self.door.close(lost={'/tree.json': 1})
        res, late = self.look(hp, 'play', '/', 'play')
        self.assertFalse(late)
        self.assertTrue(res['maps'])
        self.door.close(lost={'/atlas.json': 99})
        self.assertTrue(self.look(hp, 'play', '/', 'play', wait=4)[1])
        # «Разбор» переспрашивает сам, и ответ приходит: вид готов
        self.door.close(lost={'/api/review': 4})
        self.assertFalse(self.look(hp, 'review', '/review', 'review')[1])

    def test_answer_to_the_last_click_is_read(self):
        """Последнее нажатие спросило программу: вид читается с ответом на него."""
        click = "(async () => { fetch('/api/about').then(r => r.text()).then(() => document.body.append('ОТВЕТ')); })"
        for mod in (hp, lp):
            self.door.close('/api/about')
            res, late = self.look(mod, 'review', '/review', 'review', actions=click)
            self.assertFalse(late)
            self.assertIn('ОТВЕТ', res['text'], mod.__name__)

    def test_next_click_waits_for_the_answer(self):
        """Кнопки условий появляются с ответом на «О программе»: пришёл он поздно — условия всё равно раскрыты."""
        self.door.close('/api/about', hold=1.5)
        res, late = self.look(hp, 'review', '/review', 'review', opens=False, actions=hp.ACTIONS)
        self.assertFalse(late)
        self.assertEqual(res['about'], [n for n in about.LEGAL if len(about.legal_text(n) or '') > 200])

    def test_every_view_starts_with_clean_memory(self):
        """Страница помнит раскрытую плитку: каждый вид начинается с закрытыми, иначе щелчок закрыл бы её непрочитанной."""
        self.door.close()
        opened = []
        for actions in (lp.ACTIONS, '(async () => true)'):
            self.assertFalse(self.look(lp, 'play', '/', 'play', actions=actions)[1])
            opened.append(self.tab.js("document.querySelectorAll('[data-shut]').length > 0"))
        self.assertEqual(opened, [True, False])

    def test_every_tile_is_opened(self):
        """Раскрыта каждая плитка вещи и умения. Нажатие перерисовывает страницу, и плитки, которые стояли на ней до него,
        сняты: список, взятый один раз, раскрыл бы только первую."""
        note = """(async kind => {
          const set = Storage.prototype.setItem;
          window.__opened = [];
          Storage.prototype.setItem = function (k, v) { if (/^open/.test(k)) window.__opened.push(v); return set.call(this, k, v); };
          await (%s)(kind);
        })"""
        self.door.close()
        for mod in (hp, lp):
            self.assertFalse(self.look(mod, 'play', '/', 'play', actions=note % mod.ACTIONS.strip())[1])
            tiles, opened = self.tab.js("""[Array.from(document.querySelectorAll('#app [data-open], #app [data-skill]'),
              x => x.dataset.open || x.dataset.skill), window.__opened]""")
            self.assertGreater(len(set(tiles)), 10)
            self.assertEqual(sorted(set(tiles) - set(opened)), [], mod.__name__)

    @staticmethod
    def presses(mod):
        """Нажатия проверки mod без шапки: она на всех видах одна, а раскрывается долго."""
        return re.sub(r'await header\([^)]*\);', ';', mod.ACTIONS.strip())

    def test_every_tab_is_unfolded_before_it_is_left(self):
        """Вкладка редактора раскрыта вся, пока проверка на ней: нажата каждая кнопка, которая только показывает (VIEW_ONLY
        страницы), — карточки, каждая версия каждого дерева. Уводят со вкладки последние нажатия проверки
        враждебными планами, а проверка языка с неё не уходит. Правка вкладки — в EditTest: она добавляет новые карточки."""
        page = (hp.HERE / 'static' / 'admin.html').read_text(encoding='utf-8')
        note = """(async kind => {
          const own = document.querySelector('#hbar .tabs .on').dataset.tab, met = new Set(), pressed = new Set();
          %s
          const names = b => b.getAttributeNames().filter(a => VIEW_ONLY.includes('[' + a + ']')).map(a => a + '=' + b.getAttribute(a));
          const here = () => document.querySelector('#hbar .tabs .on').dataset.tab === own;
          const look = () => { if (here()) for (const b of document.querySelectorAll(VIEW_ONLY)) names(b).forEach(x => met.add(x)); };
          document.addEventListener('click', e => {
            const b = here() && e.target.closest(VIEW_ONLY);
            if (b) names(b).forEach(x => pressed.add(x));
          }, true);
          new MutationObserver(look).observe(document, {childList: true, subtree: true});
          look();
          await (%%s)(kind);
          window.__buttons = [[...met], [...pressed], document.querySelector('#hbar .tabs .on').dataset.tab];
        })""" % re.search('const VIEW_ONLY = .*?;', page, re.S)[0]
        away = ('data-treeopen', 'data-goto', 'data-gostep', 'data-gostage')
        self.door.close()
        for mod in (hp, lp):
            for tab in hp.TABS:
                with self.subTest(mod.__name__, tab=tab):
                    self.assertFalse(self.look(mod, 'admin#' + tab, '/admin#' + tab, 'admin', actions=note % self.presses(mod))[1])
                    met, pressed, last = self.tab.js('window.__buttons')
                    left = [x for x in pressed if x.startswith(away)]
                    # окно «Новый план» проверка языка открывает из шапки
                    self.assertEqual(sorted(x for x in set(met) - set(pressed) if not x.startswith(away)),
                                     ['data-plancopy='] if (mod, tab) == (lp, 'build') else [])
                    if tab == 'tree':
                        self.assertGreater(len([x for x in pressed if x.startswith('data-tver')]), 4)
                    if tab == 'items':
                        self.assertLessEqual({'data-smore=hero', 'data-smore=body'}, set(pressed))
                    if tab == 'stages':
                        self.assertTrue([x for x in met if x.startswith('data-treeopen')])
                        self.assertEqual(bool(left), mod is hp)
                    if mod is lp:
                        self.assertEqual((left, last), ([], tab))

    def test_view_left_too_early(self):
        """Нажатие увело с вкладки раньше, чем на ней раскрыто всё: вид не готов, а не «чисто»."""
        page = """(async kind => {
          document.addEventListener('click', e => { if (e.target.closest('[data-smore]')) document.querySelector('[data-tab="tree"]').click(); });
          await (%s)(kind);
        })"""
        self.door.close()
        for mod in (hp, lp):
            res, late = self.look(mod, 'admin#items', '/admin#items', 'admin', actions=page % self.presses(mod))
            self.assertTrue(late, mod.__name__)
            self.assertRegex(res['late'], 'со вкладки items увело нажатие data-smore')

    def test_words_between_presses_are_read(self):
        """Проверка языка: нажатие убрало со страницы то, что на ней стояло, — прочитано и оно."""
        page = """(async kind => {
          const box = document.createElement('div'), words = ['Первое', 'Второе', 'Третье'];
          const draw = n => { box.innerHTML = words[n] ? `<button data-rvo="${n}" title="Подсказка ${n}">${words[n]}</button>` : 'Конец'; };
          box.addEventListener('click', e => { e.stopPropagation(); draw(+e.target.dataset.rvo + 1); });
          draw(0);
          const early = document.createElement('p');
          early.textContent = 'До нажатий';
          document.addEventListener('click', () => early.remove(), true);
          document.body.prepend(early, box);
          await (%s)(kind);
        })""" % lp.ACTIONS.strip()
        self.door.close()
        res, late = self.look(lp, 'review', '/review', 'review', actions=page, collect=lp.COLLECT)
        self.assertFalse(late)
        self.assertNotIn('Второе', res['text'])
        # подсказка на тексте читается вместе с ним: «текст, табуляция, подсказка»
        lines = {('attrs' if where == 'tips' else where, line.rpartition('\t')[2]) for where, line, *_ in lp.chunks(res)}
        for where, line in [('text', x) for x in ('До нажатий', 'Первое', 'Второе', 'Третье', 'Конец')] + [('attrs', 'Подсказка %d' % n) for n in range(3)]:
            self.assertIn((where, line), lines)
        self.assertIn('Второе', [f['word'] for f in lp.wrong_words(res, 'en', {})])

    def test_words_of_neighbours_are_apart(self):
        """«Шаг» и «Серый лес» — соседние элементы, и стоят они вплотную: прочитаны врозь, и в подсказке. Слово, которое страница сама
        разбила пробелом, знаком или новой строкой, — как было, поле и подпись на карте тоже. Спрятанное между ними не в счёт, а страница
        после чтения — прежняя."""
        page = """(async kind => {
          document.body.insertAdjacentHTML('afterbegin', `<div id="qz"><p><b>skill</b><i hidden>!</i><span>Viper's Bite</span><i>14</i><u>late</u></p>
            <p><b>Two</b> <span>words</span></p><p><b>(Qz)</b><span>Tail</span></p><p title="Tip"><b>One</b><i>Two</i></p>
            <button><b>Go</b><i>On</i></button><textarea>Field</textarea></div>
            <svg><g class="mn"><title>Node</title></g><text class="mlab">Lab</text><text class="mlab">Tag</text></svg>`);
          const was = document.querySelector('#qz').innerHTML;
          await (%s)(kind);
          if (document.querySelector('#qz').innerHTML !== was) throw new Error('страница после чтения другая');
        })""" % lp.ACTIONS.strip()
        self.door.close()
        res, late = self.look(lp, 'review', '/review', 'review', actions=page, collect=lp.COLLECT)
        self.assertFalse(late)
        rows = {(where, line) for where, line, _ in lp.chunks(res)}
        for row in (('text', "skill · Viper's Bite · 14 · late"), ('text', 'Two words'), ('text', '(Qz)Tail'), ('text', 'One · Two'), ('text', 'Go · On'),
                    ('tips', 'One · Two\tTip'), ('fields', 'Field'), ('nodes', 'Node'), ('nodes', 'Lab'), ('nodes', 'Tag')):
            self.assertIn(row, rows)
        self.assertEqual({f['word'] for f in lp.wrong_words(res, 'ru', {"Viper's Bite": 'Укус гадюки'})}, {"Viper's Bite"})

    def test_text_is_read_as_the_page_wrote_it(self):
        """Прописными заголовок сделало оформление: прочитан он так, как записан. Ячейки ряда — каждая своей строкой, хотя пробела между ними
        страница не рисует. Английское второй строкой плитки — в скобках, что бы ни стояло вплотную. Подпись группы списка и заголовок окна —
        тоже слова страницы."""
        page = """(async kind => {
          document.title = 'Window';
          document.body.insertAdjacentHTML('afterbegin', `<div id="qz"><h2>Exalted Orb</h2><div> <b>Keth</b> <i>Act 2</i> </div><p><b>Искра</b><span
            class="ce">Spark</span><i>late</i></p><p><b>Two</b> <i>words</i></p><select><optgroup label="Group"><option>1</option></optgroup></select></div>`);
          document.querySelector('#qz h2').style.textTransform = 'uppercase';
          document.querySelector('#qz div').style.display = 'flex';
          await (%s)(kind);
        })""" % lp.ACTIONS.strip()
        self.door.close()
        res, late = self.look(lp, 'review', '/review', 'review', actions=page, collect=lp.COLLECT)
        self.assertFalse(late)
        rows = {(where, line) for where, line, _ in lp.chunks(res)}
        for row in (('text', 'Exalted Orb'), ('text', 'Keth'), ('text', 'Act 2'), ('text', 'Искра(Spark)late'), ('text', 'Two words'),
                    ('attrs', 'Group'), ('attrs', 'Window')):
            self.assertIn(row, rows)
        names = {'Exalted Orb': 'Сфера возвышения', 'Keth': 'Кет', 'Spark': 'Искра', 'Group': 'Группа', 'Window': 'Окно'}
        self.assertEqual({f['word'] for f in lp.wrong_words(res, 'ru', names)}, set(names) - {'Spark'})

    def test_label_beside_a_name(self):
        """Метка строки списка («уже шаг «…»») стоит к названию вплотную, а прочитаны они врозь: слова на стыке не сливаются в одно."""
        page = """(async kind => {
          document.body.insertAdjacentHTML('afterbegin', '<p><span>Берег реки</span><span class="pk-t">уже шаг</span></p>');
          await (%s)(kind);
        })""" % lp.ACTIONS.strip()
        self.door.close()
        res, late = self.look(lp, 'review', '/review', 'review', actions=page, collect=lp.COLLECT)
        self.assertFalse(late)
        self.assertEqual({line for _, line, *_ in lp.chunks(res) if 'Берег реки' in line and 'уже' in line}, {'Берег реки · уже шаг'})

    def test_name_is_judged_wherever_it_stands(self):
        """Нажатие за нажатием английское название стоит второй строкой под своим местным — это пара, а потом под другим словом или
        просто на следующей строке — это находка."""
        page = """(async kind => {
          const box = document.createElement('div'), over = ['Укус гадюки', '%s'], own = ['pk-d', '%s'];
          const draw = n => { box.innerHTML = over[n] ? `<button data-rvo="${n}">дальше</button><p>${over[n]}</p><p class="${own[n]}">Viper's Bite</p>` : ''; };
          box.addEventListener('click', e => { e.stopPropagation(); draw(+e.target.dataset.rvo + 1); });
          draw(0);
          document.body.prepend(box);
          await (%s)(kind);
        })"""
        self.door.close()
        for second in (('Укус гадюки', 'pk-d'), ('Покров', 'pk-d'), ('Укус гадюки', '')):
            res, late = self.look(lp, 'review', '/review', 'review', actions=page % (*second, lp.ACTIONS.strip()), collect=lp.COLLECT)
            self.assertFalse(late)
            found = [f['word'] for f in lp.wrong_words(res, 'ru', {"Viper's Bite": 'Укус гадюки'})]
            self.assertEqual(found, [] if second == ('Укус гадюки', 'pk-d') else ["Viper's Bite"], second)

    def test_every_second_line_is_marked(self):
        """Вторая строка под местным названием — у строки списка, у карточки узла, у камня умения в окне F2; название в карточке узла
        сверяют с названием этого узла, как подпись на карте."""
        page = """(async kind => {
          document.body.insertAdjacentHTML('afterbegin', `<p class="pk-n">Имя</p><p class="pk-d" title="Tip">Pick</p><p class="iv-n">Имя</p>
            <p class="iv-s" title="Tip">Gem</p><p class="iv-s">Line</p><div id="minfo"><b>Decay</b><p class="mk">Node</p></div>`);
          await (%s)(kind);
        })""" % lp.ACTIONS.strip()
        self.door.close()
        res, late = self.look(lp, 'review', '/review', 'review', actions=page, collect=lp.COLLECT)
        self.assertFalse(late)
        rows = set(lp.chunks(res))
        for row in (('text', 'Pick', 'Имя'), ('text', 'Gem', lp.GEM + 'Имя'), ('text', 'Line', ''), ('nodes', 'Decay', ''), ('text', 'Node', 'Decay'),
                    ('tips', 'Pick\tTip', ''), ('tips', 'Gem\tTip', '')):
            self.assertIn(row, rows)

    def test_server_is_its_own(self):
        """Порт занят — проверка не идёт: Windows пустила бы на него второй сервер, а отвечал бы первый. Занял его чужой уже
        после — свой сервер узнают по логу игры."""
        self.door.close()
        with mock.patch.object(hp.subprocess, 'Popen') as start, contextlib.redirect_stderr(io.StringIO()):
            start.return_value.poll.return_value = None
            with self.assertRaises(SystemExit) as stop:
                hp.start_server(hp.HERE, self.out, self.port, ROOT)
            self.assertEqual(stop.exception.code, 2)
            start.assert_not_called()
            with mock.patch.object(hp, 'answers', return_value=False):
                self.assertIs(hp.start_server(hp.HERE, self.out, self.port, ROOT), start.return_value)
                start.return_value.kill.assert_not_called()
                other = self.out / 'other'
                other.mkdir()
                with self.assertRaises(SystemExit) as stop:
                    hp.start_server(hp.HERE, other, self.port, ROOT)
            self.assertEqual(stop.exception.code, 2)
            start.return_value.kill.assert_called_once_with()

    def test_equal_buttons_are_pressed_once_each(self):
        """Кнопки с одной и той же подписью различает место: нажата каждая и ни одна дважды."""
        page = """(async kind => {
          const box = document.createElement('div'), draw = () => { box.innerHTML = '<button data-tmap>ещё</button>'.repeat(3); };
          window.__pressed = [];
          box.addEventListener('click', e => { window.__pressed.push(Array.from(box.children).indexOf(e.target)); e.stopPropagation(); draw(); });
          draw();
          document.body.prepend(box);
          await (%s)(kind);
        })""" % hp.ACTIONS.strip()
        self.door.close()
        self.assertFalse(self.look(hp, 'admin#other', '/admin#other', 'admin', actions=page)[1])
        self.assertEqual(self.tab.js('window.__pressed'), [0, 1, 2])

    def test_page_is_still_while_clicked(self):
        """Нажатия начинаются, когда страница дорисовала всё, и посреди них сама она не перерисовывается — ни по своим
        часам, ни от нового состояния: то, что ещё не нажато, осталось бы без щелчка. Новое состояние она показывает
        после них."""
        click = """(async () => {
          const foot = document.querySelector('#app > .foot'), whole = document.body.innerText.includes('ДОРИСОВАНО');
          let ticks = 0;
          setInterval(() => ticks++, 10);
          await fetch('/api/about');
          await window.__calm(1500);
          window.__still = whole && !ticks && foot.isConnected;
        })"""
        draws = "setTimeout(() => document.body.append('ДОРИСОВАНО'), 300)"
        self.door.close(on={'/api/about': lambda: self.copy(name='Новый')})
        with mock.patch.object(self.tab, 'pump', lambda sec: sec > 1 and self.tab.js(draws)):     # пауза перед нажатиями
            res, late = self.look(hp, 'play', '/', 'play', actions=click)
        self.assertFalse(late)
        self.assertTrue(self.tab.js('window.__still'))
        self.assertIn('Новый спаситель', res['text'])

    def test_missing_tab(self):
        """Вкладки с таким именем у редактора нет, и он открыл другую: прочитан не тот вид."""
        self.door.close()
        self.assertTrue(self.look(hp, 'admin#нет', '/admin#nope', 'admin', wait=2)[1])

    def test_page_does_not_open(self):
        """Программа остановилась: страница не открылась, и ждать её незачем."""
        with socket.create_server(('127.0.0.1', 0)) as s, mock.patch.object(self, 'port', s.getsockname()[1]):
            s.close()
            self.assertIn('не открылась', self.look(hp, 'play', '/', 'play')[0]['late'])

    def test_answer_to_a_copied_item(self):
        """Предмет скопирован: «Игра» и «Крафт» готовы с ответом на него, а не без него и не на «СЧИТАЮ»."""
        play, craft, window = (hp, 'play', '/', 'play'), (hp, 'craft', '/craft', 'craft'), (hp, 'ov=answer', '/?ov=answer', 'answer')
        self.door.close()
        laid = mock.patch.object(hp, 'lay', lambda *a: True, create=True)       # скопированное программа взяла раньше
        laid.start()
        self.addCleanup(laid.stop)
        for view in (play, craft):
            self.assertFalse(self.look(*view, item='')[1], view[1])
        with self.app.cond:
            self.app.view_json('ru')
        self.copy(42)
        with self.app.cond:
            light = self.app.view_light('ru')
        with mock.patch.object(self.app, 'view_json', lambda lang: light):
            self.assertTrue(self.look(*window, wait=2)[1])
        with mock.patch.multiple(self.app, copied=None, desk=None):
            for view in (play, craft):
                self.assertTrue(self.look(*view, wait=2, item='')[1], view[1])

    def test_window_with_nothing_to_show(self):
        """Показывать нечего — окно поверх игры пусто, но прочитано: состояние программы пришло."""
        with self.app.cond:
            state = json.loads(self.app.view_json('ru'))
        with mock.patch.object(self.app, 'view_json', lambda lang: json.dumps(dict(state, step=None, tree=None))):
            for name in ('list', 'tree'):
                self.door.close('/api/events')
                res, late = self.look(hp, 'ov=' + name, '/?ov=' + name, name)
                self.assertEqual((res['text'].strip(), late), ('', ''))
            # у проверки языка герой стоит там, где показать есть что: пустое окно — не прочитанный вид
            self.door.close()
            self.assertTrue(self.look(lp, 'ov=list', '/?ov=list', 'list')[1])

    def test_points_window_has_room_at_the_bottom(self):
        """Окно новых очков дерева: ни карта, ни список узлов не стоят на его нижней рамке."""
        self.door.close()
        gaps = """(() => { const b = document.querySelector('#pts'), end = b.getBoundingClientRect().bottom - parseFloat(getComputedStyle(b).borderBottomWidth);
          return Object.assign(%s, {gaps: [...b.querySelectorAll('.ptl, .ptm')].map(x => Math.round(end - x.getBoundingClientRect().bottom))}); })()""" % SEEN
        res, late = self.look(hp, 'ov=tree', '/?ov=tree', 'tree', collect=gaps)
        self.assertEqual((late, len(res['gaps'])), ('', 2))
        self.assertGreaterEqual(min(res['gaps']), 8)

    # --- места, которые раскрывают нажатия ---
    # Что было на странице, пока шли действия проверки (%s): дополняется после каждой перемены страницы и каждого нажатия.
    NOTE = """(async kind => {
      const seen = window.__saw = {}, all = s => Array.from(document.querySelectorAll(s));
      const add = (k, v) => { const l = seen[k] = seen[k] || []; if (!l.includes(v)) l.push(v); };
      const look = click => { %s };
      new MutationObserver(() => look()).observe(document, {childList: true, subtree: true, attributes: true});
      document.addEventListener('click', e => look(e.target), true);
      look();
      await (%%s)(kind);
    })"""

    def met(self, mod, view, kind, look, **kw):
        """Что look насобирал на виде, пока проверка mod его раскрывала: {название: [значения]}."""
        self.assertFalse(self.look(mod, view, '/' + view.replace('play', ''), kind, actions=self.NOTE % look % self.presses(mod), **kw)[1])
        return self.tab.js('window.__saw')

    def test_every_button_of_the_craft_page(self):
        """«Крафт» с предметом: раскрыты «Возможные свойства», каждая их сторона, на каждой — каждый способ и вид вставок, и
        список «ещё N — слабее»."""
        look = """
          const on = document.querySelector('[data-pm="side"].on'), side = on ? on.dataset.pms : '';
          const name = b => ['pm', 'pms', 'pmm', 'pmk', 'crp'].map(k => b.dataset[k]).filter(Boolean).join(' ');
          const at = b => (/^(mean|kind)$/.test(b.dataset.pm) ? side + ' ' : '') + name(b);
          for (const b of all('[data-pm]:not(:disabled), [data-crp]')) add('met', at(b));
          const b = click && click.closest('[data-pm], [data-crp]');
          if (b) add('pressed', at(b));"""
        more = """(async kind => {
          document.body.insertAdjacentHTML('afterbegin', '<button data-crp="1">ещё 3 — слабее</button>');
          await (%s)(kind);
        })"""
        self.door.close()
        for mod in (hp, lp):
            with mock.patch.object(self, 'presses', lambda m: more % ReadyTest.presses(m)):
                met = self.met(mod, 'craft', 'craft', look)
            self.assertEqual(set(met['met']) - set(met.get('pressed', ())), {'shut'}, mod.__name__)
            for x in ('1', 'open', 'side P', 'side S', 'side K', 'P mean orb', 'S mean bone', 'K kind rune'):
                self.assertIn(x, met['pressed'], mod.__name__)

    def test_every_step_of_the_review(self):
        """«Разбор»: показана каждая часть игры и каждый акт, где герой был. Раскрыта строка каждого шага и показан каждый порядок строк —
        у самого героя, рядом с одним, рядом с двумя и у того, кто погиб: слова у них свои."""
        look = """
          const late = all('[data-rvo="late"]')[0], who = all('.rv-hn').map(x => x.textContent) + ' · ' + (late ? late.firstChild.textContent : '');
          for (const r of all('tr.rv-st')) add(r.matches('.rv-open') ? 'open' : 'shut', who + '|' + r.querySelector('th').textContent);
          for (const b of all('[data-rvo]')) add(b.ariaPressed === 'true' ? 'sorted' : 'sorts', who + '|' + b.dataset.rvo);
          for (const b of all('#rv-part > button')) add(b.ariaPressed === 'true' ? 'on' : 'off', b.firstChild.textContent);
          for (const b of all('#rv-alist button:not(:disabled)')) add('act', b.firstChild.textContent);"""
        split = server.review.split

        def two_acts(*a):
            got = split(*a)
            return dict(got, acts=got['acts'][:1] + [{'k': 'a2', 'n': 'Второй акт', 's': 60}])
        self.door.close()
        self.enterContext(mock.patch.object(server.review, 'split', two_acts))
        for mod in (hp, lp):
            met = self.met(mod, 'review', 'review', look)
            whole = {k: {x.split('|')[0] for x in met[k]} for k in ('open', 'sorted')}
            for k, x in whole.items():
                self.assertIn('Проба · Где отстал от цели', x, (mod.__name__, k))
                self.assertIn('Проба · Где дольше героев', x, (mod.__name__, k))
                self.assertEqual(sorted(w.split(' · ')[0] for w in x), ['Вега', 'Проба', 'Проба', 'Проба'], (mod.__name__, k))
            self.assertEqual(set(met['shut']) - set(met['open']), set(), mod.__name__)
            self.assertEqual({x for x in met['sorts'] if x.split('|')[0] in whole['open']} - set(met['sorted']), set(), mod.__name__)
            self.assertIn('Второй акт', met.get('act', ()), mod.__name__)
            self.assertEqual({'Вся игра', 'Кампания', 'Карты', *met['act']} - set(met['on']), set(), mod.__name__)

    def test_review_that_was_not_counted_is_not_ready(self):
        """Расчёт «Разбора» не удался: на странице слова об этом, а самого разбора нет. Слова исключения — в журнале, строкой, которую проверка
        считает сбоем."""
        self.door.close()
        with mock.patch.object(self.app, 'review_of', side_effect=ValueError('strange log')):
            for mod in (hp, lp):
                with contextlib.redirect_stdout(io.StringIO()) as journal:
                    res, late = self.look(mod, 'review', '/review', 'review', wait=1)
                self.assertIn('нет #app > .rv', late, mod.__name__)
                self.assertRegex(res['text'], 'Разбор не посчитан.*: ошибка программы — подробности в журнале программы')
                self.assertNotIn('strange log', res['text'])
                self.assertTrue([x for x in journal.getvalue().splitlines() if 'ValueError: strange log' in x and hp.RE_FAILED.search(x)])

    def test_windows_under_the_mouse(self):
        """Окна, которые открывает мышь: плитки времени «Игры», график, строки и полосы «Разбора». Открыто каждое, слова его прочитаны."""
        look = """
          const TIPS = '.tt[data-tk], .rv-graph, .rv-all, td.rv-sp, .rv-bar', name = x => x.dataset.tk || x.className;
          for (const x of all(TIPS)) add('has', name(x));
          if (!seen.on) { seen.on = [1]; for (const t of ['pointermove', 'pointerenter']) document.addEventListener(t, e => {
            const x = e.target.closest && e.target.closest(TIPS); if (x) add('over', name(x)); }, true); }
          for (const x of all('#rv-pop, #rv-tip')) if (x.getClientRects().length && x.innerText.trim()) add('words', x.innerText);"""
        self.door.close()
        for mod, view, kind in ((lp, 'play', 'play'), (hp, 'play', 'play'), (lp, 'play', 'tiles'), (hp, 'play', 'tiles'), (lp, 'review', 'review'),
                                (hp, 'review', 'review')):
            with self.subTest(mod.__name__, kind=kind):
                res, late = self.look(mod, view, '/' + view.replace('play', ''), kind, actions=self.NOTE % look % self.presses(mod), collect=mod.COLLECT)
                met = self.tab.js('window.__saw')
                self.assertFalse(late)
                self.assertGreater(len(met['has']), 1)
                self.assertEqual(set(met['has']) - set(met['over']), set())
                self.assertGreater(len(met['words']), 1)
                self.assertTrue(res['met']['#rv-pop' if kind == 'review' else '.tt[data-tk]'])
                if mod is lp:
                    read = {line for _, line, *_ in lp.chunks(res)}
                    self.assertEqual([x for w in met['words'] for x in w.splitlines() if x.strip() and x.strip() not in read], [])

    def on_maps(self):
        """Герой на картах: на «Игре» стоит атлас. После теста он там, где был."""
        with self.app.cond:
            step = json.loads(self.app.view_json('ru'))['step']['id']
            self.app.move_to('maps')
        self.addCleanup(self.app.move_to, step)

    def test_map_menus_are_opened_not_used(self):
        """«Игра»: у карт дерева и атласа открыто меню узла. Выбор в нём пишется в забег: ничего не нажато, и меню за собой закрыто."""
        self.on_maps()
        with self.app.cond:                         # меню дерева — у взятого узла «Характеристика»
            with open(self.app.log_path, 'a', encoding='utf-8') as log:
                log.write(time.strftime('%Y/%m/%d %H:%M:%S') + ' 1 a [INFO Client 1] Successfully allocated passive skill id: '
                          'intelligence11, name: Характеристика\n')
            self.app.poll_log()
        look = """
          for (const m of all('.mmenu')) add('menu', m.closest('.tmap').dataset.kind);
          if (click && click.closest('.mmenu')) add('pressed', click.outerHTML);
          seen.left = all('.mmenu').length;"""
        self.door.close()
        for mod, kind in ((lp, 'play'), (lp, 'tiles'), (hp, 'tiles')):
            met = self.met(mod, 'play', kind, look)
            self.assertEqual(set(met['menu']), {'tree', 'atlas'}, (mod.__name__, kind))
            self.assertEqual((met.get('pressed'), met['left']), (None, 0), (mod.__name__, kind))
            self.assertTrue(self.tab.js('''window.__met['.mmenu']'''))

    def test_search_is_read(self):
        """Поле поиска: весь список, пустой ответ и то, что нашлось, — бой найденной карты, свойства предмета."""
        look = """
          for (const x of all('.pk-list')) if (!x.hidden) for (const y of x.querySelectorAll('.pk-row, .pk-note')) add('row', y.textContent);
          for (const x of all('.bz-res')) add('found', x.textContent);
          for (const x of document.querySelector('#pm-q') ? all('.pm-list') : []) add('asked ' + document.querySelector('#pm-q').value, x.textContent);"""
        self.door.close()
        for mod in (hp, lp):
            self.assertIn('ничего не найдено', self.met(mod, 'craft', 'craft', look).get('asked qzqz', ()), mod.__name__)
        self.on_maps()
        for mod in (hp, lp):
            met = self.met(mod, 'play', 'tiles', look)
            self.assertIn('ничего не нашлось', met['row'], mod.__name__)
            self.assertGreater(len(met['row']), 5, mod.__name__)
            self.assertIn('Босс карты', ' '.join(met['found']), mod.__name__)

    def test_every_skill_is_opened(self):
        """Умения героя: раскрыта карточка каждого, а у того, что дал жезл, — список камней поддержки: весь, по букве и пустой. Ни один камень
        не вставлен."""
        self.door.close(on={'/api/view': self.watcher.poll})
        self.assertTrue(hp.put_on(self.port, self.out, itemtext.Client(self.app.catalog, 'ru').item('Attuned Wand', 'normal')))
        look = """
          for (const b of all('#app [data-skill]')) add(b.matches('[aria-expanded="true"]') ? 'open' : 'met', b.dataset.skill);
          for (const x of all('[data-sockq]')) add('asked ' + x.value, document.querySelector('.isk-l').textContent);
          if (click && click.closest('[data-sockpick], [data-sock]')) add('done', click.textContent);"""
        met = self.met(lp, 'play', 'skills', look)
        self.assertEqual(set(met['met']) - set(met['open']), set())
        self.assertGreater(len(set(met['open'])), 1)
        self.assertEqual(met.get('asked qzqz'), ['такого камня нет'])
        self.assertGreater(len(met['asked a'][-1]), 40)
        self.assertGreater(len(met['asked '][-1]), 40)
        self.assertEqual(self.tab.js("document.querySelector('[data-sockq]').value"), '')       # напоследок список снова весь
        self.assertNotIn('done', met)
        self.assertEqual(self.tab.js("['[data-off]', '[data-sock]'].map(x => window.__met[x])"), [False, False])      # снимать и вынимать нечего

    def test_every_atlas_tree_is_shown(self):
        """«Игра» на картах: атлас — несколько деревьев, и показано каждое."""
        self.on_maps()
        look = "for (const b of all('.tlab[data-atree]')) add(b.matches('.on') ? 'on' : 'off', b.textContent);"
        self.door.close()
        for mod, kind in ((hp, 'tiles'), (lp, 'tiles')):
            met = self.met(mod, 'play', kind, look)
            self.assertEqual(set(met['off']), {'Атлас', 'Ритуал'})
            self.assertEqual(set(met.get('on', ())), {'Атлас', 'Ритуал'}, (mod.__name__, kind))

    def test_node_that_can_be_pressed(self):
        """Узлы нарисованы одинаково, а нажимается один: карта ставит над ним «палец», и нажат он, по разу."""
        page = """(async kind => {
          document.querySelector('#app').innerHTML = '<div class="tmap" data-kind="tree"><div class="mbox"><svg width="300" height="60">' +
            [50, 150, 250].map(x => `<circle class="mn" cx="${x}" cy="30" r="5"/>`).join('') + '</svg></div></div><p class="foot"></p>';
          const box = document.querySelector('.mbox'), log = window.__log = [], at = e => Math.round((e.clientX - box.getBoundingClientRect().x) / 50) * 50;
          const own = (type, run) => box.addEventListener(type, e => { e.stopPropagation(); run(at(e)); });
          own('pointermove', x => box.classList.toggle('mpick', x === 150));
          own('pointerdown', () => {});
          own('pointerup', x => log.push(x));
          await (%s)(kind);
        })"""
        self.door.close()
        self.assertFalse(self.look(lp, 'play', '/', 'play', actions=page % self.presses(lp))[1])
        self.assertEqual(self.tab.js('window.__log'), [150])

    def test_every_hit_of_a_boss(self):
        """Удар со своим движением нажат, подпись под картинкой прочитана: она меняется с каждым ударом. То же — у карты, которую нашёл
        поиск."""
        page = """(async kind => {
          const box = document.createElement('div'), row = n => `<div class="bz-row" data-mv="${n}">Удар ${n}</div>`;
          const fight = (...hits) => '<div data-bzmv="x"><p class="mv-cap"></p>' + hits.map(row).join('') + '</div>';
          box.innerHTML = fight(1, 2, 3) + '<input data-pick="x:y"><div class="pk-list" hidden><p data-pkrow="0">Карта</p></div>';
          window.__hits = new Set();
          for (const type of ['focusin', 'focusout', 'input', 'click']) box.addEventListener(type, e => {
            const at = e.target, list = box.querySelector('.pk-list');
            e.stopPropagation();
            if (type === 'input') list.hidden = false;
            if (type === 'click' && at.matches('[data-pkrow]')) list.outerHTML = '<div class="bz-res">' + fight(4) + '</div>';
            if (type !== 'click' || !at.dataset.mv) return;
            window.__hits.add(at.dataset.mv);
            at.closest('[data-bzmv]').querySelector('.mv-cap').textContent = 'Подпись ' + at.dataset.mv;
          });
          document.body.prepend(box);
          await (%s)(kind);
        })"""
        self.door.close()
        for mod, kind in ((hp, 'play'), (lp, 'play'), (lp, 'tiles'), (hp, 'tiles')):
            res, late = self.look(mod, 'play', '/', kind, actions=page % self.presses(mod), collect=mod.COLLECT)
            self.assertFalse(late)
            hits = ['1', '2', '3', '4'] if kind == 'tiles' else ['1', '2', '3']
            self.assertEqual(self.tab.js('[...window.__hits]'), hits, (mod.__name__, kind))
            if mod is lp:
                self.assertEqual({'Подпись ' + n for n in hits} - {line for _, line, *_ in lp.chunks(res)}, set(), kind)

    def test_what_was_met_on_the_page(self):
        """С каждого вида проверка уносит, что из искомого на нём было, хоть потом и ушло: и найденное, и нет. Что она ищет по имени из
        плана, — одно и то же место, а кнопки с разными делами — разные."""
        page = """(async kind => {
          document.body.insertAdjacentHTML('afterbegin', '<button data-pm="open">+</button>');
          document.querySelector('[data-pm="open"]').addEventListener('click', e => e.target.remove());
          await (%s)(kind);
        })"""
        self.door.close()
        for mod in (hp, lp):
            res, late = self.look(mod, 'craft', '/craft', 'craft', actions=page % mod.ACTIONS.strip(), collect=mod.COLLECT)
            self.assertFalse(late)
            for name, met in (('[data-pm="open"]', True), ('[data-crp]', False), ('[data-pms="P"]', True), ('#pm-q', True)):
                self.assertIs(res['met'][name], met, (mod.__name__, name))
        for tab, kind in (('tree', '[data-tkind="…"]'), ('route', '')):
            res, late = self.look(lp, 'admin#' + tab, '/admin#' + tab, 'admin', actions=lp.ACTIONS, collect=lp.COLLECT)
            self.assertFalse(late)
            self.assertEqual([x for x in res['met'] if 'data-tkind=' in x], [kind] if kind else [])

    def test_only_this_computer(self):
        """Наружу Chrome проверок не выходит: кроме 127.0.0.1, для него никого нет."""
        self.door.close()
        for host, error in (('127.0.0.1', None), ('localhost', 'net::ERR_NAME_NOT_RESOLVED')):
            self.assertEqual(self.tab.call('Page.navigate', url='http://%s:%d/craft' % (host, self.port)).get('errorText'), error)

    def test_page_opens_after_a_busy_moment(self):
        """Полсекунды сервер никого не принимал, а страница сменилась: соединения прежней ещё стоят в очереди, и новая открыта."""
        self.door.close()
        self.assertEqual(self.look(hp, 'play', '/', 'play')[1], '')
        free, take = threading.Event(), self.httpd.get_request
        with mock.patch.object(self.httpd, 'get_request', lambda: free.wait(30) and take()):
            self.tab.js("for (let i = 0; i < 12; i++) fetch('/api/plans?' + i).catch(() => 0); 0")
            threading.Timer(0.5, free.set).start()
            self.assertEqual(self.look(hp, 'craft', '/craft', 'craft')[1], '')

    def test_page_that_fell_is_not_ready(self):
        """Проверка языка: страница бросила ошибку посреди чтения — чего-то она не показала."""
        fall = "(async () => { setTimeout(() => { throw new TypeError('упала'); }); await window.__calm(0); })"
        self.door.close()
        self.assertIn('TypeError: упала', self.look(lp, 'review', '/review', 'review', actions=fall)[1])

    def test_menus_are_unfolded(self):
        """Проверка языка открывает меню шапки на обеих страницах: «Настройки», «О программе», «Герои и планы», «Новый план» — и в нём
        каждую основу."""
        look = """
          for (const x of ['.setw [data-cfgv]', '#abt', '#ctx']) if (all(x).some(e => e.getClientRects().length)) add('open', x);
          for (const e of all('#ctxnew [data-nw="base"]')) { add('base', e.value); seen.bases = e.options.length; }"""
        self.door.close()
        menus = [v for v in lp.VIEWS if v[2] == 'menu']
        self.assertEqual([v[1] for v in menus][:2], ['/', '/admin'])
        for name, url, kind in (v[:3] for v in menus[:2]):
            self.assertFalse(self.look(lp, name, url, kind, actions=self.NOTE % look % lp.ACTIONS.strip())[1])
            met = self.tab.js('window.__saw')
            self.assertEqual(met['open'], ['.setw [data-cfgv]', '#abt', '#ctx'], name)
            self.assertEqual(len(met['base']), met['bases'], name)

    def test_heroes_and_plans(self):
        """«Герои и планы»: прочитаны вопросы, которые программа задаёт прежде, чем сделать, и отказ принять файл; не сделано ничего —
        герой, его план и библиотека прежние."""
        def now():
            got = hp.state(self.port, '/api/plans')
            return got['plans']['current'], [p['id'] for p in got['plans']['list']], [(r['id'], r['fate'], r['current']) for r in got['runs']]
        own = hp.state(self.port)['plans']['current']
        data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/api/plan-file?plan=%s' % (self.port, own)).read())
        other = hp.post(self.port, '/api/plans', {'import': dict(data, uid='f0e0d0c0b0a0'), 'file': 'x.json'})['plan']
        self.addCleanup(hp.post, self.port, '/api/plans', {'remove': other})
        look = "for (const x of all('#ctx')) add('said', x.innerText);"
        self.door.close()
        was = now()
        for mod, name, url, kind in ((lp, 'menu', '/', 'menu'), (hp, 'craft', '/craft', 'craft')):
            self.assertFalse(self.look(mod, name, url, kind, actions=self.NOTE % look % mod.ACTIONS.strip())[1])
            said = '\n'.join(self.tab.js('window.__saw')['said'])
            for words in (r'Точно\?\s+Нет героя', r'Играю им\s+Точно\?', r'(?sm)^(?i:планы)$(?:(?!^(?i:герои)$).)*Точно\?', r'Сменить\?', 'Это не файл плана',
                          'план не добавлен: это не файл плана', 'у вас уже есть. Заменить'):
                self.assertRegex(said, words, mod.__name__)
            for sel in ('[data-cxrun]', '[data-cxrm]', '[data-cxsame="cancel"]'):       # что вопросы были, проверка знает и сама
                self.assertTrue(self.tab.js('window.__met[%s]' % json.dumps(sel)), (mod.__name__, sel))
            self.assertEqual(now(), was, mod.__name__)

    def test_copy_is_taken_before_the_view_is_opened(self):
        """Скопированное программа берёт не сразу. Страница, открытая раньше, показала бы прошлый предмет: вид открывают, когда
        он взят; не взят — вид не готов, хоть минута прошлого и вышла."""
        views = (hp, 'ov=answer', '/?ov=answer', 'answer'), (lp, 'craft', '/craft', 'craft')

        def third(do):
            asked = []

            def ask():
                asked.append(1)
                if len(asked) == 3:
                    do()
            return ask

        def gone():
            with self.app.cond:
                self.app.copied = None
                self.app._bump(copy=True)
        for n, view in enumerate(views):
            with self.app.cond:         # часы машины идут шагами: у прошлой вещи бывает и нынешнее время
                self.app.take_copy(hp.ITEM.format(n=45 + n), time.time() + 1)
                self.app.copy_until = time.time() + 3600
            self.door.close(on={'/api/view': third(self.watcher.poll)})
            res, late = self.look(*view, item=hp.ITEM.format(n=50 + n).replace('Колючий', 'Поздний'))
            self.assertFalse(late)
            self.assertIn('Поздний', res['text'])
            self.door.close(on={'/api/view': third(gone)})
            self.assertIn('не взяла', self.look(*view, item=hp.ITEM.format(n=60 + n), wait=0.5)[1])

    def test_resource_window(self):
        """Окно F2 с ресурсом — вид проверки враждебными планами: у героя надет предмет, и окно отвечает, вкладывать ли."""
        name, url, kind = next((v for v in hp.VIEWS if v[0] == 'ov=answer:res'), ('', '', ''))
        self.door.close(on={'/api/view': self.watcher.poll})
        self.assertTrue(hp.put_on(self.port, self.out, hp.ITEM.format(n=70)))
        res, late = self.look(hp, name, url, kind, item=hp.thing(name, 1))
        self.assertFalse(late)
        for word in ('Сфера возвышения', 'Нательный доспех'):
            self.assertIn(word, res['text'])


class LongPlanTest(Pages):
    """План длиной с настоящий: лента «Игры» показывает шаги частями, а кнопок на вкладке редактора — сотни."""
    met, NOTE, presses = ReadyTest.met, ReadyTest.NOTE, staticmethod(ReadyTest.presses)

    @classmethod
    def plan(cls):
        route, build, groups = super().plan()
        camp = json.loads((ROOT / 'knowledge' / 'campaign.json').read_text(encoding='utf-8'))
        steps = camp['steps'][:33]                  # среди наград — и та, у которой выбирают вариант
        own = {x['id'] for x in route['steps'] + route['goals']}
        for part, more in (('steps', steps), ('goals', [g for g in camp['goals'] if g['need'] in {s['id'] for s in steps}])):
            route[part] += [x for x in more if x['id'] not in own]
        return route, build, groups

    def test_every_step_and_fight(self):
        """Раскрыта карточка каждого шага маршрута, а на ней — каждый бой."""
        look = """
          for (const b of all('.route > .r-peek')) add('open', b.dataset.peek);
          if (!all('.route > .r-peek').length) for (const b of all('.route > .r-current')) add('open', b.dataset.peek);
          const leave = click && click.closest('[data-peek], [data-strip]');
          for (const d of all('details.bz')) if (d.open) add('fight', d.dataset.bz); else if (leave) add('left', d.dataset.bz);"""
        self.door.close()
        with self.app.cond:
            steps = [s['id'] for s in json.loads(self.app.view_json('ru'))['route']]
            self.app.move_to(steps[len(steps) // 2])    # лента стоит у текущего шага: здесь — в середине маршрута
        self.assertGreater(len(steps), 21)
        for mod in (hp, lp):
            met = self.met(mod, 'play', 'play', look)
            self.assertEqual(set(steps) - set(met['open']), set(), mod.__name__)
            self.assertGreater(len(met['fight']), 10)
            # закрытое считается, когда карточку оставляют: складку «Тиры» страница рисует, пока ждёт время боя, и сама убирает
            self.assertEqual(set(met.get('left', ())) - set(met['fight']), set(), mod.__name__)

    def test_long_tab_to_the_end(self):
        """Вкладка длинного плана раскрыта до последней карточки, а раскрытое закрывается: каждое нажатие перерисовывает и его."""
        look = """
          if (!all('#hbar .tabs .on[data-tab="route"]').length) return;
          for (const b of all('[data-rmore], [data-more]')) add(b.textContent === '▾' ? 'open' : 'shut', b.dataset.rmore || b.dataset.more);
          seen.most = Math.max(seen.most || 0, all('.rstep.open').length);"""
        self.door.close()
        for mod in (hp, lp):
            met = self.met(mod, 'admin#route', 'admin', look)
            self.assertGreater(len(met['shut']), 40)
            self.assertEqual(set(met['shut']) - set(met['open']), set(), mod.__name__)
            self.assertLess(met['most'], 12, mod.__name__)

    def test_cards_with_something_new(self):
        """Маршрут в правке: раскрыты не все карточки — это минуты, — а нового вида. Кнопки, списки и поля любой карточки есть и на
        них."""
        self.door.close()
        every = self.met(hp, 'admin#route', 'admin', EditTest.CONTROLS)
        mine = hp.Mine(self.port)
        mine.take()
        self.addCleanup(mine.leave)
        some = self.met(lp, 'admin#route', 'edit', EditTest.CONTROLS)
        self.assertEqual([x for x in every['met'] if x.startswith('route ') and x not in some['met']], [])
        self.assertGreater(len(every['card']), 25)
        self.assertLess(len(some['card']), len(every['card']) / 2)


class NamesTest(Pages):
    """«Редактор» зовёт вещь именем на языке страницы везде, где о ней говорит, а не только в её собственном поле."""

    @classmethod
    def plan(cls):
        """Умение и камень к нему; предметы, у защиты которых нет своего названия в игре: базой, одним русским словом и вовсе без защиты."""
        route, build, groups = super().plan()
        for g in build['goals']:
            g['title'] = {'skill-a': 'Искра (Spark)', 'sup-a': 'Жестокость I (Brutality I)'}.get(g['id'], g['title'])
        build['slots'].append({'id': 'helmet', 'name': 'Шлем', 'classes': ['Helmets']})
        for gid, slot, title in (('visage', 'helmet', 'Великолепный лик (Grand Visage)'), ('visage-ru', 'helmet', 'Великолепный лик'),
                                 ('garment', 'body', 'Одеяние (Garment)')):
            build['goals'].append({'id': gid, 'slot': slot, 'title': title, 'need': 'maps'})
        return route, build, groups

    def test_names_on_every_page(self):
        """«Камень → умение» в сроках шага и защита в карточке предмета."""
        self.door.close()
        real, level = self.app.build_view, {'id': 'gem5-a', 'kind': 'gem', 'part': 'level', 'title': '5', 'for': 'skill-a', 'need': 'clearfell'}

        def dated(*a):                      # сроки у самих камней — в плане прежнего вида: его могли прислать
            got = real(*a)
            return dict(got, goals=[dict(g, any=False, need='clearfell') if g['id'] == 'sup-a' else g for g in got['goals']] + [level])
        self.enterContext(mock.patch.object(self.app, 'build_view', dated))
        for lang in ('ru', 'de', 'ja', 'en'):
            pack, rows = self.app.catalog['lang'][lang], {}
            pair = lambda en, bare=('en',): pack['gems'].get(en, en) + ('' if lang in bare else ' (%s)' % en)        # noqa: E731, B023
            spark, brutality = pair('Spark', ('en', 'ru')), pair('Brutality I')
            script = self.tab.call('Page.addScriptToEvaluateOnNewDocument', source="localStorage.setItem('lang', '%s')" % lang)['identifier']
            try:
                for tab in ('route', 'items'):
                    res, late = self.look(lp, 'admin#' + tab, '/admin#' + tab, 'admin', actions=lp.ACTIONS, collect=lp.COLLECT)
                    self.assertFalse(late)
                    rows[tab] = {line for _, line, _ in lp.chunks(res)}
            finally:
                self.tab.call('Page.removeScriptToEvaluateOnNewDocument', identifier=script)
                self.tab.js("localStorage.removeItem('lang')")
            level5 = '%s 5' % i18n.to(i18n.tr('уровень камня'), lang)
            self.assertEqual(sorted(x for x in rows['route'] if ' → ' in x and '	' not in x), sorted('%s → %s' % (x, spark) for x in (brutality, level5)))
            guard = ' / '.join(pack['statNames'][k][1] for k in ('armour', 'evasion', 'es'))
            said = sorted((x for x in rows['items'] if guard in x), key=len)
            self.assertEqual(len(said), 2, (lang, guard, said))
            self.assertTrue(said[0].endswith(' · ' + guard) and said[1].startswith(said[0] + ' · '), said)      # базой и русским словом
            body = next(c['name'] for c in buildplan.item_classes(self.app.catalog, lang) if c['id'] == 'Body Armour')
            self.assertIn(body + ('' if lang == 'en' else ' (Body Armour)'), rows['items'])         # защиты нет — и слов о ней нет
            self.assertEqual([x for tab in rows.values() for x in tab if 'int_armour' in x], [], lang)


class TakenOffTest(Pages):
    """«Надеть» снимает не одну прежнюю вещь места: с поясом, у которого ячеек меньше, уходит оберег, с амулетом — его
    зачарование, с жезлом, что даёт умение, — камни поддержки этого умения, а предмет, переложенный в другую руку, снимает
    то, что было в ней. Кнопка есть при любом ответе, и всё, что она снимет, названо рядом с ней — и в окне, и в карточке
    места."""
    BOXES = """Array.from(document.querySelectorAll('[data-wear]')).filter(b => b.getClientRects().length)
      .map(b => [b.dataset.wear, b.closest('#cmp') ? 'окно' : 'карточка', (b.closest('#cmp, .dopen') || b).innerText])"""
    SOCKETS = ('уйдёт: 2 камня поддержки · Снаряд хаоса (Chaos Bolt)',)

    @classmethod
    def plan(cls):
        route, build, groups = super().plan()
        build['goals'] += [{'id': 'own-' + x, 'slot': x, 'title': 'любой', 'any': True} for x in ('belt', 'amulet')] + [
            {'id': 'sceptre', 'slot': 'weapon', 'title': 'Гремящий скипетр (Rattling Sceptre)'},
            {'id': 'thawing', 'slot': 'charms', 'title': 'Тающий оберег (Thawing Charm)'},
            {'id': 'silver', 'slot': 'charms', 'title': 'Серебряный оберег (Silver Charm)'}]
        return route, build, groups

    def setUp(self):
        super().setUp()
        self.door.close()
        # путь крафта на слова о снятом не влияет, а считается секундами
        self.enterContext(mock.patch.object(craftdesk.Desk, 'path_rung', lambda *a: None))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.words = itemtext.Client(self.app.catalog, 'ru')
        self.belt, self.less, self.amulet, self.charm, self.other, self.sceptre = (lp.THINGS[x](self.words).replace('Zzyzx', 'Прежнее') for x in (
            'crafted', 'belt-less', 'amulet', 'charm', 'charm-other', 'magic'))
        self.plain = self.words.item('Pearlescent Amulet', 'rare', 'FireResistance').replace('Zzyzx', 'Прежнее')
        self.wand = self.words.item('Withered Wand', 'rare', 'IncreasedMana').replace('Zzyzx', 'Прежнее')
        self.assertFalse(self.look(hp, 'play', '/', 'play')[1])

    def wait(self, where, name):
        """Кнопки «Надеть» вещи name, когда они нарисованы там, где ждут (where): [(место, где кнопка, слова рядом с ней)]."""
        end = time.monotonic() + 60
        while True:
            boxes = self.tab.js(self.BOXES)
            if boxes and all(x[1] == where and name in x[2] for x in boxes):
                return boxes
            self.assertLess(time.monotonic(), end, boxes)
            self.tab.pump(.05)

    def dress(self, **worn):
        """На герое — только вещи worn: место (belt, charms_2) — текст предмета."""
        cat = self.app.catalog
        with self.app.cond:
            self.app.run.worn = {'%s/%s' % tuple((k + '_').split('_')[:2]): {'at': 1000.0, 'item': itemcopy.identify(cat, itemcopy.parse(text))}
                                 for k, text in worn.items()}
            self.app._bump()

    def fit(self):
        """В умении надетого жезла — два камня поддержки: SOCKETS."""
        for x in ('Последний вздох (Last Gasp)', 'Пронзание I (Pierce I)'):
            self.assertTrue(self.app.socket({'skill': 'Chaos Bolt', 'support': x, 'on': True}))

    def taken(self, row):
        """{место: слова} — чего на герое не станет, когда «Надеть» нажмут: название вещи и узла её зачарования. Герой прежний."""
        app, cat = self.app, self.app.catalog
        with app.cond:
            run, mine = copy.deepcopy(vars(app.run)), (app.copied, app.copy_until, app.wore)
            self.assertTrue(app.wear({'row': row}))
            left = [x['item'] for x in app.run.worn.values()]
            vars(app.run).update(run)
            app.copied, app.copy_until, app.wore = mine
            app.save_run()
            app._bump()
            return {k: [str(gamedata.item_title(cat, x['item']))] + [a['name'] for a in anoint.describe(cat, app.tree_geo('tree'), x['item'], 'ru')]
                    for k, x in run['worn'].items() if not any(itemcopy.same_item(x['item'], y) for y in left)}

    def check(self, text, name, tile, *needs, says=()):
        """Скопирована вещь name: у каждой её кнопки «Надеть» — в окне, потом в карточке места tile — названо всё, что она
        снимет, а среди снятого — места needs; says — что ещё рядом с ней сказано."""
        with self.app.cond:
            self.app.copy_pick = None
            self.assertTrue(self.app.take_copy(text))
            self.app.copy_until = time.time() + 3600
        for where in ('окно', 'карточка'):
            for row, _, words in self.wait(where, name):
                gone = self.taken(row)
                self.assertLessEqual(set(needs), set(gone))
                for x in sum(gone.values(), list(says)):
                    self.assertIn(x, words, where)
            # карточка раскрылась — окно ей уступает, закрылась — вернулось: открыто всегда одно
            self.tab.js("document.querySelector('[data-open=\"%s\"]').click()" % tile)

    def test_every_answer(self):
        """Какое слово окно ни скажет, пояс называет и прежний пояс, и оберег лишней ячейки, амулет — прежний и его узел, жезл —
        прежний и камни поддержки в умении, которое тот дал."""
        count = server.App._answer_rows
        kinds = [x for x in self.tab.js('CX_FOUND') if x not in ('no', 'insert', 'inserted', 'later')]     # кнопки нет; самоцвет; оберег, монета
        for worn, text, tile, needs, says in (
                ({'belt': self.belt, 'charms_1': self.charm, 'charms_2': self.other}, self.less, 'slot:belt:', ('belt/', 'charms/2'), ()),
                ({'amulet': self.amulet}, self.plain, 'slot:amulet:', ('amulet/',), ()),
                ({'weapon': self.wand.replace('Прежнее', 'Прежний жезл')}, self.wand, 'slot:weapon:', ('weapon/',), self.SOCKETS)):
            self.dress(**worn)
            if says:
                self.fit()
            for kind in kinds:
                def answer(app, cp, *a, kind=kind, **k):
                    count(app, cp, *a, **k)
                    for row in cp['rows']:
                        row['answer'].update(kind=kind, why='Qz', odds=.2, oddsText='20%', step={'tools': [], 'lines': [], 'out': None}, after=None)
                with self.subTest(tile, answer=kind), mock.patch.object(server.App, '_answer_rows', answer):
                    self.check(text.replace('Прежнее', 'Проба ' + kind), 'Проба ' + kind, tile, *needs, says=says)

    def test_no_answer(self):
        """Ответа нет — он не посчитан или надетый пояс не запомнен, — а «Надеть» есть: что она снимет, сказано и тогда."""
        for worn, text, name, tile, needs, says in (
                ({'belt': self.belt, 'charms_1': self.charm, 'charms_2': self.other}, self.less, 'Пояс без ответа', 'slot:belt:', ('belt/', 'charms/2'), ()),
                ({'amulet': self.amulet}, self.plain, 'Амулет без ответа', 'slot:amulet:', ('amulet/',), ()),
                ({'weapon': self.wand.replace('Прежнее', 'Прежний жезл')}, self.wand, 'Жезл без ответа', 'slot:weapon:', ('weapon/',), self.SOCKETS)):
            self.dress(**worn)
            if says:
                self.fit()
            with self.subTest('не посчитан', tile=tile), mock.patch.object(server.App, '_answer_rows', side_effect=KeyError('qz')):
                self.check(text.replace('Прежнее', name), name, tile, *needs, says=says)
        self.dress(charms_1=self.charm, charms_2=self.other)
        with self.app.cond:
            self.app._put('own-belt', 2)
        with self.subTest('не запомнен'):
            self.check(self.less.replace('Прежнее', 'Не запомнен'), 'Не запомнен', 'slot:belt:', 'charms/2')

    def test_other_hand(self):
        """Скипетр во второй руке, а план ждёт его в основной: под «Надеть в Оружие» назван жезл, который уйдёт."""
        self.dress(weapon=self.words.item('Withered Wand', 'rare', 'IncreasedMana').replace('Zzyzx', 'Прежний жезл'), offhand=self.sceptre)
        self.check(self.sceptre, 'Гремящий скипетр', 'slot:weapon:', 'weapon/')


class EditTest(Pages):
    """«Редактор» в правке: проверки пробуют на вкладке всё и читают, что она на это показала."""
    met, NOTE, presses = ReadyTest.met, ReadyTest.NOTE, staticmethod(ReadyTest.presses)
    # что на вкладках есть (met), что из этого нажато, выбрано, заполнено (used) и какие карточки маршрута раскрыты (card). Название —
    # вкладка, data-* и дело, которое в них названо
    CONTROLS = """
      const tab = () => (document.querySelector('#hbar .tabs .on') || {dataset: {}}).dataset.tab;
      const DEED = /-(tact|tkind|tmap|add|f|rf|hero|pick)$/, LAST = /-(flag|way)$/, REFS = /-(pk|pkfull|idle|id|rs|step|cur)$/;
      const deed = (a, v) => DEED.test(a) ? '=' + v.split(':')[0] : LAST.test(a) ? '=' + v.split(':').pop() : '';
      const name = e => tab() + ' ' + (e.getAttributeNames().filter(a => /^data-/.test(a) && !REFS.test(a))
        .map(a => a + deed(a, e.getAttribute(a))).join(' ') || e.className);
      for (const e of all(['button', 'input', 'select', 'textarea'].map(x => '#app ' + x + ':not(:disabled)').join())) {
        if (e.getClientRects().length) add('met', name(e));
      }
      for (const x of all('.rstep.open [data-rmore]')) add('card', x.dataset.rmore);
      const used = e => { const b = e.closest && e.closest('#app button, #app input, #app select, #app textarea'); if (b) add('used', name(b)); };
      if (click) used(click);
      if (!seen.on) { seen.on = [1]; for (const t of ['change', 'focusin']) document.addEventListener(t, e => used(e.target), true); }"""

    def setUp(self):
        super().setUp()
        self.door.close()
        if not hasattr(type(self), 'mine'):
            type(self).mine = hp.Mine(self.port)
        self.mine.take()                            # правка записывается: у каждого вида копия плана своя

    def read(self, tab):
        """Строки, которые проверка языка собрала со вкладки tab в правке."""
        res, late = self.look(lp, 'edit#' + tab, '/admin#' + tab, 'edit', actions=lp.ACTIONS, collect=lp.COLLECT)
        self.assertFalse(late)
        return '\n'.join(line for _, line, *_ in lp.chunks(res))

    def test_everything_on_a_tab_is_tried(self):
        """Кнопка нажата, в списке выбрано, в поле вписано — каждого вида хоть одно. Проверка языка открывает вкладки по одной, проверка
        враждебными планами — все подряд."""
        # уводят со вкладки; прочитаны, но нажать не успели: выбор рядом их убрал
        away = re.compile('data-(goto|gostep|gostage|treeopen|plancopy|tact=copyoff|flag=any)')
        for mod, tab in [(lp, tab) for tab in hp.TABS] + [(hp, 'build')]:
            with self.subTest(mod.__name__, tab=tab):
                self.mine.take()
                met = self.met(mod, 'admin#' + tab, 'edit', self.CONTROLS)
                self.assertEqual(bool(self.tab.js('''window.__met['.mmenu']''')), mod is hp or tab == 'tree')
                for own in [tab] if mod is lp else hp.TABS:
                    there = {x for x in met['met'] if x.startswith(own + ' ')}
                    self.assertGreater(len(there), 4)
                    self.assertEqual(sorted(x for x in there - set(met.get('used', ())) if not away.search(x)), [])

    def test_tab_without_a_map(self):
        """Карты у плана может не быть — такого восхождения в игре нет: вкладка прочитана и без неё."""
        real = self.app.build_view
        self.enterContext(mock.patch.object(self.app, 'build_view', lambda *a: dict(real(*a), hero={'class': 'Sorceress', 'ascendancy': 'Qzz'})))
        self.assertIn('восхождения «Qzz» нет в данных дерева игры', self.read('tree'))

    def test_list_of_every_slot_is_opened(self):
        """Список предметов у каждого слота свой, «Ищем» — у каждого места и периода, зон — у каждого акта: испробован один, а раскрыт каждый."""
        look = """
          if (seen.on) return;
          seen.on = [1];
          for (const [type, name] of [['focusin', 'open'], ['input', 'typed']]) {
            document.addEventListener(type, e => add(name, (e.target.dataset || {}).pick || ''), true);
          }"""
        for tab, kinds in (('items', ({'nb:wand', 'nb:plate'}, {'seek:hero|', 'seek:helmet|', 'seek:body|', 'seek:body|trial', 'seek:boots|'})),
                           ('route', ({'zone:beach', 'zone:clearfell'},))):
            self.mine.take()
            met = self.met(lp, 'admin#' + tab, 'edit', look)
            for lists in kinds:
                self.assertLessEqual(lists, set(met['open']))
                self.assertEqual(len(lists & set(met['typed'])), 1, met['typed'])

    def test_what_the_edit_shows(self):
        """Прочитано то, чего без правки на странице нет: ответы списков, отказы, вторые вопросы, карточка узла, замечания о плане,
        вопрос при уходе — и что правка записана: «Билд» и «Маршрут» — два файла плана."""
        for tab, words in (('other', ('точно удалить цель', 'по плану, какой он сейчас на странице', 'Есть несохранённые правки')),
                           ('build', ('^сохранено: билд$',)), ('items', ('не сохранено: .*нужно название',)),
                           ('route', ('такой зоны нет', '^сохранено: маршрут$', 'не сохранено: .*это не время')),
                           ('tree', ('такого узла зачарованием не взять', 'нажать — взять', r'\+5 ловк', 'корень дерева брать не нужно'))):
            text = self.read(tab)
            for x in words:
                self.assertRegex(text, '(?m)' + x, tab)

    def test_plan_is_checked_once(self):
        """После каждой правки страница отдаёт план на проверку, а это секунда. За вид он проверен один раз, и ответ прочитан."""
        self.assertIn('замечани', self.read('items'))
        self.assertEqual(self.tab.js("performance.getEntriesByType('resource').filter(x => x.name.includes('/api/check')).length"), 1)

    def test_what_was_put_off_is_done(self):
        """Дело, которое страница откладывает (проверка плана после правки), ждёт конца нажатий и сделано один раз; отменённое — нет."""
        page = """(async () => {
          const log = window.__log = [], put = x => setTimeout(() => log.push(x), 400);
          await window.__once(async () => { clearTimeout(put('a')); put('b'); await window.__calm(0); log.push('конец'); });
        })"""
        self.assertFalse(self.look(lp, 'edit#other', '/admin#other', 'edit', actions=page)[1])
        self.assertEqual(self.tab.js('window.__log'), ['конец', 'b'])

    def test_one_press_of_each_kind(self):
        """Кнопка одного и того же дела нажата одна, в чьей бы строке ни стояла и какое бы число на ней ни было; снова — нет, хоть
        слова на ней и сменились. Чужих названий — дюжина за раз. Сначала поля, другая версия дерева — после своих кнопок. Ответ на
        «точно удалить?» — последним: сняли вопрос — спросить снова. Карточки — раньше того, что вне их, и закрыты за собой."""
        page = """(async kind => {
          const box = document.createElement('section'), at = {from: 1, title: 'a', min: 1, note: ''}, log = window.__log = [];
          const field = n => `data-f="${n}"`, names = Array.from({length: 15}, (x, i) => `<button data-n="${i}">Вещь ${String.fromCharCode(65 + i)}</button>`);
          const draw = () => { box.innerHTML = `
            <button data-tver="b">Версия</button><button data-up="a">Выше</button><button data-up="b">Выше</button>
            <button data-lvl="1">Ур. 1</button><button data-lvl="2">Ур. 2</button>
            <button data-tog="x">${at.tog ? 'выключить' : 'включить'}</button>
            ${at.rm > 1 ? '' : `<button data-rm="a" class="${at.rm ? 'ask' : ''}">удалить</button>`}
            <button data-dead="a" disabled>Нельзя</button><button data-goto="tree">К дереву</button><a data-fpage="x" href="#x">Фильтр</a>${names.join('')}
            <select ${field('from')}>${[1, 2, 3].map(n => `<option${at.from === n ? ' selected' : ''}>${n}</option>`).join('')}</select>
            <input ${field('title')} value="${at.title}"><input ${field('min')} type="number" value="${at.min}"><textarea ${field('note')}>${at.note}</textarea>
            <button data-more="c">ещё</button>${at.more ? '<button data-in="a">Внутри</button>' : ''}`; };
          for (const type of ['click', 'input', 'change']) box.addEventListener(type, e => {
            const d = e.target.dataset, k = Object.keys(d)[0];
            e.stopPropagation();
            if (type === 'click' && !d.f) {
              log.push(k + '=' + d[k] + ' ' + e.target.className);
              if (k !== 'rm' && at.rm === 1) at.rm = 0;             // вопрос снимает любое другое нажатие
              at[k] = k === 'more' ? !at.more : (at[k] || 0) + 1;
            }
            if (type === 'input') at[d.f] = e.target.value;
            if (type === 'change') log.push(d.f + '=' + e.target.value + ' ');
            draw();
          });
          draw();
          document.querySelector('#app').replaceChildren(box);
          await (%s)(kind);
        })"""
        self.assertFalse(self.look(lp, 'edit#other', '/admin#other', 'edit', actions=page % lp.ACTIONS.strip())[1])
        self.assertEqual([x.strip() for x in self.tab.js('window.__log')],
                         ['more=c', 'from=3', 'title=qzqz', 'min=7', 'note=qzqz', 'up=a', 'lvl=1', 'tog=x', 'rm=a']
                         + ['n=%d' % n for n in range(12)] + ['in=a', 'tver=b', 'rm=a', 'rm=a ask', 'more=c', 'n=12', 'n=13', 'n=14'])

    def test_every_view_edits_its_own_copy(self):
        """Правку прошлого вида следующий не видит: копия плана у него новая, а прошлой в библиотеке нет. Потом герой снова идёт по
        присланному плану."""
        def build(pid):
            return dict(json.loads((self.out / 'plans' / pid / 'build.json').read_text(encoding='utf-8')), title='')
        given, first = self.mine.given, build(self.mine.copy)
        self.assertEqual(first, build(given))
        self.read('build')
        self.assertNotEqual(build(self.mine.copy), first)
        self.mine.take()
        self.assertEqual(build(self.mine.copy), first)
        self.assertEqual(sorted(x.name for x in (self.out / 'plans').iterdir()), sorted([given, self.mine.copy]))
        self.assertEqual(hp.state(self.port)['plans']['current'], self.mine.copy)
        self.mine.leave()
        self.assertEqual(hp.state(self.port)['plans']['current'], given)
        self.assertEqual([x.name for x in (self.out / 'plans').iterdir()], [given])
        with mock.patch.object(hp, 'post', return_value={'ok': False}), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as stop:
                self.mine.take()
        self.assertEqual(stop.exception.code, 2)

    def test_edit_that_was_not_saved(self):
        """Программа отказалась записать «Билд» или «Маршрут»: что страница говорит о записанном, не прочитано, и вид проверки языка не
        готов. Проверка враждебными планами решает сама (test_hostile_pages): чужой план записать и нельзя."""
        self.enterContext(mock.patch.object(self.app, 'save_build', lambda req: (False, ['так нельзя'])))
        for tab in ('build', 'route'):
            self.mine.take()
            self.assertIn(tab + ': не сохранено: так нельзя', self.look(lp, 'edit#' + tab, '/admin#' + tab, 'edit', actions=lp.ACTIONS, collect=lp.COLLECT)[1])
        self.mine.take()
        res, late = self.look(hp, 'edit', '/admin#build', 'edit', actions=hp.ACTIONS, collect=hp.COLLECT)
        self.assertFalse(late)
        self.assertEqual([x.split(': ')[0] for x in res['unsaved']], ['build', 'route'])

    def test_edit_of_a_plan_to_look_at(self):
        """План открылся только для просмотра: править нечего, и молча это не проходит."""
        real = self.app.build_view
        self.enterContext(mock.patch.object(self.app, 'build_view', lambda *a: dict(real(*a), planInfo={'received': {'by': 'program'}})))
        for mod, tab in ((lp, 'other'), (hp, 'build')):
            self.assertIn('нет #app:not(.ro)', self.look(mod, 'edit', '/admin#' + tab, 'edit', wait=1, actions=mod.ACTIONS, collect=mod.COLLECT)[1])

    def test_edit_that_changed_nothing(self):
        """«Билд» и «Маршрут» испробованы, а записывать нечего: до правки проверка не дошла."""
        head = 'const pokes = async (pause, within, did) => {'
        for mod, tabs in ((lp, ['build']), (lp, ['route']), (hp, ['build', 'route'])):
            self.assertIn(head, mod.ACTIONS)
            res, late = self.look(mod, 'edit', '/admin#' + tabs[0], 'edit', actions=mod.ACTIONS.replace(head, head + ' return;'), collect=mod.COLLECT)
            self.assertEqual(res['unsaved'], [x + ': записывать нечего' for x in tabs])
            self.assertEqual(bool(late), mod is lp)

    def test_edit_that_went_astray(self):
        """Нажатие увело с вкладки или унесло с собой карточку, до которой проверка ещё не дошла: вкладка прочитана не вся."""
        page = """(async kind => {
          const box = document.createElement('section');
          box.innerHTML = '%s';
          box.addEventListener('click', e => { e.stopPropagation(); %s });
          document.querySelector('#app').replaceChildren(box);
          await (%s)(kind);
        })"""
        for html, deed, said in (('<button data-n="1">Увести</button>', "document.querySelector('#hbar .tabs .on').dataset.tab = 'qz';", 'увело нажатие'),
                                 ('<button data-more="a">А</button><button data-more="b">Б</button>',
                                  "for (const x of box.querySelectorAll('[data-more=\"b\"]')) x.remove();", 'пропала карточка')):
            self.assertIn(said, self.look(lp, 'edit#other', '/admin#other', 'edit', actions=page % (html, deed, lp.ACTIONS.strip()))[1])


class RunTest(unittest.TestCase):
    """Проверки от начала до конца: своя пробная папка, свой сервер, свой Chrome, план — маленький. Виды, до которых герой доходит
    делами (надел вещи, скопировал, взял уровень, начал заново), показывают то, ради чего их открывают."""

    @classmethod
    def setUpClass(cls):
        if not any(Path(c).is_file() for c in hp.CHROMES) or not (CATALOG / 'current.txt').is_file():
            raise unittest.SkipTest('нет Chrome, Edge или каталога данных игры')

    def run_check(self, mod, views, *args, goals=(), edit=lambda route, build: None):
        """Виды views проверкой mod на маленьком плане (goals — ещё его цели, edit — что в нём ещё поправить) -> (код выхода, [собранное с вида], вывод проверки); page в
        собранном — текст страницы после проверки, step — шаг, на котором стоит герой, пока вид открыт, ask — программа не знает, какой
        план его."""
        route, build, groups = Pages.plan()
        build['goals'] += goals
        tree = json.loads((hp.HERE / 'static' / 'tree.json').read_text(encoding='utf-8'))['nodes']
        build['tree']['phases'] = [{'id': 'start', 'name': 'Старт', 'nodes': [{'id': n[0], 'name': n[4]} for n in tree[:40]]}]
        build['hero'] = {'class': 'Sorceress'}
        edit(route, build)
        got, real, start, said = [], mod.visit, hp.start_server, io.StringIO()

        def visit(dt, port, *a, **more):
            got.append(real(dt, port, *a, **more))
            now = hp.state(port)
            got[-1].update(page=dt.js('document.body.innerText'), step=now['step']['id'], ask=now['plans'].get('ask'))
            return got[-1]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp = Path(tmp)
            planlib.add(tmp / 'plans', hostile.bundle(route, build, groups, title='Plan', uid='0a0b0c0d0e0f'))
            with mock.patch.object(mod, 'visit', visit), contextlib.redirect_stdout(said), \
                    mock.patch.object(hp, 'start_server', lambda planner, out, port, project: start(planner, out, port, ROOT)):
                code = mod.main(['--project', str(tmp), '--out', str(tmp / 'out'), '--views', ','.join(views), *args])
        return code, got, said.getvalue()

    def test_language_check_reaches_every_place(self):
        # Zzyzx — имя редкой вещи, одно на всех языках; Blackflame — кольцо: на «Игре» оно не скопировано, а надето;
        # «без предмета» — строка раскрытой плитки; «Сферы, Сущности, Очернение» — «Возможные свойства» раскрыты
        words = {'review': (r'погиб\w* .*\bна шаге', 'дольше героев', 'свой план — «план проверки»'),
                 'menu': ('новый план', '(?m)^удалён$', r'(?s)планы.*точно\?', r'сменить\?', 'план «план проверки» у вас уже есть'),
                 'ov=tree': ('очк',), 'play:worn': ('чёрное пламя|blackflame', 'без предмета'), 'ov=way': ('t4', 'ничего не нашлось'),
                 'craft:rare': ('zzyzx', 'к максимуму здоровья', 'сферы\nсущности\nочернение'), 'ov=answer:rare': ('zzyzx',),
                 'craft:unique': ('чёрное пламя|blackflame',), 'ov=answer:exalt': ('exalted orb',),
                 'craft:ring': ('ждёт раскрытия', 'дальше: колодец душ'), 'ov=answer:quiver': ('колчаны наденутся только с: луки',),
                 'ov=answer:core': (r'здоровье \d+ → \d',), 'ov=answer:storm': (r'молния \d+ → \d+%',),
                 'ov=answer:omen': ('программа не считает',), 'ov=answer:chaos': (r'заметно усилит с шансом \d+(,\d)?%',),
                 # скипетр во второй руке у этого героя есть, но новый белый слабее его скелетами: ответ — «мало», а не «нечего считать»
                 'ov=answer:white': (r'надетому почти не поможет: заметно усилит с шансом \d+(,\d)?%', 'новая белая база'),
                 'play:maps': ('боссы карт t', 'карта или босс', 'ничего не нашлось'), 'ov=answer:maps': ('боссы карт t',),
                 'edit#route': ('такой зоны нет', '(?m)^сохранено: маршрут$'),
                 'menu:new': ('новый герой — по какому плану', 'нет героя\nвернуть')}

        def shield(route, build):
            # на картах дерево плана снимает здоровье, а доспеху план велит щит первым, и брони ему хватает: роба лучше лат, и её строки, с
            # боссами карт, — в окне
            tree = build['tree']['phases']
            node = {'id': 'passive_keystone_chaos_inoculation', 'name': 'Chaos Inoculation'}
            tree.append({'id': 'late', 'name': 'Карты', 'nodes': tree[0]['nodes'] + [node]})
            build['stages'][-1].update(tree='late', slotStats={'body': {'order': ['es', {'id': 'armour', 'cap': 1}]}})
        code, got, said = self.run_check(lp, list(words), '--data-root', str(ROOT), '--client', 'en', '--langs', 'ru', '--upto', 'clearfell', edit=shield)
        self.assertNotEqual(code, 2, said)
        names = [v[0] for v in lp.VIEWS if v[0] in words]
        text = {v: '\n'.join(x for _, x, *_ in lp.chunks(r)).casefold() for v, r in zip(names, got, strict=True)}
        for view, needs in words.items():
            for need in needs:
                self.assertRegex(text[view], need, view)
        # окно вещи и окно камня — на своих видах, на следующих «Играх» их нет
        self.assertIn('убрать сравнение', text['play:maps'])
        self.assertNotIn('убрать сравнение', text['menu:new'])
        self.assertIn('камень 4 · зона', text['ov=way'])
        self.assertNotIn('камень 4 · зона', text['play:maps'])
        self.assertNotRegex(text['menu:new'], r'\bqz\b')           # копию плана, которую правили, проверка за собой убрала
        self.assertTrue(got[-1]['ask'])                             # о плане нового героя программа спросила, и ответа ей не дали

    def test_hero_with_skills(self):
        """Герой взял умения плана и ни одного не снял: окно F2 говорит, какому из них камень, «Игра» — что снять и что вставить в умение
        жезла, которого в плане нет."""
        goals = [{'id': 'spark', 'kind': 'skill', 'title': 'Искра (Spark)', 'need': 'beach', 'until': 'beach'},
                 {'id': 'orb', 'kind': 'skill', 'title': 'Инфекция (Contagion)', 'need': 'beach'},
                 {'id': 'late', 'kind': 'skill', 'title': 'Сфера бурь (Orb of Storms)', 'need': 'maps'}]
        goals += [{'id': 'sup%d' % i, 'kind': 'support', 'for': 'orb', 'title': '%s (%s)' % x, 'need': 'beach'} for i, x in enumerate((
            ('Жестокость I', 'Brutality I'), ('Смертельный яд I', 'Deadly Poison I'), ('Стремительный недуг I', 'Swift Affliction I'),
            ('Увеличенная область I', 'Magnified Area I')))]
        words = {'play:skills': ('инфекция', r'искра\s+снять', 'вытягивание маны', 'нет в плане', 'такого камня нет', 'стоит. нажмите, когда вынете'),
                 'ov=list:skills': ('искра', 'снять · '), 'ov=gem:links': ('инфекция', r'\+ увеличенная область i\b'),
                 'ov=gem:uncut': ('инфекция', r'1\s→\s14'), 'ov=gem:support': ('ждёт свободное гнездо у умений плана',),
                 'ov=gem:spirit': ('нет умения под такой камень',)}
        code, got, said = self.run_check(lp, list(words), '--data-root', str(ROOT), '--client', 'en', '--langs', 'ru', '--upto', 'clearfell',
                                         goals=goals)
        self.assertNotEqual(code, 2, said)
        self.assertEqual([got[0]['met'][x] for x in ('[data-off]', '[data-sockadd]', '[data-sock]')], [True] * 3)     # «снять», вставить, вынуть
        for (view, needs), res in zip(words.items(), got, strict=True):
            text = '\n'.join(x for _, x, *_ in lp.chunks(res)).casefold()
            for need in needs:
                self.assertRegex(text, need, view)
            for gone in {'play': ['убрать сравнение'], 'ov=gem': ['сфера бурь']}.get(view.partition(':')[0], ()):
                self.assertNotIn(gone, text, view)          # окно жезла со страницы убрано; до Сферы бурь герой не дошёл

    def test_hero_with_ascendancy(self):
        """Узлы восхождения из плана герой взял. Снял — «Игра» зовёт потратить их очки, ячейки монет закрыты, и окно F2 говорит, что их откроет. Взял
        снова — монета надета, а о другой и о такой же окно говорит по ячейкам."""
        def assassin(route, build):
            route['goals'].append({'id': 'asc-1', 'ref': 'ascendancy', 'need': 'clearfell'})
            build['hero'] = {'class': 'Shadow', 'ascendancy': 'Assassin'}
            build['ascendancy'] = {'phases': [{'id': 'asc', 'name': 'Восхождение', 'nodes': [{'id': x, 'name': x} for x in HeroTest.NODES]}]}
            build['stages'][0]['ascendancy'] = 'asc'
            build['goals'] += [{'id': 'coin-%d' % i, 'slot': 'coins', 'fam': fam, 'title': title} for i, (fam, title) in enumerate(HeroTest.COINS)]
        words = {'play:free': (r'2\s*очка восхождения', 'закрыта'), 'ov=answer:coin-shut': ('ячейки откроет узел',),
                 'play:worn': (r'ячейка 1\s*чрезвычайная токсичность', r'ячейка 2\s*пусто'),
                 'ov=answer:coin': (r'надето\W+ячейка 1',), 'ov=answer:coin-other': ('цель плана · в пустую ячейку 2',),
                 'ov=answer:coin-same': ('такая же в ячейке 1 лучше',)}
        code, got, said = self.run_check(lp, list(words), '--data-root', str(ROOT), '--client', 'en', '--langs', 'ru', '--upto', 'clearfell',
                                         edit=assassin)
        self.assertNotEqual(code, 2, said)
        for (view, needs), res in zip(words.items(), got, strict=True):
            text = '\n'.join(x for _, x, *_ in lp.chunks(res)).casefold()
            for need in needs:
                self.assertRegex(text, need, view)
            self.assertEqual(bool(re.search('откроет (узел )?«клинок просперо»', text)), view in ('play:free', 'ov=answer:coin-shut'), view)

    def test_hero_with_a_jewel_and_charms(self):
        """Гнезда под самоцвет и ячеек оберегов у героя нет — окно F2 говорит, когда они будут. Есть — «Игра» показывает вставленный самоцвет и
        надетый оберег, а о других самоцветах, оберегах и о поясе с одной ячейкой окно говорит по гнёздам и ячейкам."""
        def deep(route, build):
            start = build['tree']['phases'][0]
            holes = [n for n in start['nodes'] if jewels.is_socket(n['id'])]            # гнёзда у плана — со второго этапа
            build['tree']['phases'] = [dict(start, nodes=[n for n in start['nodes'] if n not in holes]), {'id': 'deep', 'name': 'Глубже', 'nodes': holes}]
            build['stages'][1]['tree'] = 'deep'
            build['goals'] += [{'id': 'charm-%d' % i, 'slot': 'charms', 'title': title, 'need': 'clearfell'} for i, title in enumerate((
                'Тающий оберег (Thawing Charm)', 'Серебряный оберег (Silver Charm)', 'Оберег противоядия (Antidote Charm)'))]
        words = {'ov=answer:jewel-shut': ('гнёзд ещё нет · первое по плану — шаг «после восхождения»',),
                 'ov=answer:charm-shut': ('ячеек ещё нет',),
                 # строка плитки; «гнездо 1 · …» — подсказка гнезда на карте дерева
                 'play:worn': (r'гнездо 1\s*zzyzx', 'гнездо 1 · zzyzx', 'вынуть', r'ячейка 1\s*тающий оберег', 'снять', r'ячейка 2\s*пусто', 'ячейка пуста'),
                 'ov=answer:jewel': (r'вставлено\W+гнездо 1',), 'ov=answer:charm': (r'надето\W+ячейка 1',),
                 'ov=answer:jewel-other': (r'вместо\W+zzyzx\W+гнездо 1',), 'ov=answer:charm-other': ('в пустую ячейку 2',),
                 'ov=answer:charm-same': ('такой же в ячейке 1 лучше',), 'ov=answer:jewel-free': ('в пустое гнездо 2',),
                 'ov=answer:charm-full': ('пустой ячейки нет',), 'ov=answer:belt-less': (r'уйдёт: .* · ячейка 2',),
                 'play:maps': (r'гнездо 2\s*пусто', 'гнездо пусто', r'ячейка 2\s*(silver charm|серебряный оберег)')}
        code, got, said = self.run_check(lp, list(words), '--data-root', str(ROOT), '--client', 'en', '--langs', 'ru', '--upto', 'clearfell',
                                         edit=deep)
        self.assertNotEqual(code, 2, said)
        for (view, needs), res in zip(words.items(), got, strict=True):
            text = '\n'.join(x for _, x, *_ in lp.chunks(res)).casefold()
            for need in needs:
                self.assertRegex(text, need, view)

    def test_hostile_check_goes_to_the_maps(self):
        """«Игра» на шаге карт — их боссы, поиск карты, атлас — и при враждебном плане; на остальных видах герой там, где стоял. Карт в плане
        нет — вид открыт на прежнем шаге."""
        code, got, said = self.run_check(hp, ['play:maps', 'craft'], '--families', 'img')
        self.assertEqual(code, 0, said)
        self.assertEqual([x['step'] == 'maps' for x in got], [True, False, True, False])
        for res in got[::2]:
            for what in ('[data-pick]', '[data-pkrow]', '[data-atree]'):
                self.assertTrue([k for k, v in res['met'].items() if what in k and v], what)
        self.assertIsNone(hp.first_map({'steps': [{'id': 'a', 'level': None}, {'id': 'b'}]}))
        with mock.patch.object(hp, 'first_map', lambda route: None):
            code, got, said = self.run_check(hp, ['play:maps'], '--families', 'img')
        self.assertEqual((code, [x['step'] for x in got].count('maps')), (0, 0), said)

    def test_stone_is_gone_before_the_next_game_page(self):
        """Окно камня стоит на «Игре» 15 секунд, и проверка ждёт, пока оно уйдёт. В полном прогоне ждать нечего: до следующей «Игры» —
        на этом языке, на другом или в другой сцене — десятки видов."""
        self.assertIn('const WAY_SECONDS = %d;' % (lp.STONE_STAYS - 1), (hp.HERE / 'static' / 'index.html').read_text(encoding='utf-8'))
        order = [v for _, scene in lp.SCENES for v in scene + scene]        # два языка подряд
        stones = [i for i, v in enumerate(order) if v[3] in lp.STONE]
        self.assertEqual(len(stones), 2 * len(lp.STONE))
        for i in stones:
            self.assertNotIn('/', [v[1] for v in order[i + 1:i + 31]])

    def test_hostile_check_reaches_the_resource_window(self):
        """Герой носит вещь и при враждебном плане: окно отвечает о ресурсе, а не «нечего показать»."""
        code, got, said = self.run_check(hp, ['ov=answer:res'], '--families', 'img')
        self.assertEqual(code, 0, said)
        self.assertEqual(len(got), 2)               # свой план и враждебный
        for res in got:
            for word in ('Сфера возвышения', 'Нательный доспех'):
                self.assertIn(word, res['page'])

    def test_hostile_words_reach_the_skills_of_the_hero(self):
        """Умение с монстром окно F2 называет словами плана — и враждебными тоже. Ими же «Игра» говорит, что пора снять."""
        code, got, said = self.run_check(hp, ['play', 'ov=answer:gem'], '--families', 'img,template')
        self.assertEqual(code, 0, said)
        self.assertEqual(len(got), 6)
        for play, gem, word in zip(got[::2], got[1::2], ('Проба', '<img data-zz src=x onerror=__hit=', '${__hit=')):
            self.assertRegex(play['page'], re.escape(word) + r'.*\(Spark\)\s+снять · ')
            for x in (word, 'Spectre: Proba', 'Жестокость I (Brutality I)'):
                self.assertIn(x, gem['page'])

    def test_hostile_words_reach_the_edit_mode(self):
        """Присланный план только смотрят, и проверка враждебными планами правит его копию; план героя — тоже копию, и она записана."""
        code, got, said = self.run_check(hp, ['edit'], '--families', 'img')
        self.assertEqual(code, 0, said)
        self.assertEqual(len(got), 2)
        for res in got:
            self.assertTrue(res['page'].startswith('Проба · qzqz\n'), res['page'][:200])      # название плана переписано
        self.assertEqual(got[0]['unsaved'], [])
        self.assertGreater(len(got[1]['seen']), 60)


class HeroTest(unittest.TestCase):
    """Герой проверок и его план: узлы восхождения он берёт там, где их берёт план, а план — для этой версии игры. Сервер, Chrome и страница —
    подставные."""
    NODES = ('AscendancyShadow1Small6_', 'AscendancyShadow1Notable5', 'AscendancyShadow1Small1', 'AscendancyShadow1Notable1')
    COINS = (('AssassinCoinOverwhelmingToxicity|suffix|number_of_additional_poison_stacks pathfinder_poison_duration_+%_final|40',
              'Чрезвычайная токсичность (Overwhelming Toxicity)'), ('MeleeSplash|suffix|melee_splash|40', 'Weapon Mastery: Ruin'))

    @classmethod
    def setUpClass(cls):
        know = ROOT / 'knowledge'
        if not (CATALOG / 'current.txt').is_file() or not (know / planlib.TEMPLATE).is_file():
            raise unittest.SkipTest('каталог данных игры не собран')
        cls.cat, cls.marks = gamedata.load(CATALOG), landmarks.load(know / 'landmarks.json')[0]
        cls.camp = json.loads((know / planlib.TEMPLATE).read_text(encoding='utf-8-sig'))

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.steps = [s['id'] for s in self.camp['steps']]
        self.trials = [self.steps.index(g['need']) for g in self.camp['goals'] if g.get('ref') == 'ascendancy']

    def build(self, start=None):
        """Билд Убийцы на маршруте шаблона: восхождение назвал этап с шага start (None — первый)."""
        return {'version': 2, 'title': 'План проверки', 'routeId': self.camp['id'], 'hero': {'class': 'Shadow', 'ascendancy': 'Assassin'},
                'slots': [], 'goals': [], 'stages': [{'id': 'start', 'name': 'Начало'}, dict({'id': 'asc', 'name': 'Потом', 'ascendancy': 'asc'},
                                                                                             **({'from': start} if start else {}))][not start:],
                'ascendancy': {'phases': [{'id': 'asc', 'name': 'Восхождение', 'nodes': [{'id': x, 'name': x} for x in self.NODES]}]}}

    def check(self, mod, *args, project=None, visit=lambda *a: {'text': 'Маршрут', 'late': '', 'ready': True},
              post=lambda *a: {'ok': True, 'plan': 'x'}):
        """Проверка mod на плане папки project, вид один -> (пробная папка глазами сервера — прочитанное read, вывод проверки)."""
        got, out = [], io.StringIO()

        def server(planner, out, *a):
            pid = json.loads((out / 'runs' / 'plans.json').read_text(encoding='utf-8'))[-1]['plan']
            got.append([(out / 'logs' / 'Client.txt').read_text(encoding='utf-8')]
                       + [(out / 'plans' / pid / x).read_text(encoding='utf-8') for x in ('route.json', 'build.json')])
            return mock.Mock()
        with mock.patch.object(mod, 'visit', visit), contextlib.redirect_stdout(out), \
                mock.patch.multiple(hp, start_server=server, DevTools=mock.DEFAULT, put_on=mock.DEFAULT, start_chrome=lambda out: (mock.Mock(), ''),
                                    post=post):
            self.assertEqual(mod.main(['--project', str(project or self.root), '--out', str(self.root / 'out' / mod.__name__), '--port', '1',
                                       '--views', 'play', *args]), 0, out.getvalue())
        return got[-1], out.getvalue()

    def test_nodes_are_taken_where_the_plan_takes_them(self):
        """За испытание — по узлу на очко; этап назвал восхождение позже испытания — узлы берут с него, а не раньше."""
        geo = treeplan.load_geo(hp.HERE / 'static' / 'ascendancy.json')
        first, second = self.trials[:2]
        for start, at in ((None, first), (self.steps[first + 1], first + 1)):
            self.assertEqual(lp.ascents(self.cat, self.camp, self.build(start), self.marks, geo),
                             {at: list(self.NODES[:2]), second: list(self.NODES[2:])}, start)
        self.assertEqual(lp.ascents(self.cat, self.camp, {'goals': []}, self.marks, geo), {})        # в плане их нет

    def test_hero_takes_the_ascendancy_nodes(self):
        """Лог героя: узлы восхождения взяты по порядку плана и названы словами клиента, а уровни дальше клиент пишет по восхождению."""
        planlib.add(self.root / 'plans', hostile.bundle(self.camp, self.build(), [], title='План', uid='0a0b0c0d0e0f'))
        with mock.patch.object(lp, 'Trial', wraps=lp.Trial) as made:
            (log, *_), _ = self.check(lp, '--data-root', str(ROOT), '--client', 'ru', '--langs', 'ru', '--upto', self.steps[self.trials[1] + 2])
        self.assertIn('Гнездо для самоцвета', {name for x, name in made.call_args.args[-1].items() if jewels.is_socket(x)})      # и гнёзда — его словами
        mine = [x for x in log.splitlines() if core.ASCENDANCY_NODE in x or ': %s (' % lp.HERO in x]
        at = [i for i, x in enumerate(mine) if core.ASCENDANCY_NODE in x]
        self.assertEqual([re.search(r'skill id: (\w+), name: (.+)', mine[i]).groups() for i in at],
                         [(x, gamedata.names_pack(self.cat, 'ru')['nodes'][x]) for x in self.NODES])
        self.assertEqual([at[1] - at[0], at[3] - at[2]], [1, 1])
        self.assertGreater(at[2] - at[1], 1)                        # между испытаниями герой рос
        self.assertEqual({'Тень' if '(Тень)' in x else x for x in mine[:at[0]]}, {'Тень'})
        self.assertEqual({'Убийца' if '(Убийца)' in x else x for x in mine[at[1] + 1:at[2]]}, {'Убийца'})

    def test_every_language_finds_the_same_thing_copied(self):
        """Дела сцены герой делает раз, а виды её открыты на одном языке страницы за другим. Скопированная вещь стоит на страницах ещё минуту: вид,
        перед которым ничего не копируют, показал бы её только со второго языка, и его слова зависели бы от того, с какого языка начали."""
        planlib.add(self.root / 'plans', hostile.bundle(self.camp, self.build(), [], title='План', uid='0a0b0c0d0e0f'))
        scenes = [(deed, [v for v in scene if not v[1].startswith('/admin')]) for deed, scene in lp.SCENES]    # «Редактор» скопированного не показывает
        held, seen = [None], []

        def visit(dt, port, url, kind, item, out, **more):
            held[0] = item or held[0]
            seen.append(held[0])
            return {'text': '42', 'late': '', 'ready': True}

        def post(port, path, deed, *a):
            if (deed.get('wear') or {}).get('drop'):
                held[0] = None
            return {'ok': True, 'plan': 'x'}
        idle = dict({deed: lambda self: None for deed, _ in scenes if deed}, gives=lambda self: {}, jammed=lambda self, kind: contextlib.nullcontext())
        with mock.patch.multiple(lp.Trial, **idle), mock.patch.multiple(lp, STONE_STAYS=0, missed=lambda *a: ''):
            self.check(lp, '--data-root', str(ROOT), '--client', 'ru', '--langs', 'ru,en', '--views',
                       ','.join(v[0] for _, scene in scenes for v in scene), visit=visit, post=post)
        rows = json.loads((self.root / 'out' / lp.__name__ / 'lang-report.json').read_text(encoding='utf-8'))['rows']
        first, second = ([(r['view'], x) for r, x in zip(rows, seen, strict=True) if r['lang'] == lang] for lang in ('ru', 'en'))
        self.assertIn('play:free', dict(first))
        self.assertEqual(first, second)
        # «Игра», перед которой ничего не копируют, — без ответа о прошлой вещи: иначе слова вида зависели бы и от скорости машины
        plain = {v[0] for _, scene in scenes for v in scene if v[1] == '/' and not v[3]}
        self.assertEqual({k: x for k, x in first if k in plain}, dict.fromkeys(plain))

    def test_nodes_that_the_program_did_not_show_stop_the_check(self):
        """Герой взял узлы восхождения или снял их, а программа показывает прежнее — взятое или ячейки монет: проверка не состоялась."""
        line = '2026/12/24 10:00:00 1 a [INFO Client 1] Successfully %s passive skill id: %s, name: Qz'
        both, one = list(self.NODES[:2]), list(self.NODES[:1])
        for nodes, on, have, cells, ok in ((both, True, both, 2, True), (both, True, both, 0, False), (both, True, one, 2, False), (both, True, both, None, True),
                                           (both, False, [], 0, True), (both, False, [], 2, False), (both, False, one, 0, False), (one, True, one, 0, True),
                                           (one, True, one, 2, False), ([], True, [], 0, True)):
            (self.root / 'logs').mkdir(exist_ok=True)
            hero = lp.Trial(0, self.root, self.root, mock.Mock(cat=self.cat))
            hero.log.write_text(''.join(line % ('allocated', x) + '\n' for x in ['spells18'] + nodes), encoding='utf-8')
            state = {'ascendancy': {'have': have}, 'coins': None if cells is None else {'open': cells}}
            with self.subTest(on=on, have=have, cells=cells), mock.patch.object(hp, 'wait_state', lambda port, ready: ready(state)), \
                    contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(io.StringIO()):
                with contextlib.nullcontext() if ok else self.assertRaises(SystemExit):
                    self.assertEqual(hero.climb(on), on and nodes == both)          # -> открыты ли ячейки монет
                self.assertEqual([x.split(' Successfully ')[1].split(',')[0] for x in hero.log.read_text(encoding='utf-8').splitlines()[len(nodes) + 1:]],
                                 ['%s passive skill id: %s' % ('allocated' if on else 'unallocated', x) for x in nodes])
                self.assertEqual('ячейки монет открыты' in said.getvalue(), ok and on and nodes == both)

    def test_hero_has_as_many_sockets_as_the_views_need(self):
        """Гнёзд под самоцвет у героя столько, сколько нужно видам: сначала те, что назвал план, по его порядку, потом — первые на дереве, а лишние
        сняты. Программа показывает другие или на дереве их столько нет — проверка не состоялась."""
        nodes = {'spells18': 'Qz', 'jewel_slot1': 'Гнездо А', 'jewel_slot2': 'Гнездо Б', 'voices_jewel_slot3': 'Гнездо В'}
        plan = {'voices_jewel_slot3': 1, 'jewel_slot2': 2}
        for named, had, n, want in ((plan, [], 1, ['+voices_jewel_slot3']), (plan, ['voices_jewel_slot3'], 2, ['+jewel_slot2']),
                                    (plan, ['voices_jewel_slot3', 'jewel_slot2'], 3, ['+jewel_slot1']), (plan, [], 0, []),
                                    (plan, ['jewel_slot1', 'jewel_slot2'], 1, ['-jewel_slot1', '-jewel_slot2', '+voices_jewel_slot3']),
                                    (plan, ['jewel_slot2'], 0, ['-jewel_slot2']), ({}, [], 2, ['+jewel_slot1', '+jewel_slot2']), ({}, [], 4, None)):
            (self.root / 'logs').mkdir(exist_ok=True)
            hero = lp.Trial(0, self.root, self.root, None, nodes)
            hero.log.write_text('2026/12/24 10:00:00 1 a [INFO Client 1] : Qz\n', encoding='utf-8')

            def taken():
                rows = [re.fullmatch(r'\S+ \S+ 1 a \[INFO Client 1\] Successfully (un)?allocated passive skill id: (\w+), name: (.+)', x)
                        for x in hero.log.read_text(encoding='utf-8').splitlines()[1:]]
                self.assertEqual([x[3] for x in rows], [nodes[x[2]] for x in rows])
                return [('-' if x[1] else '+') + x[2] for x in rows]

            def state(*a, did=True):
                have = set(had)
                for x in taken() if did else ():
                    (have.discard if x[0] == '-' else have.add)(x[1:])
                return {'jewels': {'numbers': named, 'tiles': [{'node': x} for x in have]} if named or have else None}
            for did in (True, False):           # did — программа прочла лог
                ok = want is not None and (did or not want)
                with self.subTest(had=had, n=n, did=did), mock.patch.multiple(hp, state=functools.partial(state, did=False), wait_state=lambda port, ready:
                                                                              ready(state(did=did))), \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    with contextlib.nullcontext() if ok else self.assertRaises(SystemExit) as stop:
                        hero.holes(n)
                    self.assertEqual((ok or stop.exception.code, taken()[:len(want or ())]), (ok or 2, want or []))

    def test_second_charm_takes_the_last_cell(self):
        """Второй оберег надевают на пояс, который уже на герое; видов с надетым не просили — сначала герой одевается. Не надет — проверка не
        состоялась."""
        for dressed, worn, did in ((True, True, [('holes', 2), ('cells', 2, 2)]), (False, True, ['dress', ('holes', 2), ('cells', 2, 2)]), (True, False, None)):
            hero, done = lp.Trial(0, self.root, self.root, None), []
            hero.dressed = dressed
            with self.subTest(dressed=dressed, worn=worn), mock.patch.multiple(
                    lp.Trial, thing=lambda self, name: name, dress=lambda self: done.append('dress'), holes=lambda self, n: done.append(('holes', n)),
                    cells=lambda self, *a: done.append(('cells', *a))), \
                    mock.patch.object(hp, 'put_on', lambda port, out, text: worn and text == 'charm-other'), contextlib.redirect_stderr(io.StringIO()):
                with contextlib.nullcontext() if worn else self.assertRaises(SystemExit) as stop:
                    hero.fill()
                self.assertEqual(done if worn else stop.exception.code, did or 2)

    def test_charm_cells_are_those_the_views_need(self):
        """Виды рассчитаны на число ячеек для оберегов: без пояса их нет, с поясом две и занята одна, потом заняты обе. У героя их другое число —
        проверка не состоялась."""
        for have, need in (((0, 0), (0, 0)), (None, (0, 0)), ((1, 0), (0, 0)), ((2, 1), (2, 1)), ((3, 1), (2, 1)), ((2, 1), (2, 2)), ((2, 2), (2, 2))):
            state = {'charms': have and {'open': have[0], 'tiles': [{'item': {'base': 'Qz'} if i < have[1] else None} for i in range(3)]}}
            with self.subTest(have=have, need=need), mock.patch.multiple(hp, state=lambda *a: state, wait_state=lambda port, ready: ready(state)), \
                    contextlib.redirect_stderr(io.StringIO()):
                ok = (have or (0, 0)) == need
                with contextlib.nullcontext() if ok else self.assertRaises(SystemExit) as stop:
                    lp.Trial(0, self.root, self.root, None).cells(*need)
                self.assertEqual(ok or stop.exception.code, ok or 2)
        asked = []
        with mock.patch.multiple(lp.Trial, thing=lambda self, name: name, climb=lambda self, on: True, holes=lambda self, n: None,
                                 cells=lambda self, *a: asked.append(a)), mock.patch.object(hp, 'put_on', lambda *a: True):
            hero = lp.Trial(0, self.root, self.root, None)
            for deed in ('shed', 'dress', 'fill'):
                getattr(hero, deed)()
        self.assertEqual(asked, [(0, 0), (2, 1), (2, 2)])

    def test_only_the_belt_opens_charm_cells(self):
        """Сколько у героя ячеек для оберегов, говорит пояс проверки: узлов, которые открывают их сами, он не берёт, хоть в плане они и есть."""
        build = dict(self.build(), tree={'phases': [{'id': 'start', 'nodes': [{'id': x} for x in ('spells18', 'charms8', 'spells19')]}]})
        with mock.patch.object(flaskplaces, 'cell_nodes', lambda cat: [{'id': 'charms8'}, {'id': self.NODES[1]}]):
            log = lp.trial_log(self.cat, self.camp, build, 'ru', self.steps[self.trials[0]], (), {self.trials[0]: self.NODES[:3]})
        self.assertEqual(re.findall(r'skill id: (\w+)', '\n'.join(log)), ['spells18', 'spells19', self.NODES[0], self.NODES[2]])

    def test_things_are_read_on_every_client(self):
        """Всё, что герой надевает и сравнивает с надетым, программа узнаёт на языке любого клиента игры. Ячейки оберегов она читает с пояса: у
        надетого их две, у найденного — одна."""
        itemcopy.use_catalog(self.cat)              # подписи копии на всех языках клиента: программа берёт их так же
        self.addCleanup(itemcopy.use_catalog, None)
        cells = {'crafted': 2, 'belt-less': 1}
        for client in (x['code'] for x in lp.i18n.languages()):
            words = itemtext.Client(self.cat, client)
            for name in (*lp.GEAR, *lp.FOUND, *lp.BESIDE, *lp.FULL):
                item = itemcopy.identify(self.cat, itemcopy.parse(lp.THINGS[name](words)))
                self.assertTrue(item.get('base_en'), (client, name))
                if name in cells:
                    self.assertEqual(itemstats.passport(self.cat, item)['stats'].get(flaskplaces.CELLS), cells[name], (client, name))

    def test_hero_grows_on_every_client(self):
        """Ещё уровень герою пробы даёт строка его же лога — на языке любого клиента игры: корейский пишет класс сразу за именем."""
        (self.root / 'logs').mkdir()
        hero = lp.Trial(0, self.root, self.root, None)
        for client in (x['code'] for x in lp.i18n.languages()):
            words = gamedata.log_msgs(self.cat)[client]['LevelUp']
            before, after = ('1 a [INFO Client 1] : ' + words.format(lp.HERO, 'Qz', n) for n in (41, 42))
            hero.log.write_text('2026/12/24 10:00:00 %s\n2026/12/24 10:00:09 1 a [INFO Client 1] : Qz\n' % before, encoding='utf-8')
            with self.subTest(client), mock.patch.object(hp, 'wait_state', lambda *a: True):
                hero.grow()
                self.assertEqual(hero.log.read_text(encoding='utf-8').splitlines()[-1][20:], after)

    def test_a_copied_thing_changes_the_file_once(self):
        """Вещь «в буфер обмена» пробы кладут одной записью: сторож программы смотрит время и размер файла, потом читает его, и вещь,
        положенную в два приёма, изредка брал дважды — ответ о прежней вещи сходил за ответ о новой. Глаз смотрит без передышки: за одну
        вещь файл меняется раз. После длинной вещи от неё ничего не остаётся."""
        clips, seen, done = clip.FileClipboard(self.root / 'clip.txt'), [], threading.Event()

        def look():
            while not done.is_set():
                now = clips.seq()
                if now not in seen[-1:]:
                    seen.append(now)
        with mock.patch.object(hp, 'wait_state', lambda *a: True):
            hp.lay(0, self.root, hp.ITEM.format(n=1000))
            eye = threading.Thread(target=look)
            eye.start()
            try:
                for i in range(60):
                    hp.lay(0, self.root, hp.ITEM.format(n=1001 + i))
                    time.sleep(0.005)
            finally:
                done.set()
                eye.join()
            self.assertLessEqual(len(seen), 61)
            for text in (hp.ITEM.format(n=1), hp.GEM, hp.RESOURCE, hp.JEWEL):
                hp.lay(0, self.root, text)
                self.assertEqual(clips.text().rstrip(), text.rstrip())
                self.assertEqual(itemcopy.parse(clips.text()), itemcopy.parse(text))
        # файл есть и до первой вещи: появись он вместе с ней, её взяли бы дважды
        (self.root / 'clip.txt').unlink()
        was = []
        with mock.patch.multiple(hp, answers=lambda *a: False, is_own=lambda *a: True, launch=lambda cmd, stdout, **k: stdout.close() or was.append(clips.seq()) or mock.Mock()), \
                mock.patch.object(hp.urllib.request, 'urlopen'):
            hp.start_server(hp.HERE, self.root, 1, self.root)
        self.assertEqual([x[1] for x in was], [seen[0][1]])

    def test_plan_of_the_former_game(self):
        """План написан для прежней версии игры: его целей в справочнике нет, и «Редактор» такой маршрут не запишет. Проверка чужими планами берёт
        его билд на маршруте шаблона: сроки — по его шагам, фильтры шагов — прежние, остальное — знак в знак. Сам план не тронут; верный берут
        как есть. Проверка языка читает слова автора, и подмены там нет."""
        new, kept = self.steps[:3], {'id': 'gone', 'name': 'Шаг, которого нет', 'zone': 'G1_1', 'filter': 'TrialAa1', 'filterName': 'Qx 1'}
        steps = [dict(s, filter='TrialAa2', filterName='Qx 2') if s['id'] == new[1] else s for s in self.camp['steps'][:3]]
        old = {'version': 1, 'id': 'campaign-old', 'title': 'Маршрут', 'steps': [*steps[:2], dict(kept, **{'filter': 'none'}), steps[2]],
               'goals': [{'id': 'boss-qz', 'ref': 'boss-qz', 'need': new[0]}]}
        text = json.dumps(dict(self.build(), routeId='campaign-old', goals=[
            {'id': 'a', 'kind': 'skill', 'title': 'Искра (Spark)', 'need': 'gone', 'until': new[2]}, {'id': 'b', 'kind': 'gem', 'part': 'level', 'title': '3',
             'for': 'a', 'need': new[0]}]), ensure_ascii=False).replace('"title": "3"', '"title":   "3"') + '\r\n\r\n'
        folder = self.root / 'plans' / 'qz'
        folder.mkdir(parents=True)
        (self.root / 'knowledge').mkdir()
        for name in ('landmarks.json', planlib.TEMPLATE):
            (self.root / 'knowledge' / name).write_bytes((ROOT / 'knowledge' / name).read_bytes())
        for name, words in (('plan.json', json.dumps({'version': 2, 'uid': '0a0b0c0d0e0f', 'route': 'route.json', 'build': 'build.json'})),
                            ('route.json', json.dumps(old, ensure_ascii=False)), ('build.json', text)):
            (folder / name).write_bytes(words.encode('utf-8'))
        was = {p.name: p.read_bytes() for p in folder.iterdir()}
        now = hp.for_this_game(self.root, self.root)
        self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, was)
        got = (now / 'plans' / 'qz' / 'build.json').read_bytes().decode('utf-8')
        self.assertEqual(got, text.replace('"need": "gone"', '"need": "%s"' % new[1]).replace('campaign-old', self.camp['id']))
        self.assertEqual(json.loads((now / 'plans' / 'qz' / 'route.json').read_text(encoding='utf-8')),
                         dict(self.camp, steps=[dict(s, filter='TrialAa2', filterName='Qx 2') if s['id'] == new[1] else s for s in self.camp['steps']]))
        self.assertEqual(hp.for_this_game(now, self.root), now)             # справочника рядом нет — судить не по чему
        (now / 'knowledge').mkdir()
        for name in ('landmarks.json', planlib.TEMPLATE):
            (now / 'knowledge' / name).write_bytes((ROOT / 'knowledge' / name).read_bytes())
        self.assertEqual(hp.for_this_game(now, self.root), now)             # этот — уже для неё
        for mod, args, odd in ((hp, ('--families', 'img'), 0), (lp, ('--data-root', str(ROOT), '--client', 'ru', '--langs', 'ru', '--upto', new[2]), 1)):
            with self.subTest(mod.__name__), mock.patch.object(hp, 'state', lambda *a: {'step': {'id': 'x'}, 'plans': {'current': 'x'}}):
                (_, route, build), said = self.check(mod, *args)
                self.assertEqual(len(landmarks.resolve(json.loads(route)['goals'], self.marks)[1]), odd)
                self.assertLessEqual({g['need'] for g in json.loads(build)['goals'] if g.get('need')}, {s['id'] for s in json.loads(route)['steps']})
                self.assertEqual('написан для прежней версии игры' in said, not odd)


def one_by_one(answers, asked=lambda: None):
    """Функция, которая отвечает answers по очереди, последним — и дальше; ошибку — бросает. asked — её позвали."""
    def answer(*args, **kw):
        asked()
        got = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(got, Exception):
            raise got
        return got
    return answer


class VerdictTest(unittest.TestCase):
    """Слово о виде и код выхода обеих проверок; сервер, Chrome и страница — подставные."""
    LATE = {'late': 'нет #app > .foot', 'ready': False, 'text': ''}

    def run_check(self, mod, args, views, asked=lambda: None, server=mock.DEFAULT, post=lambda *a: {'ok': True, 'plan': 'x'}):
        """Прогон проверки mod, которой виды отвечают views -> (код выхода, что сказано о видах, весь вывод)."""
        out, views = io.StringIO(), [dict({'text': 'Маршрут', 'late': '', 'ready': True}, **v) for v in views]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(mod, 'visit', one_by_one(views, asked)), \
                mock.patch.multiple(hp, create=True, start_server=server, DevTools=mock.DEFAULT, put_on=mock.DEFAULT,
                                    start_chrome=lambda out: (mock.Mock(), ''), post=post), contextlib.redirect_stdout(out):
            code = mod.main(['--out', tmp, '--port', '1', '--views', 'play', *args])
        text = out.getvalue()
        return code, [x.split(' play ')[1].strip() for x in text.splitlines() if ' play ' in x], text

    def hostile(self, *views):
        with tempfile.TemporaryDirectory() as empty:
            return self.run_check(hp, ('--families', 'img', '--project', empty), views)

    def test_hostile_pages(self):
        late = 'СТРАНИЦА НЕ ГОТОВА: ' + self.LATE['late']
        self.assertEqual(self.hostile({})[:2], (0, ['чисто']))
        # не прочитан хоть один вид — проверка не прошла; свой план героя (он первый) чужому это не прощает
        self.assertEqual(self.hostile({}, self.LATE)[:2], (2, [late]))
        self.assertEqual(self.hostile(self.LATE, {})[:2], (2, [late, 'чисто']))
        self.assertEqual(self.hostile(self.LATE)[:2], (2, [late, late]))
        # найденное на непрочитанном виде остаётся в отчёте
        code, words, _ = self.hostile({}, dict(self.LATE, hit='7'))
        self.assertEqual(code, 2)
        self.assertRegex(words[0], 'ПРОВАЛ .*' + late)
        self.assertEqual(self.hostile({}, {'hit': '7'})[0], 1)
        # страница упала и на своём плане: нарисована не вся, и чужому плану эту ошибку простят — значит, вид не прочитан
        self.assertEqual(self.hostile({'err': ['TypeError: x']})[:2],
                         (2, ['СТРАНИЦА НЕ ГОТОВА: ошибка страницы на плане героя: TypeError: x', 'чисто']))
        self.assertEqual(self.hostile({}, {'err': ['TypeError: x']})[0], 1)
        # пустое окно: и на своём плане нечего показать — «пусто», только на чужом — провал
        code, words, text = self.hostile({'text': ''})
        self.assertEqual((code, words), (0, ['пусто']))
        self.assertIn('пустых: 1', text)
        code, words, _ = self.hostile({}, {'text': ''})
        self.assertEqual(code, 1)
        self.assertRegex(words[0], 'ПРОВАЛ .*страница пуста')
        # правка своего плана обязана записаться, враждебный программа вправе не записать
        self.assertEqual(self.hostile({'unsaved': ['build: нельзя']}, {})[:2], (2, ['СТРАНИЦА НЕ ГОТОВА: build: нельзя', 'чисто']))
        self.assertEqual(self.hostile({}, {'unsaved': ['build: нельзя']})[:2], (0, ['чисто']))

    def test_gem_is_known_under_any_words(self):
        """Название камня в скобках программа узнаёт за словами каждого набора, и предела поля они не превышают."""
        route, build, groups = hostile.base()
        for family, data, *_ in hostile.text_plans(route, hp.with_skills(route, build), groups):
            made = json.loads(hp.named(data)['build'])
            self.assertEqual(planguard.problems(json.loads(data['route']), made), [], family)
            title = {g['id']: g['title'] for g in made['goals']}
            was = {g['id']: g['title'] for g in json.loads(data['build'])['goals']}
            for goal, name in (('qz-spectre', 'Spectre: Proba'), ('qz-support', 'Brutality I'), ('qz-old', 'Spark')):
                self.assertEqual(core.english_name(title[goal]), name, family)
                words = re.sub('[()]', '', was[goal])               # враждебные слова — все, что влезли в поле, без скобок
                self.assertEqual(title[goal], words[:200 - len(name) - 3] + ' (%s)' % name, family)

    def test_what_was_never_met(self):
        """Чего проверка искала и не нашла ни на одном виде, она называет, когда прошла все виды: слов там она не видела, и это не
        «чисто». Чего и при исправной проверке может не быть (RARE), она называет, но прошла. Враждебные планы — все при героях: убрать
        там нечего; у проверки языка план без героя есть."""
        self.need_plan()
        rare, walked = min(hp.RARE), '[data-cxrm]'
        views = [{'met': {'.a': True, '.b': False, '.c': False, rare: False}}, {'met': {'.b': False, '.c': True, rare: False}}]
        lang = ('--client', 'ru,en', '--langs', 'ru', '--project', str(ROOT))
        for mod, args, scenes in ((hp, ('--families', 'img', '--project', str(ROOT)), {}), (lp, lang, {'SCENES': (('', lp.SCENES[0][1][:1]),)})):
            for all_views, skip, code, said in (([v for v in mod.VIEWS if v[0] == 'play'], '', 2, ['.b', rare]), (mod.VIEWS, '', 0, []),
                                                ([v for v in mod.VIEWS if v[0] == 'play'], '.b', 0, [rare])):
                got = [{'met': {k: v for k, v in x['met'].items() if k != skip}} for x in views]
                with self.subTest(mod.__name__, said=said), mock.patch.multiple(mod, VIEWS=all_views, **scenes):
                    was, _, text = self.run_check(mod, args, got)
                    row = ' '.join(x for x in text.splitlines() if 'НЕ ВСТРЕТИЛОСЬ НИ РАЗУ' in x)
                    self.assertEqual((was, [x for x in ('.a', '.b', '.c', rare) if x in row]), (code, said))
            with self.subTest(mod.__name__, said=walked), mock.patch.multiple(mod, VIEWS=[v for v in mod.VIEWS if v[0] == 'play'], **scenes):
                was, _, text = self.run_check(mod, args, [{'met': {walked: False}}])
                self.assertEqual((was, walked in text), (2 if mod is lp else 0, True))

    def need_plan(self):
        if not (CATALOG / 'current.txt').is_file() or not planlib.scan(ROOT / 'plans'):
            self.skipTest('нет каталога данных игры или плана')

    def test_lang_pages(self):
        self.need_plan()
        args = ('--client', 'ru', '--langs', 'ru', '--project', str(ROOT))
        for view, code, words in (({}, 0, 'чисто'), (self.LATE, 2, 'СТРАНИЦА НЕ ГОТОВА: ' + self.LATE['late'])):
            self.assertEqual(self.run_check(lp, args, [view])[:2], (code, [words]))

    def test_page_stops_answering(self):
        """Страница замолчала, когда её собирали или открывали: вид не готов, а прогон идёт дальше."""
        def silent(method, url='', **kw):
            if url.startswith('http'):
                raise TimeoutError(method)
            return {}
        for call, js in ((lambda method, **kw: {}, ['', True, '', TimeoutError()]), (silent, [None])):
            dt = mock.Mock(events=[], js=one_by_one(js), call=call)
            self.assertTrue(hp.read_view(dt, 1, '/', 'play', '', '')['late'])

    def test_chrome_is_still_starting(self):
        """Файл порта ещё пишется, вкладка ещё не открыта: Chrome ждут, а не падают."""
        port = [PermissionError(13, 'занят'), '', '9222\n/devtools/browser/x']
        tabs = [io.BytesIO(b'[]'), io.BytesIO(b'[{"type": "page", "webSocketDebuggerUrl": "ws://x"}]')]
        with mock.patch.object(hp.subprocess, 'Popen'), mock.patch.object(hp.time, 'sleep'), \
                mock.patch.object(Path, 'is_file', return_value=True), mock.patch.object(Path, 'read_text', one_by_one(port)), \
                mock.patch.object(hp.urllib.request, 'urlopen', one_by_one(tabs)):
            self.assertEqual(hp.start_chrome(Path('x'))[1], 'ws://x')

    def test_code_is_not_a_name(self):
        """Код зоны в подсказке — не название из игры: переводить в нём нечего."""
        res = {'text': 'Town', 'attrs': ['Gebietscode im Spiel: G_Endgame_Town']}
        self.assertEqual([f['line'] for f in lp.wrong_words(res, 'de', {'Town': 'Stadt'})], ['Town'])

    def test_string_that_was_not_put_together(self):
        """«[object Object]», undefined, NaN, незаполненные {0} и %s, знаки HTML — вместо слова видна запись программы: находка на любом
        языке, и в подсказке узла на карте тоже. Чужих слов в них нет, вид сошёл бы за чистый."""
        for lang in ('ru', 'en', 'de'):
            for broken in ('[object Object]', 'undefined', 'NaN', '{0}', '%s', '%d', '&#39;', '&amp;', '<b>', '</span>', '<a href="#">'):
                for res in ({'text': '12 · %s · 5' % broken}, {'text': '', 'svg': ['Abyssal Ire\n' + broken]}, {'text': '', 'tips': ['12\t' + broken]}):
                    with self.subTest((lang, broken), where=list(res)[-1]):
                        self.assertEqual([(f['kind'], f['word']) for f in lp.wrong_words(res, lang, {})], [('broken', broken)])
        self.assertEqual(lp.wrong_words({'text': 'Object · {name} · 100% · % · 50%score · R&D; · a <3 > 2 & b;'}, 'en', {}), [])
        for lang, text, broken in (('ja', 'レベル%sまで', '%s'), ('ja', '合計%dの', '%d'), ('ko', '레벨NaN까지', 'NaN'), ('th', 'ระดับundefinedที่', 'undefined'),
                                   ('en', 'T%s', '%s'), ('en', 'Tundefined', 'undefined'), ('en', '+NaNs', 'NaN'), ('en', '%s14', '%s'),
                                   ('ja', '4%%s', '%s')):      # вплотную
            self.assertEqual([(f['kind'], f['word']) for f in lp.wrong_words({'text': text}, lang, {})], [('broken', broken)], text)

    def test_markup_of_the_game(self):
        """Несобранная разметка игры («[Rarity|nadirlik]») и её служебная вещь («[DNT-UNUSED] Ship», в таблицах языка — и без скобок) — находка
        на любом языке, хотя бы таблицы игры и звали так обычную вещь: «DNT-UNUSED Gladiator Arena (The Grand Arena)». В своей строке
        игра и сама ошибается: «[Rarity|nadirlik}» там — её слова, а целая разметка — недосмотр программы. Черта между словами — не она."""
        for line, word, own in (('Monster|adorados por', 'Monster|adorados', 1), ('15% [Rarity|nadirlik}', '[Rarity|nadirlik}', 1),
                                ('15% [Rarity|nadirlik]', '[Rarity|nadirlik]', 0), ('[DNT-UNUSED] Ship', '[DNT-UNUSED]', 0), ('[DNT] Ship', '[DNT]', 0),
                                ('DNT-UNUSED Ship', 'DNT-UNUSED', 0), ('DNT Ship', 'DNT', 0), ('船DNTの', 'DNT', 0), ('Playtest Slam', 'Playtest', 0)):
            for lang in ('en', 'de', 'ja'):
                for game, found in ((frozenset(), [word]), (frozenset({line}), [] if own else [word])):
                    for text in (line, '6) ' + line):
                        self.assertEqual([f['word'] for f in lp.wrong_words({'text': text}, lang, {}, game=game)], found, (lang, text))
        self.assertEqual(lp.wrong_words({'text': 'Ring | Belt · 1|2 · | · [Ring] · ADNT · DNTs · Playtests'}, 'en', {}), [])
        arena = 'DNT-UNUSED Gladiator Arena'
        found = lp.wrong_words({'text': '%s (The Grand Arena)' % arena}, 'de', lp.Named({'The Grand Arena': arena}))
        self.assertEqual([(f['kind'], f['word']) for f in found], [('broken', 'DNT-UNUSED')])

    def test_id_inside_a_phrase(self):
        """Код узла посреди фразы («узел «jewel_slot1969» стоит раньше соседей») — находка на любом языке. Подсказка из одних кодов у своего
        стата, код зоны и путь к файлу стоят нарочно."""
        text = ['Knoten „jewel_slot1969“ steht vor', 'spell_damage_+% chaos_damage_+%', 'Code: G_Endgame_Town', 'data/jewel_slot1969', 'to jewel_slot.json']
        for lang in ('en', 'de', 'ru'):
            found = lp.wrong_words({'text': '\n'.join(text)}, lang, {}, codes=frozenset({'LiquidEnvy'}))
            self.assertEqual([(f['kind'], f['word'], f['line']) for f in found if f['kind'] == 'broken'], [('broken', 'jewel_slot1969', text[0])], lang)
        glued = lp.wrong_words({'text': 'ノードjewel_slot1969が先'}, 'ja', {}, codes=frozenset({'LiquidEnvy'}))
        self.assertEqual([(f['kind'], f['word']) for f in glued], [('broken', 'jewel_slot1969')])

    def test_word_in_another_script(self):
        """По-русски, по-японски, по-корейски и по-тайски чужое слово видно по письму, хотя бы названием из игры оно и не было: «Kelari». Верно
        латиницей то, что так пишет перевод программы или сам клиент игры, пара в скобках, знак («II», «T13»), имя, которое дали люди."""
        game = {'ja': {'gems': {'Spark': 'スパーク'}, 'bases': {'Ruby': 'ルビー XL-7'}, 'stats': {'x': ['DPS #', 'Spark, Glow, Chill #']}},
                'de': {'gems': {'Arc Bolt': 'Bogen'}}}
        cat, said = {'areas': {'MapQz': {'name': 'Vastiri'}}, 'lang': game}, {'texts': {'Опыт (Magic)': 'Lv. up', 'Билд — Normal': 'ビルド'}}
        with mock.patch.object(lp.i18n, 'table', lambda lang: said), mock.patch.object(lp.gamedata, 'names_pack', lambda *a: None):
            ja, de = (lp.game_names(cat, lang, ()) for lang in ('ja', 'de'))
        for text, found in (('Kelari', ['Kelari']), ('外す: Kelari II · T13', ['Kelari']), ('「Crest Shield」を外す', ['Crest Shield']),
                            ('Kelari · Vahi', ['Kelari', 'Vahi']), ('(Kelari)', ['Kelari']), ('Vahi (Kelari)', ['Vahi', 'Kelari']), ('ケラリ (Kelari)', []),
                            ('スパーク (Spark)', []), ('Spark', ['Spark']), ('Spark, Glow, Chill 5', ['Spark']), ('Glow', ['Glow']), ('Arc Bolt', []),
                            ('Arc Boltの', []), ('Arc Bolts', ['Arc Bolts']), ('Arc Bolt Kelari', ['Kelari']), ('Spark Kelari', ['Spark Kelari']),
                            ('Vastiri', []), ('MapQz', []), ('ルビー XL-7', []), ('5 DPS', []), ('Lv. 14 · Normal', []),
                            ('T13 · F2 · x · IV · x5', []), ('PoE2 Runbook · Path of Exile', []), ('Nova · Novas', ['Novas']),
                            ('data/Kelari · Kelari.txt', []), ('Kelariを外す1/3', ['Kelari']), ('Kelari/Vahi', ['Kelari', 'Vahi']),
                            ('ゴミはbackup/removedに移動Kelari', ['Kelari']), ('ファイルKelari.jsonとVahi', ['Vahi']), ('C:\\Kelari\\…Vahiの中のNovas', ['Novas']),
                            ('https://kelari.ggのKelari', ['Kelari']), ('G_Endgame_Townへ行くKelari', ['Kelari'])):
            res, people = {'text': text}, ('Title', 'Nova')
            self.assertEqual([f['word'] for f in lp.wrong_words(res, 'ja', ja, people=people)], found, text)
            self.assertEqual([f['word'] for f in lp.wrong_words(res, 'de', de, people=people) if f['kind'] == 'latin'], [], text)
        self.assertEqual([f['kind'] for f in lp.wrong_words({'text': 'Kelari · Spark'}, 'ja', ja)], ['name', 'latin'])
        codes = {'text': 'LiquidEnvy\nfoci_damage_+%_final'}         # код названия — уже находка, код свойства — стоит нарочно
        self.assertEqual([f['kind'] for f in lp.wrong_words(codes, 'ja', ja, codes=frozenset({'LiquidEnvy'}))], ['broken'])
        self.assertEqual(lp.wrong_words({'text': 'Kelari\nNormal Kelari'}, 'ja', ja, allow=('Kelari',)), [])

    def test_clean_page_in_another_script(self):
        """Строки, которые страница пишет верно, чужих букв не дают: весь перевод программы, местные имена, свойства и «О программе»."""
        cat, geos = gamedata.load(CATALOG), [json.loads((hp.HERE / 'static' / f).read_text(encoding='utf-8')) for f in ('tree.json', 'atlas.json')]
        for lang in lp.OTHER:
            names, tab = lp.game_names(cat, lang, geos), lp.i18n.table(lang if lang != lp.i18n.SOURCE else 'en') or {}
            lines = [str(x) for part in ('texts', 'plan') for pair in (tab.get(part) or {}).items() for x in pair[lang != lp.i18n.SOURCE:][:1]]
            lines += [*lp.ABOUT, *names.locals, *(x for x in names if names[x] == x), *(x for v in cat['lang'][lang]['stats'].values() for x in v)]
            self.assertGreater(len(lines), 5000, lang)
            found = lp.wrong_words({'text': '\n'.join(x.replace('\n', ' ') for x in lines)}, lang, names)
            self.assertEqual([f for f in found if f['kind'] == 'latin'], [], lang)

    def test_words_of_the_item_itself(self):
        """Имя предмета и строка его свойства, с разбросом числа и без него, словами клиента — в счёт. Название записи плана, которое отказ
        пишет, как оно записано, — нет."""
        text = ['Волшебный Гремящий скипетр', 'schon da: +33 к максимуму здоровья', '+33(33-41) к максимуму здоровья', 'Schritt „Серый лес“ fehlt']
        self.assertEqual([f['word'] for f in lp.wrong_words({'text': '\n'.join(text)}, 'de', {}, own={'Серый лес'})],
                         ['Волшебный Гремящий скипетр', 'к максимуму здоровья', 'к максимуму здоровья'])

    def test_words_of_every_copied_thing(self):
        """Проверка узнаёт на чужой странице любые слова вещей, которые копирует: имя волшебной, строку свойства, вставки и зачарования."""
        words, lines = itemtext.Client(gamedata.load(CATALOG), 'ru'), 0
        for name in (*lp.GEAR, *lp.FOUND, *lp.BESIDE, *lp.FULL):
            rows = lp.THINGS[name](words).splitlines()
            for line in ([rows[2]] if rows[1].endswith(words.rarities['magic']) else []) + [b for a, b in zip(rows, rows[1:]) if a.startswith('{')] + [
                    x for x in rows if x.endswith((' (rune)', ' (enchant)'))]:
                lines += 1
                self.assertTrue(lp.wrong_words({'text': line}, 'de', {}), (name, line))
        self.assertGreater(lines, 40)

    def test_english_name_in_the_tooltip(self):
        """Английское название в подсказке местного — пара «Местное (English)»: не в счёт. В подсказке другого слова — в счёт."""
        res = {'text': '', 'tips': ['Erhabene Sphäre\tExalted Orb', 'Preis\tExalted Orb']}
        self.assertEqual([(f['word'], f['where']) for f in lp.wrong_words(res, 'de', {'Exalted Orb': 'Erhabene Sphäre'})], [('Exalted Orb', 'attrs')])
        res = {'text': '', 'tips': ['Сферы возвышения\tExalted Orb', 'Сфера возвышения\tExalted Orb']}      # «шанс у Сферы…»
        self.assertEqual(lp.wrong_words(res, 'ru', {'Exalted Orb': 'Сфера возвышения'}), [])

    def test_english_name_under_the_local_one(self):
        """Английское название второй строкой под местным (окно F2: «Укус гадюки» / «Viper's Bite · новое») — та же пара: не в счёт.
        Под другим словом — в счёт. И строка под местным названием, которая ему не вторая, — в счёт."""
        for over, mark, found in (('Укус гадюки', lp.UNDER, []), ('Покров', lp.UNDER, ["Viper's Bite"]), ('Укус гадюки', '', ["Viper's Bite"])):
            res = {'text': over + '\n' + mark + "Viper's Bite · новое · 14 уровень"}
            self.assertEqual([f['word'] for f in lp.wrong_words(res, 'ru', {"Viper's Bite": 'Укус гадюки'})], found, over)
        # окно F2 пишет имя камня с маленькой буквы или с большой — в какой таблице игры его нашло
        gem = lp.Named({"Viper's Bite": 'Укус гадюки'})
        gem.gems = {"Viper's Bite": {'Укус гадюки'}}
        for over, found in (('Укус гадюки', []), ('Укус Гадюки', []), ('Укус', ["Viper's Bite"])):
            res = {'text': '%s\n%sViper\'s Bite · 1 → 14' % (over, lp.GEM)}
            self.assertEqual([f['word'] for f in lp.wrong_words(res, 'ru', gem, ore=True)], found, over)
        # списки и карточка узла «Редактора»: у местного — метка или пояснение, перед английским — что это за узел
        for over, line, found in (('Укус гадюки · уже шаг «Лес»', "Viper's Bite · Акт 1", False), ('Укус гадюки (яд)', "Viper's Bite", False),
                                  ('Укус гадюки', "Атлас · значимый · Viper's Bite", False), ('уже в плане: Укус гадюки', "Viper's Bite", True),
                                  ('Укус гадюки · 65 уровень', "с 65 уровня · Viper's Bite", True), ('Укус гадюки', "Viper's Bite · Viper's Bite", False),
                                  ('Укус гадюкина', "Viper's Bite", True), ('Укус гадюки', "после Viper's Bite", True)):
            res = {'text': over + '\n' + lp.UNDER + line}
            self.assertEqual(bool(lp.wrong_words(res, 'ru', {"Viper's Bite": 'Укус гадюки'})), found, res)

    def test_one_english_name_of_two_things(self):
        """«Convalescence» — и узел («Выздоровление»), и камень («Оздоровление»): в списке над английским верно любое из двух, а в окне F2 —
        только имя камня, второй строкой английское или в скобках. Так и по каталогу, на каждом языке, где такие названия есть."""
        geos = [json.loads((hp.HERE / 'static' / f).read_text(encoding='utf-8')) for f in ('tree.json', 'atlas.json', 'ascendancy.json')]
        cat, seen = gamedata.load(CATALOG), 0
        for lang in ('ru', 'de', 'fr', 'ja', 'th'):
            names = lp.game_names(cat, lang, geos)
            for en, gem in names.gems.items():
                other = sorted(x for x in names.of(en) - {en} if x.lower() not in {y.lower() for y in gem})
                if not other or not lp.RE_PHRASE.fullmatch(en):
                    continue
                seen += 1

                def found(text, ore):
                    return en in [f['word'] for f in lp.wrong_words({'text': text}, lang, names, ore=ore)]
                for local in (*gem - {en}, *other, 'Qz'):
                    for text in ('%s\n%s%s · 4 → 14' % (local, lp.GEM, en), '%s\n%s%s' % (local, lp.GEM, en), '+ %s (%s)' % (local, en),
                                 '%s (%s) · 4 → 14' % (local, en), 'Qz (Qz) + %s (%s)' % (local, en)):
                        self.assertEqual(found(text, True), local not in gem, (lang, text))
                    tip, foreign = lp.wrong_words({'text': '', 'tips': ['%s\t%s' % (local, en)]}, lang, names), local == 'Qz' and names.get(en, en) != en
                    self.assertEqual(en in [f['word'] for f in tip], foreign, (lang, local, en))
                    for text in ('%s\n%s%s · Qz' % (local, lp.UNDER, en), '+ %s (%s)' % (local, en)):      # которой из двух вещей, видно не всюду
                        self.assertEqual(found(text, False), foreign, (lang, text))
                self.assertEqual(found('+ ' + en, True), en not in gem, (lang, en))
        self.assertGreater(seen, 50)

    def test_name_that_the_client_left_english(self):
        """Клиент перевёл узел «Decay», а камень с тем же названием — нет, или наоборот. Английское тогда верно и одно, в каком бы порядке
        таблицы ни стояли, — но не в окне F2 и не у узла на карте: там сверяется имя этой вещи."""
        for gem, other in (('Decay', 'Verfall'), ('Moder', 'Decay')):
            cat = {'lang': {'de': {'gems': {'Decay': gem}, 'gemsOther': {'Decay': ['Fäule']}}}}
            for part, pack in (('bases', {}), ('gems', {'names': {'Decay': other}})):
                here = dict(cat, lang={'de': dict(cat['lang']['de'], **({'bases': {'Decay': other}} if part == 'bases' else {}))})
                with mock.patch.object(lp.i18n, 'table', lambda lang: {}), mock.patch.object(lp.gamedata, 'names_pack', lambda *a: pack):
                    names = lp.game_names(here, 'de', ())

                def found(text, **kw):
                    return [(f['word'], f['want']) for f in lp.wrong_words(text if isinstance(text, dict) else {'text': text}, 'de', names, **kw)]
                self.assertEqual(found('Decay'), [], names)
                wrong = [('Decay', ' / '.join(sorted({gem, 'Fäule'})))]
                self.assertEqual(found('+ Decay', ore=True), [] if gem == 'Decay' else wrong)
                self.assertEqual(found('+ Fäule (Decay)', ore=True), [])            # другая запись того же камня
                for local in ('Verfall', 'UrFäule'):
                    self.assertEqual(found('+ %s (Decay)' % local, ore=True), wrong)
                self.assertEqual(found({'text': '', 'nodes': ['Decay']}, nodes={'Decay': {'Verfall'}}), [('Decay', 'Verfall')])
        with mock.patch.object(lp.i18n, 'table', lambda lang: {}), mock.patch.object(lp.gamedata, 'names_pack', lambda *a: {}):
            names = lp.game_names({'lang': {'de': {'gems': {'Decay': 'Moder'}, 'gemsOther': {'Decay': ['Fäule', 'Decay']}}}}, 'de', ())
        for text, wrong in (('Fäule (Decay)', 0), ('Fäule\n%sDecay' % lp.UNDER, 0), ('Moder (Decay)', 0), ('Qz (Decay)', 1), ('Decay', 1)):
            self.assertEqual(len(found(text)), wrong, text)            # другая запись камня: рядом с её именем английское верно, одно — нет

    def test_other_name_of_a_base(self):
        """Две записи одной базы клиент зовёт по-разному: предмет в окне назван именем, что стоит на нём, — рядом с английским верно
        любое из двух. Имя другой вещи — нет."""
        cat = {'lang': {'de': {'bases': {'Shrine Sceptre': 'Altarzepter'}, 'basesOther': {'Shrine Sceptre': {'Schreinzepter': ['a'], 'Schreinzepters': []}}}}}
        with mock.patch.object(lp.i18n, 'table', lambda lang: {}), mock.patch.object(lp.gamedata, 'names_pack', lambda *a: {}):
            names = lp.game_names(cat, 'de', ())
        for local, wrong in (('Altarzepter', 0), ('Schreinzepter', 0), ('Schreinzepters', 0), ('Steinzepter', 1)):
            for text in ('%s (Shrine Sceptre)', '%s\n' + lp.UNDER + 'Shrine Sceptre'):
                self.assertEqual(len(lp.wrong_words({'text': text % local}, 'de', names)), wrong, local)

    def test_gem_with_a_monster_inside(self):
        """Имя камня с монстром игра собирает по шаблону: «Schemen: Eiferer» — «Spectre: Zealot». Верно оно целиком, частями не
        сверяется; одно английское — в счёт."""
        cat, pack = {'lang': {'de': {'gems': {'Spectre: {0}': 'Schemen: {0}'}}}}, {'names': {'Zealot': 'Eiferer', 'Spectre': 'Gespenst'}}
        with mock.patch.object(lp.i18n, 'table', lambda lang: {}), mock.patch.object(lp.gamedata, 'names_pack', lambda *a: pack):
            names = lp.game_names(cat, 'de', ())
        for text, ore, found in (('Schemen: Eiferer\n%sSpectre: Zealot · 1 → 14' % lp.GEM, True, []), ('Schemen: Eiferer (Spectre: Zealot)', True, []),
                                 ('Schemen: Eiferer\n%sSpectre: Zealot · 14' % lp.UNDER, False, []), ('Schemen: Eiferer\n(Spectre: Zealot)', False, []),
                                 ('Eiferer\n%sSpectre: Zealot' % lp.GEM, True, ['Spectre: Zealot']), ('+ Eiferer (Spectre: Zealot)', True, ['Spectre: Zealot']),
                                 ('Spectre: Zealot', True, ['Spectre: Zealot']), ('Spectre: Zealot', False, ['Spectre', 'Zealot']),
                                 ('Schemen: Qz\n%sSpectre: Qz' % lp.GEM, True, []), ('Schemen: Qz\n%sSpectre: Zealot' % lp.GEM, True, ['Spectre: Zealot'])):
            self.assertEqual([f['word'] for f in lp.wrong_words({'text': text}, 'de', names, ore=ore)], found, text)

    def test_local_name_that_is_english_for_another(self):
        """«Ricochet I» французского клиента — камень «Chain I», а по-английски так зовут другой. Рядом со своим английским, в строке или
        строкой ниже, — верно, само по себе — в счёт."""
        names = lp.Named({'Ricochet I': 'Rebond I', 'Chain I': 'Ricochet I'})
        for text, found in (('+ Ricochet I (Chain I)', []), ('Ricochet I (Chain I) + Ricochet I (Chain I)', []), ('Ricochet I\n(Chain I)', []),
                            ('Ricochet I', ['Ricochet I']), ('Ricochet I\n(Qz)', ['Ricochet I']), ('Ricochet I (Qz)', ['Ricochet I']),
                            ('Ricochet I\nQz\n(Chain I)', ['Ricochet I', 'Chain I']), ('Ricochet I (Chain I), Ricochet I', ['Ricochet I'])):
            self.assertEqual([f['word'] for f in lp.wrong_words({'text': text}, 'fr', names)], found, text)
        # строкой ниже — и между нажатиями, где строки лежат парами
        res = {'text': '', 'before': {'text': ['Qz\nRicochet I', 'Ricochet I\n(Chain I)']}}
        self.assertEqual(lp.wrong_words(res, 'fr', names), [])
        self.assertEqual(len(lp.wrong_words({'text': '', 'before': {'text': ['Qz\nRicochet I']}}, 'fr', names)), 1)

    def test_english_in_brackets(self):
        """«Местное (English)» — пара, когда перед скобкой местное имя той же вещи: целиком, у него бывают и свои скобки. Под чужим
        названием, под частью своего и само по себе английское в скобках — в счёт."""
        orb, great = 'Erhabene Sphäre', '宝飾職人のオーブ (上級)'
        names = lp.Named({'Exalted Orb': orb, "Greater Jeweller's Orb": great, 'Boots': 'Stiefel', 'Armour': 'Rüstung'})
        for text, found in ((orb + ' (Exalted Orb)', []), ('2 × %s (Exalted Orb) · 14' % orb, []), (orb + '\n(Exalted Orb)', []),
                            ("%s (Greater Jeweller's Orb)" % great, []), ('Stiefel · Rüstung (Boots · Armour)', []), ('STIEFEL (Boots, 14)', []),
                            ('Qz (Exalted Orb)', ['Exalted Orb']), ('(Exalted Orb)', ['Exalted Orb']), ('Ur%s (Exalted Orb)' % orb, ['Exalted Orb']),
                            ('Ur%s · Qz (Qz · Exalted Orb)' % orb, ['Exalted Orb']), ('Stiefel · Qz (Boots · Armour)', ['Armour']),
                            ("宝飾職人のオーブ (Greater Jeweller's Orb)", ["Greater Jeweller's Orb"]), (orb + ' (Qz) Exalted Orb', ['Exalted Orb']),
                            ('Exalted Orb (%s)' % orb, ['Exalted Orb']), ('%s (Exalted Orb) · Rüstung (Boots)' % orb, ['Boots'])):
            self.assertEqual([f['word'] for f in lp.wrong_words({'text': text}, 'de', names)], found, text)

    def test_name_beside_a_word_of_the_game(self):
        """Рядом с английским стоит и слово игры, которое названием вещи не бывает: класс предмета во множественном числе, защита базы,
        монета в падеже. Пара верна, а само по себе английское — в счёт, как и раньше."""
        cat, geos = gamedata.load(CATALOG), [json.loads((hp.HERE / 'static' / f).read_text(encoding='utf-8')) for f in ('tree.json', 'atlas.json')]
        for lang in ('ru', 'de', 'ja', 'th'):
            names, layer = lp.game_names(cat, lang, geos), cat['lang'][lang]
            pairs = [(loc, en) for loc, en in layer['classes'].items()] + [(x['name'], lp.core.english_name(x['title'])) for x in lp.coins.options(cat, lang)]
            pairs += [x for one, two in zip(lp.buildplan.kinds(cat, lang), lp.buildplan.kinds(cat, 'en'))
                      for x in zip(one['label'].split(' / '), two['label'].split(' / '))]
            judged = [(loc, en) for loc, en in pairs if {**names.alone, **names}.get(en, en) != en and lp.RE_PHRASE.fullmatch(en)]
            self.assertGreater(len(judged), 10, lang)
            self.assertGreater(len({en for _, en in judged} - set(names)), 3, lang)         # и те, что названием вещи не бывают: «Body Armours»
            for loc, en in judged:
                self.assertEqual(lp.wrong_words({'text': '%s (%s)' % (loc, en)}, lang, names), [], lang)
                for text in ('Qz (%s)' % en, en):
                    self.assertEqual([f['word'] for f in lp.wrong_words({'text': text}, lang, names)], [en], (lang, text))

    def test_pair_names_the_same_thing(self):
        """Рядом с английским — имя другой вещи: «Brutalität II» над «Brutality I», а «Zeitverlorener Rubin» длиннее, чем «Rubin» у «Ruby»."""
        names = lp.Named({'Brutality I': 'Brutalität I', 'Brutality II': 'Brutalität II', 'Ruby': 'Rubin', 'Armour': 'Rüstung'})
        names.locals = frozenset({*names.values(), 'Zeitverlorener Rubin'})
        for text, found in (('Brutalität I (Brutality I)', []), ('Brutalität II (Brutality II)', []), ('Brutalität II (Brutality I)', ['Brutality I']),
                            ('Brutalität I · Rüstung (Brutality I · Armour)', []), ('Brutalität II · Rüstung (Brutality I · Armour)', ['Brutality I']),
                            ('Brutalität III (Brutality I)', ['Brutality I']), ('Rubin (Ruby)', []), ('Roter Rubin (Ruby)', []),
                            ('Zeitverlorener Rubin (Ruby)', ['Ruby'])):
            self.assertEqual([f['word'] for f in lp.wrong_words({'text': text}, 'de', names)], found, text)
        self.assertEqual(lp.wrong_words({'text': 'Zeitverlorener Rubin (Ruby)'}, 'de', names, allow=('Ruby',)), [])

    def test_names_in_a_list(self):
        """Названия через запятую узнаны по одному, самым длинным куском: «Weapon Mastery: Ruin» — одно, со своим двоеточием."""
        names = {'A Solid Plan': 'Fester Plan', 'Weapon Mastery: Ruin': 'Waffen: Ruin', 'Ruin': 'Verderben', 'Ancient Ruin': 'Alte Ruine'}
        for text, found in (('A Solid Plan, Weapon Mastery: Ruin', ['A Solid Plan', 'Weapon Mastery: Ruin']), ('Qz, Ruin', ['Ruin']), ('Qz Ruin', []),
                            ('Weapon Mastery: Ruin, Qz', ['Weapon Mastery: Ruin']), ('Ancient Ruin: Ring', ['Ancient Ruin']), ('Weapon Mastery: Qz', []),
                            ('Qz/Ruin', ['Ruin']), ('data/Ruin', [])):
            self.assertEqual([f['word'] for f in lp.wrong_words({'text': text}, 'de', names)], found, text)

    def test_title_of_the_plan(self):
        """Название плана дал автор: «HC SSF · Assassin» — не класс героя. Рядом с ним и само по себе «Assassin» — класс."""
        title, names = 'HC SSF · Assassin', {'Assassin': 'Assassine'}
        for text, found in ((title, []), (title + ' — Runbook', []), (title + ' · Assassin', ['Assassin']), ('Assassin', ['Assassin'])):
            self.assertEqual([f['word'] for f in lp.wrong_words({'text': text}, 'de', names, people=(title, 'Proba'))], found, text)
        self.need_plan()
        trial = lp.Trial(0, Path(), ROOT, None)
        args = ('--client', 'ru', '--langs', 'ja', '--project', str(ROOT), '--views', 'review')
        for text, code in ((' · '.join(trial.people()), 0), ('Kelari', 1)):
            self.assertEqual(self.run_check(lp, args, [{'text': text}])[0], code, text)

    def test_name_that_is_not_a_plain_phrase(self):
        """«Sic 'Em», «You can't scare me anymore!» — со своими знаками, в корейских кавычках — с чужим, «Arc» — в три буквы: название
        узнано целиком."""
        gems = {"Sic 'Em": 'Fass!', "You can't scare me anymore!": 'Keine Angst mehr!', "Viper's Bite": 'Vipernbiss', 'Arc': 'Lichtbogen'}
        cat = {'lang': {'de': {'gems': gems}}}
        with mock.patch.object(lp.i18n, 'table', lambda lang: {}), mock.patch.object(lp.gamedata, 'names_pack', lambda *a: {}):
            names = lp.game_names(cat, 'de', ())
        for en, loc in gems.items():
            for text in (en, '14 · %s · 5' % en, '‘%s’' % en, '„%s“' % en, 'Qz (%s)' % en):
                self.assertEqual([f['word'] for f in lp.wrong_words({'text': text}, 'de', names)], [en], text)
            self.assertEqual(lp.wrong_words({'text': '%s\n%s (%s)' % (loc, loc, en)}, 'de', names), [])
        self.assertEqual(lp.wrong_words({'text': "Sic 'Emil"}, 'de', names), [])

    def test_code_of_a_thing(self):
        """Вместо названия — код вещи («LiquidEnvy») или класса («AssassinCoin»): находка на любом языке. Слова с большой буквой внутри,
        которые не коды, коды в пути к файлу и строки самой игры — не в счёт."""
        cat = gamedata.load(CATALOG)
        codes = lp.thing_codes(cat)
        self.assertTrue({'LiquidEnvy', 'AssassinCoin'} <= codes)
        self.assertFalse([x for x in codes if not re.search('[a-z][A-Z]', x)])
        line = 'Coin (AssassinCoin) · PoisonShadow · data/LiquidEnvy · LiquidEnvy/data · LiquidEnvy.json · LiquidEnvy.'
        for lang in ('en', 'de'):
            found = [(f['kind'], f['word']) for f in lp.wrong_words({'text': line}, lang, {}, codes=codes)]
            self.assertEqual(found, [('broken', 'AssassinCoin'), ('broken', 'LiquidEnvy')])
            self.assertEqual(lp.wrong_words({'text': line}, lang, {}, codes=codes, game=frozenset({line})), [])
        self.assertEqual([f['word'] for f in lp.wrong_words({'text': 'コインAssassinCoinの'}, 'ja', {}, codes=codes)], ['AssassinCoin'])
        self.need_plan()
        args = ('--client', 'ru', '--langs', 'en', '--project', str(ROOT), '--views', 'review')
        for text, code in (('Liquid Envy', 0), ('LiquidEnvy', 1)):
            self.assertEqual(self.run_check(lp, args, [{'text': text}])[0], code, text)

    def test_answer_about_a_resource(self):
        """Имя камня сверяется с именами камней на каждом виде, где окно F2 отвечает о ресурсе, и только на них. Ответ, который не назвал
        ни одного умения, — отказ: о названиях камней он ничего не говорит, и если таковы все, это не «чисто»."""
        self.need_plan()
        names = lp.game_names(gamedata.load(CATALOG), 'de', ())
        en, local = next((en, x) for en, gem in names.gems.items() for x in sorted(names.of(en) - gem - {en}) if lp.RE_PHRASE.fullmatch(en))
        for view, code in (('ov=answer:links', 1), ('ov=answer:exalt', 1), ('ov=answer:support', 1), ('ov=gem:links', 1), ('ov=answer:normal', 0),
                           ('craft:normal', 0)):
            args = ('--client', 'ru', '--langs', 'de', '--project', str(ROOT), '--views', view)
            with mock.patch.multiple(lp.Trial, dress=mock.DEFAULT, learn=mock.DEFAULT):
                self.assertEqual(self.run_check(lp, args, [{'text': '+ %s (%s)' % (local, en)}])[0], code, view)
        gems = [v for v in lp.VIEWS if v[0].startswith('ov=gem:')]
        self.assertEqual([v[3] for v in gems], list(lp.GEMS))
        args = ('--client', 'ru', '--langs', 'de', '--project', str(ROOT), '--views', ','.join(v[0] for v in gems))
        skill = 'Qz\n%s1 → 14' % lp.GEM
        for texts, code, dumb in ((['Qz'], 2, 4), (['Qz', skill, 'Qz', 'Qz'], 0, 3), ([skill], 0, 0)):
            with mock.patch.multiple(lp, VIEWS=gems, SCENES=(('', gems),)):
                was, _, text = self.run_check(lp, args, [{'text': x} for x in texts])
            self.assertEqual((was, text.count('умение не названо'), lp.SKILL in text), (code, dumb, code == 2), texts)

    def test_hostile_answer_names_the_skill(self):
        """Окно F2 с камнем обязано назвать умение плана, и своего, и враждебного: в отказе слов плана нет, и вид ничего не говорит."""
        for own, foreign, code, late in ((hp.SPECTRE, hp.SPECTRE, 0, 0), ('Qz', hp.SPECTRE, 2, 1), (hp.SPECTRE, 'Qz', 2, 1), (None, None, 2, 2)):
            with mock.patch.object(hp, 'ask', one_by_one([(own, ''), (foreign, '')])), tempfile.TemporaryDirectory() as empty:
                args = ('--families', 'img', '--project', empty, '--views', 'ov=answer:gem')
                was, _, text = self.run_check(hp, args, [{}])
            self.assertEqual((was, text.count('окно не назвало умения плана')), (code, late))

    def test_answer_does_not_outlive_its_view(self):
        """«Игра» с умениями на втором языке — без ответа на камень, скопированный на первом: он стоит минуту, и слова вида зависели бы от
        скорости машины."""
        self.need_plan()
        did, last = [], {'step': {'id': lp.bundled(ROOT)[0]['steps'][-1]['id']}, 'holders': []}
        with mock.patch.object(hp, 'state', lambda *a: last):
            self.run_check(lp, ('--client', 'ru', '--langs', 'de,fr', '--project', str(ROOT), '--views', 'play:skills,ov=gem:spirit'), [{}] * 4,
                           lambda: did.append('вид'), post=lambda port, path, body: did.append(body) or {'ok': True})
        before = [did[i - 1] for i, x in enumerate(did) if x == 'вид']
        self.assertEqual([x == {'wear': {'drop': True}} for x in before], [True, False, True, False])

    def test_english_name_inside_the_local_one(self):
        """Своё название бывает с английским внутри: «Saphira, die Schreckensgemahlin» немецкого клиента. Само английское — в счёт, и
        когда у другой вещи местное название такое же."""
        names = {'Saphira': 'Saphira, die Schreckensgemahlin', 'Rage': 'Wut', 'Fury': 'Rage'}
        text = 'Saphira, die Schreckensgemahlin\nSaphira\nDort: Saphira\nRage'
        self.assertEqual([f['line'] for f in lp.wrong_words({'text': text}, 'de', names)], ['Saphira', 'Dort: Saphira', 'Rage'])

    def test_words_of_the_plan_in_its_fields(self):
        """В правке поле показывает слова автора, как они записаны в плане: не в счёт. Те же слова вне поля и чужие в поле — в счёт."""
        res = {'text': 'Дерево', 'fields': ['Дерево', 'Атлас']}
        self.assertEqual([(f['where'], f['word']) for f in lp.wrong_words(res, 'de', {}, said={'Дерево'})], [('text', 'Дерево'), ('fields', 'Атлас')])
        # название из игры поле показывает переведённым и тогда, когда в плане оно записано по-английски
        self.assertEqual(len(lp.wrong_words({'fields': ['Decay', 'Qz']}, 'de', {'Decay': 'Verfall'}, said={'Decay', 'Qz'})), 1)

    def test_words_of_the_plan_on_every_view(self):
        """Слова плана в полях не в счёт на каждом виде правки, а не на первом. Не в счёт те, которым у программы перевода нет: название
        зоны в поле обязано быть на языке страницы."""
        self.need_plan()
        cat = lp.gamedata.load(CATALOG)
        said = [lp.Trial(0, Path('x'), ROOT, None).said(cat, lang) for lang in ('de', 'ru')]
        names = {x for x in lp.strings(lp.bundled(ROOT)[0]) if x in cat['lang']['ru']['areas'].values()}
        self.assertTrue(names)
        self.assertEqual((names & said[0], names - said[1]), (set(), set()))
        word = next(x for x in sorted(said[0]) if lp.RE_CYR.search(x))
        args = ('--client', 'ru', '--langs', 'de', '--project', str(ROOT), '--views', 'edit#build,edit#route,edit#other')
        with mock.patch.object(hp, 'state', return_value={'plans': {'current': 'x'}}):
            for fields, code in (([word], 0), ([word, 'Чужое'], 1), ([word, min(names)], 1)):
                self.assertEqual(self.run_check(lp, args, [{'text': 'Route', 'fields': fields}])[0], code, fields)
            # без правки поле показывает план переведённым: слово плана в нём — такая же находка, как на странице
            self.assertEqual(self.run_check(lp, (*args[:-1], 'admin#other'), [{'text': 'Route', 'fields': [word]}])[0], 1)

    def test_stone_is_waited_out(self):
        """После вида камня карты, любого, следующая «Игра» ждёт, пока окно камня с неё уйдёт. Остальным видам ждать нечего."""
        self.need_plan()
        stones = [v[0] for _, scene in lp.SCENES for v in scene if v[3] in lp.STONE]
        self.assertEqual(len(stones), len(lp.STONE))
        for stone in stones:
            slept, args = [], ('--client', 'ru', '--langs', 'ru', '--project', str(ROOT), '--views', 'play:worn,%s,craft:normal,play:maps' % stone)
            with mock.patch.multiple(lp.Trial, dress=mock.DEFAULT, maps=mock.DEFAULT), \
                    mock.patch.multiple(lp.time, sleep=slept.append, monotonic=lambda: 100.0):
                self.assertEqual(self.run_check(lp, args, [{}])[0], 0)
            self.assertEqual(slept, [0, lp.STONE_STAYS], stone)

    def test_hero_that_was_refused(self):
        """Программа не приняла хоть одно из того, что герой взял, — умение плана, его камень поддержки, камень в умение жезла: на видах этого
        не будет, и проверка не состоялась. Две цели об одном умении программа вправе свести в одну. Нет в плане камней поддержки — из
        каталога; места для жезла нет — так и сказано."""
        self.need_plan()
        goals = [{'id': 'a', 'kind': 'skill', 'title': 'Искра (Spark)'}, {'id': 'b', 'kind': 'skill', 'title': 'Искра (Spark)'},
                 {'id': 'c', 'kind': 'skill', 'title': 'Инфекция (Contagion)'}, {'id': 's', 'kind': 'support', 'title': 'Сборище (Muster)'}]
        route = lp.bundled(ROOT)[0]

        def parts(*ids):
            return [{'key': 'x', 'next': {'id': i, 'title': 'камень ' + i}} for i in ids] + [{'key': 'level', 'next': {'id': 'level'}}]
        orb = {'socks': {'by': 'orb'}, 'base': {'have': 1}}
        now = {'step': {'id': route['steps'][-1]['id']}, 'itemSkills': [{'skill': 'Qz Skill'}], 'holders': [
            dict(orb, parts=parts('p0')), dict(orb, parts=parts('p1', 'p2', 'p3')), dict(orb, base={}, parts=parts('p5', 'p6', 'p7', 'p8')),
            dict(orb, socks=None, parts=parts('p9', 'pa', 'pb', 'pc'))]}
        for no, more, worn, said in (((), goals, True, ''), (('b',), goals, True, ''), (('a',), goals, True, ''), (('a', 'b'), goals, True, 'Spark'),
                                     (('c',), goals, True, 'Contagion'), (('p2',), goals, True, 'камень p2'), (('Сборище (Muster)',), goals, True, ''),
                                     (('Сборище (Muster)', 'Brutality I'), goals, True, 'камень в умение жезла'), ((), goals[:3], True, ''),
                                     (('Brutality I',), goals[:3], True, 'камень в умение жезла'), (('Brutality I',), goals[:3], False, '')):
            did, out = [], io.StringIO()

            def post(port, path, deed):
                did.append(deed.get('goal') or deed['socket']['support'])
                self.assertEqual(deed.get('socket', {}).get('skill', 'Qz Skill'), 'Qz Skill')
                return {'ok': did[-1] not in no}
            with self.subTest(no), mock.patch.multiple(hp, post=post, state=lambda *a: now, put_on=lambda *a: worn), \
                    mock.patch.object(lp, 'bundled', lambda *a: (route, {'goals': more}, [], '')), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                with self.assertRaises(SystemExit) if said else contextlib.nullcontext():
                    lp.Trial(1, Path(), ROOT, mock.Mock()).learn()
                self.assertIn('герой не взял: ' + said if said else '', out.getvalue())
                self.assertEqual('жезл не надет' in out.getvalue(), not worn)
                if not said:
                    self.assertEqual(did[:5], ['a', 'b', 'c', 'p1', 'p2'])
                    self.assertEqual(len(did), 5 + worn + (no == ('Сборище (Muster)',)))

    def test_hero_that_took_no_skill(self):
        """Программа не дала герою взять ни одного умения: окну F2 и «Игре» сказать о них нечего. Это не «чисто»: проверка не состоялась."""
        self.need_plan()
        last = {'step': {'id': lp.bundled(ROOT)[0]['steps'][-1]['id']}, 'holders': []}
        for deed in (lambda no: lp.Trial(1, Path(), ROOT, None).learn(),
                     lambda no: self.run_check(hp, ('--families', 'img', '--project', str(ROOT / 'no-such')), [{}, {}], post=no)):
            with mock.patch.multiple(hp, post=lambda *a: {'ok': False}, state=lambda *a: last), \
                    contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit) as e:
                deed(hp.post)
            self.assertEqual(e.exception.code, 2)
            self.assertIn('герой не взял', said.getvalue())

    def test_name_of_a_worn_thing(self):
        """Имя надетой вещи словами клиента — в счёт на любом виде: на «Игре», на ней же с умениями и на «Крафте»."""
        self.need_plan()
        step = lp.bundled(ROOT)[0]['steps'][0]['id']
        with mock.patch.object(hp, 'state', return_value={'plans': {'current': 'x'}, 'step': {'id': step}, 'holders': []}):
            for view in ('play', 'play:skills', 'craft'):
                args = ('--client', 'ru', '--langs', 'de', '--project', str(ROOT), '--views', view)
                self.assertEqual(self.run_check(lp, args, [{'text': 'Route\nВолшебный Гремящий скипетр'}])[0], 1, view)

    def test_trial_plan_is_the_authors_text(self):
        """Билд пробы — файл автора знак в знак: записанный иначе «Редактор» не запишет."""
        self.need_plan()
        born = '2026/12/23 10:00:00 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1'
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lp, 'trial_log', lambda *a: [born]):
            lp.prepare(Path(tmp), ROOT, {}, 'ru', '', (), {})
            plan = json.loads(Path(tmp, 'runs', 'plans.json').read_text(encoding='utf-8'))[-1]['plan']     # по нему идёт герой пробы
            got = Path(tmp, 'plans', plan, 'build.json').read_bytes()
        self.assertEqual(got, planlib.scan(ROOT / 'plans')[0]['path'].with_name('build.json').read_bytes())

    def test_option_of_an_atlas_node_is_the_games_line(self):
        """Вариант узла атласа — строка игры под номером: «1) Strongboxes», «1 · Strongboxes», «seçenek 2: Armour» у выбранного планом. Клиент игры
        оставил её английской — не находка. Без номера это уже название, а под номером не строка игры — тоже находка."""
        names, game = {'Strongboxes': 'Kasalar', 'Armour': 'Zırh'}, frozenset({'Strongboxes', 'Armour', 'Armour while Dual Wielding'})
        for line, found in (('Strongboxes', 1), ('1) Strongboxes', 0), ('1 · Strongboxes', 0), ('seçenek 2: Armour', 0), ('Armour while Dual Wielding', 0)):
            with self.subTest(line):
                self.assertEqual(len(lp.wrong_words({'svg': [line]}, 'tr', dict(names, **{'Armour while Dual Wielding': 'Qz'}))), 1)
                self.assertEqual(len(lp.wrong_words({'svg': [line]}, 'tr', names, game=game)), found)
        self.assertEqual([f['word'] for f in lp.wrong_words({'svg': ['1) Strongboxes · 5']}, 'tr', names, game=game)], ['Strongboxes'])

    def test_item_that_was_not_put_on_stops_the_check(self):
        """Герой не надел хоть чего-то — программа не назвала вещи слота или не приняла «Надеть»: виды с надетым показали бы пустое место.
        Монете места нет, пока узел с её ячейками не взят, — это не ошибка."""
        every = set(lp.GEAR)
        for cells, nowhere, refused, bare in ((True, every, (), every), (True, (), every, every), (True, {'charm'}, (), {'charm'}), (True, {'coin'}, (), {'coin'}),
                                              (False, {'coin'}, {'jewel'}, {'jewel'}), (False, {'coin'}, (), ()), (True, (), (), ())):
            with self.subTest(cells=cells, bare=bare), mock.patch.multiple(
                    hp, create=True, lay=lambda port, out, text: {'copy': {'pick': None if text in nowhere else text}},
                    post=lambda port, path, deed: {'ok': deed['wear']['row'] not in refused}), \
                    mock.patch.multiple(lp.Trial, thing=lambda self, name: name, climb=mock.Mock(return_value=cells), holes=mock.DEFAULT,
                                        cells=mock.DEFAULT) as hero, contextlib.redirect_stderr(io.StringIO()) as said:
                trial = lp.Trial(0, Path('x'), None, None)
                with self.assertRaises(SystemExit) if bare else contextlib.nullcontext() as stop:
                    trial.dress()
                self.assertEqual((trial.dressed, hero['cells'].call_count), (not bare, not bare))
                self.assertEqual(set(said.getvalue().strip().rpartition(': ')[2].split(', ')) - {''}, set(bare))
                self.assertEqual(stop and stop.exception.code, 2 if bare else None)
                lp.Trial.climb.assert_called_once_with(True)        # монете нужна открытая ячейка,
                hero['holes'].assert_called_once_with(1)            # самоцвету — гнездо

    def test_thing_gone_from_the_game_stops_the_check(self):
        """Вещи из списка в каталоге новой версии игры нет: проверка не состоялась (код 2), а не «найдены слова»."""
        words = mock.Mock(**{'item.side_effect': KeyError('Glass Shank')})
        with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit) as stop:
            lp.Trial(0, Path('.'), Path('.'), words).thing('dagger')
        self.assertEqual(stop.exception.code, 2)
        self.assertIn('Glass Shank', said.getvalue())

    def test_unknown_view_is_refused(self):
        """Названия вида, набора или языка нет: прогон открыл бы меньше, чем просили, и сказал «чисто»."""
        for mod, key, names in ((hp, '--views', 'play,ov=lst'), (lp, '--views', 'play,ov=lst'), (hp, '--families', 'img,ov=lst'),
                                (lp, '--langs', 'ru,ov=lst'), (lp, '--client', 'ru,ov=lst')):
            with self.subTest(mod.__name__ + key), contextlib.redirect_stderr(io.StringIO()) as said:
                with self.assertRaises(SystemExit) as stop:
                    self.run_check(mod, (key, names), [{}])
                self.assertEqual(stop.exception.code, 2)
                self.assertIn('ov=lst', said.getvalue())

    def test_what_the_program_did_not_count_is_not_clean(self):
        """Расчёт в программе не удался: страница это место пропустила, а строка о нём — в журнале сервера. Обычные строки журнала —
        не о том."""
        self.need_plan()
        usual = 'Лог игры: Client.txt (читается)\nplan catalogue: no answer (net offline)\n'
        # страница бросила качать видео: программа считала верно. Другой обрыв — не посчитала, хоть слова Error в нём и нет
        gone, no = 'ConnectionAbortedError: [WinError 10053] x', "FileNotFoundError: [Errno 2] No such file or directory: 'C:\\\\x\\\\%s'"

        def fall(*errors):
            """Запись об обрыве, кусками: ошибка, а за ней — та, что случилась, пока программа отвечала на первую."""
            traces = [['Traceback (most recent call last):\n', '  File "x.py", line 1, in f\n', x + '\n'] for x in errors]
            again = ['\nDuring handling of the above exception, another exception occurred:\n\n']
            return (['-----', '\n', 'Exception occurred during processing of request from', ' ', "('127.0.0.1', 1)", '\n']
                    + traces[0] + sum((again + t for t in traces[1:]), []) + ['-----', '\n'])
        LEFT, FELL = fall(gone), fall('Refused: x')

        def lost():
            """Место в коде, как его пишет программа: имя этой функции о сбое не говорит."""
            return lagwatch.where(sys._getframe())
        # занятая машина: программа записала, где стояли её потоки, пока интерпретатор был занят
        STALL = 'stall: the interpreter was busy 0.80 s (full gc 0.75 s); ran: Thread-2 (loop) %s; still: -\n' % lost()
        self.assertRegex(STALL, hp.RE_FAILED)
        # бросила запрос картинки, которой нет, — и это не ошибка расчёта; нет другого файла — ошибка
        BARE, LOST = fall(no % 'icons\\\\zz.webp', gone), fall(no % 'data\\\\zz.json', gone)

        def mixed(*logs, late=0):
            """Двое пишут в журнал разом, каждый по куску; второй начал на late кусков позже."""
            return ''.join(a + b for a, b in itertools.zip_longest(logs[0], [''] * late + logs[1], fillvalue=''))
        with tempfile.TemporaryDirectory() as out:
            for one, two, falls in ((LEFT, LEFT, 0), (LEFT, FELL, 1), (FELL, LEFT, 1), (FELL, FELL, 2), (BARE, BARE, 0), (BARE, LEFT, 0),
                                    (LEFT, BARE, 0), (BARE, FELL, 1), (FELL, BARE, 1), (LOST, LEFT, 2), (BARE, LOST, 2)):
                for late in range(len(one) + 1):
                    with self.subTest(one[8] + two[8], late=late), contextlib.redirect_stdout(io.StringIO()):
                        Path(out, 'server.log').write_text(mixed(one, two, late=late), encoding='utf-8')
                        self.assertEqual(len(hp.failures(Path(out))), falls)
        lang = ('--client', 'ru', '--langs', 'ru', '--project', str(ROOT))
        for mod, args in ((hp, ('--families', 'img', '--project', str(ROOT))), (lp, lang)):
            for log, code in ((usual, 0), (usual + 'Монета не сравнена: x\n', 2), (usual + 'weapon worth: not counted: x\n', 2),
                              (usual + ''.join(LEFT + LEFT), 0), (usual + ''.join(LEFT + FELL), 2), (usual + ''.join(FELL), 2),
                              (usual + mixed(LEFT, LEFT), 0), (usual + mixed(BARE, LEFT), 0), (usual + ''.join(LOST), 2),
                              (usual + STALL, 0), (usual + STALL + 'Монета не сравнена: x\n', 2),
                              (usual + STALL.strip() + 'busy files, x: ValueError: x (%s)\n' % lost(), 2)):
                def server(planner, out, *a):
                    (out / 'server.log').write_text(log, encoding='utf-8')
                    return mock.Mock()
                with self.subTest(mod.__name__, log=log[-20:]):
                    got = self.run_check(mod, args, [{}], server=server)
                    self.assertEqual(got[0], code)
                    self.assertEqual('НЕ ПОСЧИТАЛА' in got[2], code == 2)

    def test_every_button_is_known(self):
        """Всему, что на «Игре», «Крафте» и «Разборе» нажимается, проверки знают имя: ищут, обходят стороной (OUT) — или здесь сказано,
        почему нет. Появилась новая кнопка — решить, что с ней: её слова иначе не прочтёт никто. Нажата ли она, скажет прогон (absent)."""
        why = {'bz': 'раскрывает его строка summary', 'waytier': 'раскрывает его строка summary', 'shut': 'закрывает плитку',
               'tfocus': 'двигает карту', 'lvsel': 'уровень камня — отметка в забеге', 'gemlvsel': 'уровень камня — отметка в забеге',
               'holes': 'гнёзда камня — отметка в забеге', 'sock': 'вынуть камень — отметка в забеге',
               'sockpick': 'вставить камень — отметка в забеге',
               'lost': '«Убрать» у строки о пропавшем: строку читают на каждом языке, а убранная не вернётся',
               'cxno': '«Отмена» под вопросом «Сменить?»: вопрос прочитан, ответа он не ждёт', 'cxcat': 'каталог планов: проверкам он недоступен',
               'pm-tk': 'data-pm ей даёт тот, кто её рисует: способ или вид вставки', 'mini pshut': 'закрывает окно страницы',
               'summary': 'строка складки боя: details.bz раскрыта каждая', 'details': 'сама складка боя',
               'upd': 'обновление программы', 'game': 'окно Windows «папка игры»', 'bzsite': 'открывает сайт',
               'ov': 'НЕ ПРОЧИТАНО: настройки окон поверх игры — их показывает только окно программы',
               'toggle': 'НЕ ПРОЧИТАНО: цели, которых не показывает фильтр, — у героя проверок таких нет'}
        page = (hp.HERE / 'static' / 'index.html').read_text(encoding='utf-8')
        whole = re.sub(r"[`']\s*\+\s*[`']", '', page)          # разметка кнопки в коде страницы бывает из кусков
        known, left = set(re.findall(r'\[data-([a-z]+)', hp.ACTIONS + lp.ACTIONS)) | set(re.findall(r'#([\w-]+)', hp.PRESS)) | set(why), set()
        for m in re.finditer(r'<(button|input|select|textarea|summary|details)\b((?:[^<>`]|\$\{(?:[^{}]|\{[^{}]*\})*\})*)', whole):
            names = set(re.findall(r'\bdata-([a-z]+)', m[2]) or re.findall(r'\bid="([\w-]+)', m[2]) or re.findall(r'\bclass="([\w -]+)', m[2]) or [m[1]])
            left |= names if not names & known else set()
        self.assertEqual(sorted(left), [])
        self.assertEqual([x for x in why if 'data-' + x not in page and '<' + x not in page and 'class="' + x not in page], [])
        # эти кнопки страница делает без разметки: «Разбор» — их нажимает review; поля поиска — в них пишет seek
        self.assertEqual(re.findall(r"\bel\('(?:button|input|select|textarea)', '([\w-]*)", page), ['rv-hpick', 'rv-hrow', '', '', '', 'rv-arow'])
        self.assertEqual(re.findall(r"\bPICK\.field\('(\w+)'", page), ['bzmap', 'waymap'])

    def test_every_failed_count_is_known(self):
        """Что программа пишет в журнал, когда расчёт не удался, проверки узнают всё: незнакомая строка прошла бы за «чисто»."""
        said = []
        for name in ('server.py', 'craftdesk.py'):
            for h in ast.walk(ast.parse((hp.HERE / name).read_text(encoding='utf-8'))):
                if isinstance(h, ast.ExceptHandler) and h.type and 'KeyError' in ast.unparse(h.type):
                    said += [ast.unparse(c.args[0]) for c in ast.walk(h) if isinstance(c, ast.Call) and getattr(c.func, 'attr', '') == 'say']
        self.assertGreater(len(said), 30)
        self.assertEqual([x for x in said if not hp.RE_FAILED.search(x)], [])

    def test_every_check_has_its_own_port(self):
        """Проверки запущены разом: порт, который взяла одна, другая не берёт, хоть сервера на нём ещё нет. Взяла другой или кончила
        работу — прежний свободен."""
        with contextlib.ExitStack() as held:            # порты — свои: на настоящих может идти чья-то проверка
            ports = [str(held.enter_context(socket.create_server(('127.0.0.1', 0))).getsockname()[1]) for _ in range(4)]

        def start():
            code = ('import sys; sys.path.insert(0, sys.argv[1]); import hostile_pages as hp; hp.PORTS = [int(x) for x in sys.argv[2:]]\n'
                    'for x in sys.stdin: print(hp.free_port(), flush=True)')
            proc = subprocess.Popen([sys.executable, '-c', code, str(hp.HERE), *ports], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.addCleanup(proc.communicate)
            return proc

        def take(proc):
            proc.stdin.write(b'\n')
            proc.stdin.flush()
            return int(proc.stdout.readline())
        one, two = start(), start()
        first, second = take(one), take(two)
        self.assertNotEqual(first, second)
        self.assertNotIn(take(one), (first, second))        # свой прежний она отдаёт, когда взяла следующий
        self.assertEqual(take(two), first)
        two.communicate()
        self.assertEqual(take(one), first)

    def test_check_that_broke_off_is_not_a_finding(self):
        """Проверка оборвалась на ошибке: код 2, а не «найдено»."""
        self.assertEqual([hp.exit_code(lambda: n) for n in (0, 1, 2)], [0, 1, 2])
        with tempfile.TemporaryDirectory() as tmp:
            busy = Path(tmp, 'файл')
            busy.touch()
            for name in ('hostile_pages', 'lang_pages'):
                got = subprocess.run([sys.executable, '-X', 'utf8', str(hp.HERE / (name + '.py')), '--out', str(busy)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                self.assertIn(b'FileExistsError', got.stderr)
                self.assertEqual(got.returncode, 2, name)

    def test_english_name_in_a_translation_is_not_its_word(self):
        """Название в скобках перевода («Abscheuliche Robe (Vile Robe)») — английское и на странице без пары; слово самого перевода — нет."""
        cat = {'lang': {'de': {'bases': {'Vile Robe': 'Abscheuliche Robe', 'Build': 'Bau'}}}}
        said = {'texts': {'Билд': 'Build teilen'}, 'plan': {'Гнусная роба': 'Abscheuliche Robe (Vile Robe)'}}
        with mock.patch.object(lp.i18n, 'table', lambda lang: said), mock.patch.object(lp.gamedata, 'names_pack', lambda *a: None):
            self.assertEqual(lp.game_names(cat, 'de', ()), {'Vile Robe': 'Abscheuliche Robe'})
            # и слово, которое стоит уже в русском тексте: перевод его оставил, а не выбрал
            said['texts'] = {'редкость — Build': 'Seltenheit — Build', 'Build': 'Build'}
            self.assertEqual(lp.game_names(cat, 'de', ()), {'Vile Robe': 'Abscheuliche Robe', 'Build': 'Bau'})
            # так же и с классом предмета: «Focus» в немецком переводе — его слово
            cat['lang']['de']['classes'], said['texts'] = {'Foki': 'Focus', 'Ringe': 'Ring'}, {'Фокус': 'Focus halten'}
            alone = lp.game_names(cat, 'de', ()).alone
            self.assertEqual((alone.get('Ring'), alone.get('Focus')), ({'Ringe'}, None))

    def test_empty_list_is_not_clean(self):
        """Проверка редактора: выдача камней не нарисовалась — о служебных записях игры она ничего не говорит. Нарисованная поздно
        прочитана вся."""
        ed = mock.Mock(**{'rows.return_value': []})
        ed.listed = functools.partial(ep.Editor.listed, ed)
        names, gems = functools.partial(ep.service_names, ed, {'умение': lambda: 'ns:a'}), ['Искра'] * 8
        self.assertEqual(names(), ([], ['умение']))
        ed.rows.side_effect = one_by_one([gems])
        self.assertEqual(names(), ([], ['умение']))         # на «[» не сменилась: набранное до неё не дошло
        ed.rows.side_effect = one_by_one([[], gems, gems, []])
        self.assertEqual(names(), ([], []))
        ed.rows.side_effect = one_by_one([[], gems + ['[DNT] Искра'], gems + ['[DNT] Искра'], ['Playtest Искра']])
        self.assertEqual(names(), (['[DNT] Искра', 'Playtest Искра'], []))

    def test_nothing_outlives_the_check(self):
        """Проверку оборвали снаружи: её сервер и Chrome закрывает Windows. А законченная выходит со своим кодом."""
        check = """import subprocess, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hostile_pages as hp
real, out = subprocess.Popen, Path(sys.argv[2])
hp.subprocess.Popen = lambda *a, **k: real([sys.executable, '-c', 'import time; print(1, flush=True); time.sleep(90)'],
                                          stdin=subprocess.DEVNULL, stdout=sys.stdout)
hp.CHROMES = [sys.executable]
{'server': lambda: hp.start_server(hp.HERE, out, 1, out), 'chrome': lambda: hp.start_chrome(out),
 'end': lambda: (hp.launch([]), sys.stdin.read(), hp.stop('готово'))}[sys.argv[3]]()
"""
        for what in ('server', 'chrome', 'end'):
            with self.subTest(what), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as out:
                proc = subprocess.Popen([sys.executable, '-X', 'utf8', '-c', check, str(hp.HERE), out, what],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self.assertEqual(proc.stdout.readline().strip(), b'1')      # запущенное проверкой живёт
                if what != 'end':
                    proc.kill()
                # вывод у них общий: он кончается, когда закрыто и запущенное
                self.assertEqual(proc.communicate(timeout=60)[0], b'')
                if what == 'end':
                    self.assertEqual(proc.returncode, 2)


if __name__ == '__main__':
    unittest.main()
