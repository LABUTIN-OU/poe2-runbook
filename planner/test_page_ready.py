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
import functools
import io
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
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import about  # noqa: E402
import clip  # noqa: E402
import edit_pages as ep  # noqa: E402
import hostile  # noqa: E402
import hostile_pages as hp  # noqa: E402
import itemtext  # noqa: E402
import lang_pages as lp  # noqa: E402
import plancat  # noqa: E402
import planlib  # noqa: E402
import server  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / 'catalog' / 'data'
# виды обеих проверок: у hostile_pages — все, у lang_pages — по одному каждого рода (вкладка — та, что прошла пустой)
VIEWS = [(hp,) + v for v in hp.VIEWS] + [(lp,) + v[:3] for v in {
    v[2]: v for v in reversed(lp.VIEWS) if v[2] != 'admin' or v[0] == 'admin#other'}.values()]
KINDS = list({(v[0], v[3]): v for v in VIEWS}.values())
# откуда вид берёт то, что показывает: «Разбор» и редактор — запросом, остальные — потоком событий
DATA = {'review': '/api/review', 'admin': '/api/build'}
# вместо долгих сборов проверок: текст, который видит игрок, сколько карт нарисовано, какие условия открыты
SEEN = "({text: document.body.innerText, maps: document.querySelectorAll('.mbox svg').length, about: window.__about})"
STUB = r'Подключаюсь|Загрузка|загружаю'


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
        atlas.append(dict(atlas[0], id='a2', name='Второй атлас'))
        build['slots'].append({'id': 'body', 'name': 'Нательный доспех', 'classes': ['Body Armours']})
        # у слота свой длинный список статов: на «Этапах» он открыт сразу. Списки — группами: в новом виде они у всех этапов
        own = ['life', 'armour', 'evasion', 'es', 'mana', 'str', 'dex', 'int', 'res_fire', 'res_cold', 'res_lightning', 'res_chaos']
        build['stages'][0].update(stats={'order': build['stages'][0]['stats']}, slotStats={'body': {'order': own}})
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
        log.write_text(text[:text.rindex('\n', 0, text.index('"G1_3"')) + 1], encoding='utf-8')
        app = cls.app = server.App(log, out / 'plans' / pid / planlib.MANIFEST, out / 'runs', out / 'OnlineFilters',
                                   out / 'archive', out / 'config.ini', plans_dir=out / 'plans')
        app.settings_path = out / 'settings.json'
        app.plancat.fetch = plancat.offline         # как сервер проверок (--offline): наружу ничего не уходит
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
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app, 0))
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
        for domain in ('Page', 'Runtime', 'Log', 'Network'):
            cls.tab.call(domain + '.enable')
        cls.tab.call('Emulation.setDeviceMetricsOverride', width=1280, height=900, deviceScaleFactor=1, mobile=False)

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
        with mock.patch.multiple(hp, create=True, READY_WAIT=wait, ACTIONS_WAIT=wait), \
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
                self.door.close(DATA.get(kind, '/api/events'))
                res, late = self.look(mod, name, url, kind)
                self.assertFalse(late)
                self.assertTrue(res['text'].strip())
                self.assertNotRegex(res['text'], STUB)

    def test_view_without_data_is_not_ready(self):
        """Ответа программы нет — вид не готов, что бы ни стояло на его месте: заглушка или пустое окно."""
        for mod, name, url, kind in KINDS:
            with self.subTest(mod.__name__, view=name):
                self.door.close(DATA.get(kind, '/api/events'))
                self.assertTrue(self.look(mod, name, url, kind, wait=0.3, opens=False)[1])

    def test_state_without_a_page_is_not_ready(self):
        """Состояние программы пришло, а страница по нему не нарисовалась: заглушка или пусто. Проверка говорит, чего на ней нет."""
        self.door.close()
        with mock.patch.object(self.app, 'view_json', lambda lang: '{}'):
            for mod, name, url, kind in ((hp, 'play', '/', 'play'), (hp, 'menu', '/', 'menu'), (lp, 'play:worn', '/', 'tiles'),
                                         (hp, 'ov=answer', '/?ov=answer', 'answer'), (lp, 'ov=way', '/?ov=way', 'way')):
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
        страницы), — карточки, списки слотов, каждая версия каждого дерева. Уводят со вкладки последние нажатия проверки
        враждебными планами, а проверка языка с неё не уходит."""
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
        away = ('data-treeopen', 'data-goto', 'data-gostep', 'data-gostage', 'data-plancopy')
        self.door.close()
        for mod in (hp, lp):
            for tab in hp.TABS:
                with self.subTest(mod.__name__, tab=tab):
                    self.assertFalse(self.look(mod, 'admin#' + tab, '/admin#' + tab, 'admin', actions=note % self.presses(mod))[1])
                    met, pressed, last = self.tab.js('window.__buttons')
                    left = [x for x in pressed if x.startswith(away)]
                    self.assertEqual(sorted(x for x in set(met) - set(pressed) if not x.startswith(away)), [])
                    if tab == 'tree':
                        self.assertGreater(len([x for x in pressed if x.startswith('data-tver')]), 4)
                    if tab == 'stages':
                        # кнопка «редактор» стоит в карточке этапа первой, и на «Этапах» есть что раскрыть после неё
                        self.assertTrue([x for x in met if x.startswith('data-treeopen')])
                        self.assertTrue([x for x in pressed if x.startswith('data-sso')])
                        # кнопка своего списка слота закрывает его: строки внутри раскрыты раньше
                        self.assertTrue([x for x in pressed if x.startswith('data-stopen=start:body:')])
                        self.assertEqual(bool(left), mod is hp)
                    if mod is lp:
                        self.assertEqual((left, last), ([], tab))

    def test_view_left_too_early(self):
        """Нажатие увело с вкладки раньше, чем на ней раскрыто всё: вид не готов, а не «чисто»."""
        page = """(async kind => {
          document.addEventListener('click', e => { if (e.target.closest('[data-sso]')) document.querySelector('[data-tab="tree"]').click(); });
          await (%s)(kind);
        })"""
        self.door.close()
        for mod in (hp, lp):
            res, late = self.look(mod, 'admin#stages', '/admin#stages', 'admin', actions=page % self.presses(mod))
            self.assertTrue(late, mod.__name__)
            self.assertRegex(res['late'], 'со вкладки stages увело нажатие data-sso')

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

    def test_name_is_judged_wherever_it_stands(self):
        """Нажатие за нажатием английское название стоит под своим местным — это пара, а потом под другим словом — это находка."""
        page = """(async kind => {
          const box = document.createElement('div'), over = ['Укус гадюки', '%s'];
          const draw = n => { box.innerHTML = over[n] ? `<button data-rvo="${n}">дальше</button><p>${over[n]}</p><p>Viper's Bite</p>` : ''; };
          box.addEventListener('click', e => { e.stopPropagation(); draw(+e.target.dataset.rvo + 1); });
          draw(0);
          document.body.prepend(box);
          await (%s)(kind);
        })"""
        self.door.close()
        for second, found in (('Укус гадюки', []), ('Покров', ["Viper's Bite"])):
            res, late = self.look(lp, 'review', '/review', 'review', actions=page % (second, lp.ACTIONS.strip()), collect=lp.COLLECT)
            self.assertFalse(late)
            self.assertEqual([f['word'] for f in lp.wrong_words(res, 'ru', {"Viper's Bite": 'Укус гадюки'})], found, second)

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
          const box = document.createElement('div'), draw = () => { box.innerHTML = '<button data-rvo>ещё</button>'.repeat(3); };
          window.__pressed = [];
          box.addEventListener('click', e => { window.__pressed.push(Array.from(box.children).indexOf(e.target)); e.stopPropagation(); draw(); });
          draw();
          document.body.prepend(box);
          await (%s)(kind);
        })""" % hp.ACTIONS.strip()
        self.door.close()
        self.assertFalse(self.look(hp, 'review', '/review', 'review', actions=page)[1])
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


    # --- места, которые раскрывают нажатия ---
    # Что было на странице, пока шли действия проверки (%s): дополняется после каждой перемены страницы и каждого нажатия.
    NOTE = """(async kind => {
      const seen = window.__met = {}, all = s => Array.from(document.querySelectorAll(s));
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
        return self.tab.js('window.__met')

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
        """«Разбор»: раскрыта строка каждого шага, показана каждая часть игры и каждый акт, где герой был, раскрыт выбор героя и того,
        с кем его сравнить."""
        look = """
          for (const r of all('tr.rv-st')) add(r.matches('.rv-open') ? 'open' : 'shut', r.querySelector('th').textContent);
          for (const b of all('#rv-part > button')) add(b.ariaPressed === 'true' ? 'on' : 'off', b.firstChild.textContent);
          for (const b of all('#rv-alist button:not(:disabled)')) add('act', b.firstChild.textContent);
          for (const id of ['rv-hlist', 'rv-blist']) if (all('#' + id).some(x => !x.hidden)) add('list', id);"""
        split = server.review.split

        def two_acts(*a):
            got = split(*a)
            return dict(got, acts=got['acts'][:1] + [{'k': 'a2', 'n': 'Второй акт', 's': 60}])
        self.door.close()
        self.enterContext(mock.patch.object(server.review, 'split', two_acts))
        for mod in (hp, lp):
            met = self.met(mod, 'review', 'review', look)
            self.assertGreater(len(met['shut']), 1)
            self.assertEqual(sorted(met['shut']), sorted(met.get('open', ())), mod.__name__)
            self.assertIn('Второй акт', met.get('act', ()), mod.__name__)
            self.assertEqual({'Вся игра', 'Кампания', 'Карты', *met['act']} - set(met['on']), set(), mod.__name__)
            self.assertEqual(sorted(met.get('list', ())), ['rv-blist', 'rv-hlist'], mod.__name__)

    def test_review_that_was_not_counted_is_not_ready(self):
        """Расчёт «Разбора» не удался: на странице слова об этом, а самого разбора нет."""
        self.door.close()
        with mock.patch.object(self.app, 'review_of', side_effect=ValueError('странный лог')):
            for mod in (hp, lp):
                res, late = self.look(mod, 'review', '/review', 'review', wait=1)
                self.assertIn('нет #app > .rv', late, mod.__name__)
                self.assertIn('Разбор не посчитан', res['text'])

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
            met = self.tab.js('window.__met')
            self.assertEqual(met['open'], ['.setw [data-cfgv]', '#abt', '#ctx'], name)
            self.assertEqual(len(met['base']), met['bases'], name)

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
        steps = camp['steps'][:30]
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


class RunTest(unittest.TestCase):
    """Проверки от начала до конца: своя пробная папка, свой сервер, свой Chrome, план — маленький. Виды, до которых герой доходит
    делами (надел вещи, скопировал, взял уровень, начал заново), показывают то, ради чего их открывают."""

    @classmethod
    def setUpClass(cls):
        if not any(Path(c).is_file() for c in hp.CHROMES) or not (CATALOG / 'current.txt').is_file():
            raise unittest.SkipTest('нет Chrome, Edge или каталога данных игры')

    def run_check(self, mod, views, *args):
        """Виды views проверкой mod на маленьком плане -> (код выхода, [собранное с вида], вывод проверки); page в собранном — текст
        страницы после проверки."""
        route, build, groups = Pages.plan()
        tree = json.loads((hp.HERE / 'static' / 'tree.json').read_text(encoding='utf-8'))['nodes']
        build['tree']['phases'] = [{'id': 'start', 'name': 'Старт', 'nodes': [{'id': n[0], 'name': n[4]} for n in tree[:40]]}]
        build['hero'] = {'class': 'Sorceress'}
        got, real, start, said = [], mod.visit, hp.start_server, io.StringIO()

        def visit(dt, *a):
            got.append(real(dt, *a))
            got[-1]['page'] = dt.js('document.body.innerText')
            return got[-1]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp = Path(tmp)
            planlib.add(tmp / 'plans', hostile.bundle(route, build, groups, title='Plan', uid='0a0b0c0d0e0f'))
            with mock.patch.object(mod, 'visit', visit), contextlib.redirect_stdout(said), \
                    mock.patch.object(hp, 'start_server', lambda planner, out, port, project: start(planner, out, port, ROOT)):
                code = mod.main(['--project', str(tmp), '--out', str(tmp / 'out'), '--views', ','.join(views), *args])
        return code, got, said.getvalue()

    def test_language_check_reaches_every_place(self):
        views = ('menu', 'ov=tree', 'play:worn', 'ov=way', 'craft:rare', 'ov=answer:rare', 'craft:unique', 'ov=answer:exalt', 'play:maps',
                 'ov=answer:maps', 'menu:new')
        code, got, said = self.run_check(lp, views, '--data-root', str(ROOT), '--client', 'en', '--langs', 'ru', '--upto', 'clearfell')
        self.assertNotEqual(code, 2, said)
        text = {v: '\n'.join(x for _, x, *_ in lp.chunks(r)).casefold() for v, r in zip(views, got)}
        # Zzyzx — имя редкой вещи, одно на всех языках; Blackflame — кольцо: на «Игре» оно не скопировано, а надето;
        # «без предмета» — строка раскрытой плитки
        for view, need in (('menu', 'новый план'), ('ov=tree', 'очк'), ('play:worn', 'чёрное пламя|blackflame'),
                           ('play:worn', 'без предмета'), ('craft:rare', 'zzyzx'), ('craft:rare', 'to maximum life'),
                           ('craft:rare', 'сферы\nсущности\nочернение'),       # «Возможные свойства» раскрыты
                           ('ov=answer:rare', 'zzyzx'), ('craft:unique', 'чёрное пламя|blackflame'),
                           ('ov=answer:exalt', 'exalted orb'), ('ov=way', 't4'), ('play:maps', 'боссы карт t'),
                           ('play:maps', 'карта или босс'), ('ov=answer:maps', 'боссы карт t'), ('menu:new', 'новый герой — по какому плану')):
            self.assertRegex(text[view], need, view)
        # окно вещи и окно камня — на своих видах, на следующих «Играх» их нет
        self.assertIn('убрать сравнение', text['play:maps'])
        self.assertNotIn('убрать сравнение', text['menu:new'])
        self.assertIn('камень 4 · зона', text['ov=way'])
        self.assertNotIn('камень 4 · зона', text['play:maps'])

    def test_stone_is_gone_before_the_next_game_page(self):
        """Окно камня стоит на «Игре» 15 секунд, и проверка ждёт, пока оно уйдёт. В полном прогоне ждать нечего: до следующей «Игры» —
        на этом языке, на другом или в другой сцене — десятки видов."""
        self.assertIn('const WAY_SECONDS = %d;' % (lp.STONE_STAYS - 1), (hp.HERE / 'static' / 'index.html').read_text(encoding='utf-8'))
        order = [v for _, scene in lp.SCENES for v in scene + scene]        # два языка подряд
        stones = [i for i, v in enumerate(order) if v[3] == 'waystone']
        self.assertEqual(len(stones), 2)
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

    def run_check(self, mod, args, views, asked=lambda: None, server=mock.DEFAULT):
        """Прогон проверки mod, которой виды отвечают views -> (код выхода, что сказано о видах, весь вывод)."""
        out, views = io.StringIO(), [dict({'text': 'Маршрут', 'late': '', 'ready': True}, **v) for v in views]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(mod, 'visit', one_by_one(views, asked)), \
                mock.patch.multiple(hp, create=True, start_server=server, DevTools=mock.DEFAULT, put_on=mock.DEFAULT,
                                    start_chrome=lambda out: (mock.Mock(), ''),
                                    post=lambda *a: {'ok': True, 'plan': 'x'}), contextlib.redirect_stdout(out):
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
        """«[object Object]», undefined, NaN, незаполненные {0} и %s — вместо слова видна запись программы: находка на любом языке, и в
        подсказке узла на карте тоже. Чужих слов в них нет, вид сошёл бы за чистый."""
        for lang in ('ru', 'en', 'de'):
            for broken in ('[object Object]', 'undefined', 'NaN', '{0}', '%s', '%d'):
                for res in ({'text': '12 · %s · 5' % broken}, {'text': '', 'svg': ['Abyssal Ire\n' + broken]}, {'text': '', 'tips': ['12\t' + broken]}):
                    with self.subTest((lang, broken), where=list(res)[-1]):
                        self.assertEqual([(f['kind'], f['word']) for f in lp.wrong_words(res, lang, {})], [('broken', broken)])
        self.assertEqual(lp.wrong_words({'text': 'Object · 50%s · NaNo · {name} · 100% · %'}, 'en', {}), [])

    def test_words_of_the_item_itself(self):
        """Имя волшебного предмета и строки его свойств на странице любого языка — как написал клиент: они не в счёт, и с разбросом
        числа, и без него. Слова программы рядом с ними — в счёт."""
        own = ('+33 к максимуму здоровья', '+33 к максимуму здоровья и маны', 'Волшебный Гремящий скипетр')
        text = ['+33(33-41) к максимуму здоровья и маны', 'schon da: +33 к максимуму здоровья', 'Волшебный Гремящий скипетр', 'надето · Пояс',
                '+33 к максимуму здоровья · пояс']
        self.assertEqual([f['word'] for f in lp.wrong_words({'text': '\n'.join(text)}, 'de', {}, own=own)], ['надето', 'Пояс', 'пояс'])
        self.assertEqual(len(lp.wrong_words({'text': text[0]}, 'de', {})), 1)

    def test_english_name_in_the_tooltip(self):
        """Английское название в подсказке местного — пара «Местное (English)»: не в счёт. В подсказке другого слова — в счёт."""
        res = {'text': '', 'tips': ['Erhabene Sphäre\tExalted Orb', 'Preis\tExalted Orb']}
        self.assertEqual([(f['word'], f['where']) for f in lp.wrong_words(res, 'de', {'Exalted Orb': 'Erhabene Sphäre'})], [('Exalted Orb', 'attrs')])
        res = {'text': '', 'tips': ['Сферы возвышения\tExalted Orb', 'Сфера возвышения\tExalted Orb']}      # «шанс у Сферы…»
        self.assertEqual(lp.wrong_words(res, 'ru', {'Exalted Orb': 'Сфера возвышения'}), [])

    def test_english_name_under_the_local_one(self):
        """Английское название второй строкой под местным (окно F2: «Укус гадюки» / «Viper's Bite · новое») — та же пара: не в счёт.
        Под другим словом — в счёт."""
        for over, found in (('Укус гадюки', []), ('Покров', ["Viper's Bite"])):
            res = {'text': over + "\nViper's Bite · новое · 14 уровень"}
            self.assertEqual([f['word'] for f in lp.wrong_words(res, 'ru', {"Viper's Bite": 'Укус гадюки'})], found, over)

    def test_option_of_an_atlas_node_is_the_games_line(self):
        """Вариант узла атласа — строка игры под номером: «1) Strongboxes» в перечне, «seçenek 2: Armour» у выбранного планом. Клиент игры
        оставил её английской — не находка. Под номером не строка игры — находка."""
        names, game = {'Strongboxes': 'Kasalar', 'Armour': 'Zırh'}, frozenset({'Strongboxes', 'Armour'})
        for line in ('Strongboxes', '1) Strongboxes', 'seçenek 2: Armour'):
            with self.subTest(line):
                self.assertEqual(len(lp.wrong_words({'svg': [line]}, 'tr', names)), 1)
                self.assertEqual(lp.wrong_words({'svg': [line]}, 'tr', names, game=game), [])
        self.assertEqual([f['word'] for f in lp.wrong_words({'svg': ['1) Strongboxes · 5']}, 'tr', names, game=game)], ['Strongboxes'])

    def test_item_that_was_not_put_on_stops_the_check(self):
        """Герой не надел ничего — программа не приняла «Надеть» или не назвала слота: виды с надетым показали бы пустое место."""
        for pick, ok in (('slot:body:0', False), (None, True)):
            with self.subTest(pick), mock.patch.multiple(hp, create=True, lay=lambda *a: {'copy': {'pick': pick}},
                                                         post=lambda *a: {'ok': ok}), \
                    mock.patch.object(lp.Trial, 'thing', lambda *a: 'вещь'), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as e:
                    lp.Trial(0, Path('x'), None, None).dress()
                self.assertEqual(e.exception.code, 2)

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
        lang = ('--client', 'ru', '--langs', 'ru', '--project', str(ROOT))
        for mod, args in ((hp, ('--families', 'img', '--project', str(ROOT))), (lp, lang)):
            for log, code in ((usual, 0), (usual + 'Монета не сравнена: x\n', 2), (usual + 'weapon worth: not counted: x\n', 2)):
                def server(planner, out, *a):
                    (out / 'server.log').write_text(log, encoding='utf-8')
                    return mock.Mock()
                with self.subTest(mod.__name__, log=log[-20:]):
                    got = self.run_check(mod, args, [{}], server=server)
                    self.assertEqual(got[0], code)
                    self.assertEqual('НЕ ПОСЧИТАЛА' in got[2], code == 2)

    def test_every_failed_count_is_known(self):
        """Что программа пишет в журнал, когда расчёт не удался, проверки узнают всё: незнакомая строка прошла бы за «чисто»."""
        said = []
        for name in ('server.py', 'craftdesk.py'):
            for h in ast.walk(ast.parse((hp.HERE / name).read_text(encoding='utf-8'))):
                if isinstance(h, ast.ExceptHandler) and h.type and 'KeyError' in ast.unparse(h.type):
                    said += [ast.unparse(c.args[0]) for c in ast.walk(h) if isinstance(c, ast.Call) and getattr(c.func, 'attr', '') == 'say']
        self.assertGreater(len(said), 30)
        self.assertEqual([x for x in said if not hp.RE_FAILED.search(x)], [])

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
