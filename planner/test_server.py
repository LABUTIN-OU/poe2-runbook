# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка серверной части без сети: чтение лога, отметки, ручной шаг, сохранение.

Запуск: python -m unittest planner.test_server
"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clip  # noqa: E402
import contextlib  # noqa: E402
import io  # noqa: E402
import threading  # noqa: E402
import types  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import itemcopy  # noqa: E402
import herostats  # noqa: E402
import server  # noqa: E402

class F2PressTest(unittest.TestCase):
    """Клавиша «Сравнить / Надеть» (server.f2_press, разбор 2026-12-10): ответ на месте — до копии у игры; время и курсор
    — нажатия; решение — командой в очередь (шаг 2: поток клавиш общего замка не ждёт); вид ответа по копии — другая
    вещь, та же вещь, ничего."""

    def app(self, calls, done=True):
        app = types.SimpleNamespace(copied=None, copied_raw=None, press_hook=calls.append)

        def put(name, fn, then=None):
            calls.append(('put', name))
            got = fn()
            if then is not None:
                then(got)
            return {'name': name, 'result': got}
        app.commands = types.SimpleNamespace(put=put)
        app.hotkey_item = lambda text, now=None, cursor=None: calls.append(('item', cursor)) or done
        app.hotkey_wear = lambda: calls.append('wear') or True
        return app

    def copier(self, calls, text):
        return types.SimpleNamespace(grab=lambda: calls.append('grab') or text,
                                     source=types.SimpleNamespace(cursor=lambda: calls.append('cursor') or (40, 600)))

    def test_answer_at_the_place_comes_before_the_copy(self):
        item = 'Класс предмета: Кольца\nРедкость: Волшебный\nКольцо'
        calls = []
        self.assertTrue(server.f2_press(self.app(calls), self.copier(calls, item))['result'])
        self.assertEqual(calls, ['key', 'cursor', 'grab', 'new', ('put', 'copy'), ('item', (40, 600))])
        calls = []
        app = self.app(calls, done=False)
        app.copied, app.copied_raw = {'at': 1.0}, server._plain(item)              # та же вещь — «Надеть», не вышло
        server.f2_press(app, self.copier(calls, item))
        self.assertEqual(calls, ['key', 'cursor', 'grab', 'same', ('put', 'copy'), ('item', (40, 600)), 'none'])
        calls = []
        self.assertIsNone(server.f2_press(self.app(calls), self.copier(calls, None)))   # под курсором не вещь
        self.assertEqual(calls, ['key', 'cursor', 'grab', 'none'])
        calls = []
        server.f2_press(self.app(calls), None)                                      # своей копии нет — только «Надеть»
        self.assertEqual(calls, [('put', 'wear'), 'wear'])

    def test_slow_copy_from_the_game_is_noted(self):
        calls, ticks = [], iter([0.0, 0.7])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            server.f2_press(self.app(calls), self.copier(calls, None), clock=lambda: next(ticks))
        self.assertIn('F2: copy from the game 0.7 s', out.getvalue())

    def test_keys_are_free_while_the_program_state_is_busy(self):
        """Настоящая очередь: пока общий замок держат 0,6 с, нажатие F2 возвращается сразу (поток клавиш слушает F3);
        копию применяет поток команд, когда замок освободился, — с курсором нажатия."""
        calls = []
        app = types.SimpleNamespace(copied=None, copied_raw=None, press_hook=calls.append, cond=threading.Condition(),
                                    _carry=threading.Lock(), _carriers=())
        app.commands = server.Commands(app)
        app.hotkey_item = lambda text, now=None, cursor=None: calls.append(('item', cursor)) or True
        started = threading.Event()

        def hold():
            with app.cond:
                started.set()
                time.sleep(0.6)
        th = threading.Thread(target=hold)
        th.start()
        started.wait(5)
        t0 = time.monotonic()
        job = server.f2_press(app, self.copier(calls, 'Класс предмета: Кольца\nКольцо'))
        self.assertLess(time.monotonic() - t0, 0.1)
        self.assertEqual(calls, ['key', 'cursor', 'grab', 'new'])                   # копия ещё ждёт замок
        self.assertTrue(job['done'].wait(5))
        th.join()
        self.assertEqual(calls[-1], ('item', (40, 600)))
        self.assertEqual(app._carriers, ())


class CommandsTest(unittest.TestCase):
    """Шаг 2 разбора «F2 ждёт» (2026-12-10; их слова: «где видано чтобы между нажатием кнопки и реакцией мы фризим
    поток?»): ввод — командой в очередь (server.Commands). Кто кладёт, общего замка не ждёт; команды — по одной, в
    порядке прихода, под замком и раньше проходов окон, что ждут замок; ответ на месте (then) — после команды и без
    замка; долгое ожидание — строка в журнал программы с тем, кто держал замок; упавшая команда очередь не
    останавливает."""

    def make(self):
        app = types.SimpleNamespace(cond=threading.Condition(), _carry=threading.Lock(), _carriers=())
        app.input_coming = lambda: server.App.input_coming(app)
        app.commands = server.Commands(app)
        return app

    def hold(self, app, seconds):
        started = threading.Event()

        def hold_the_state():
            with app.cond:
                started.set()
                time.sleep(seconds)
        th = threading.Thread(target=hold_the_state, name='state-holder')
        th.start()
        started.wait(5)
        return th

    def test_whoever_puts_a_command_does_not_wait_for_the_lock(self):
        app, got = self.make(), []
        th = self.hold(app, 0.6)
        t0 = time.monotonic()
        job = app.commands.put('close', lambda: got.append('applied') or True)
        self.assertLess(time.monotonic() - t0, 0.1)                 # поток клавиш свободен сразу
        self.assertTrue(app.input_coming())                         # окна уже знают: ввод ждёт замок
        self.assertEqual(got, [])
        self.assertTrue(job['done'].wait(5))
        th.join()
        self.assertEqual((got, job['result'], app._carriers), (['applied'], True, ()))
        self.assertFalse(app.input_coming())

    def test_commands_keep_their_order_and_go_before_a_waiting_pass(self):
        app, order = self.make(), []
        th = self.hold(app, 0.4)

        def window_pass():          # поток окна: свой проход — после ввода, что ждёт замок
            with app.cond:
                server.App._input_gate(app)
                order.append('pass')
        for word in ('F2', 'F3', 'page'):
            app.commands.put(word, lambda word=word: order.append(word))
        win = threading.Thread(target=window_pass)
        win.start()
        th.join()
        win.join(5)
        self.assertTrue(app.commands.idle(5))
        self.assertEqual(order, ['F2', 'F3', 'page', 'pass'])

    def test_call_answers_raises_and_runs_inline_under_the_lock(self):
        app = self.make()
        self.assertEqual(app.commands.call('page', lambda: 7), 7)
        with self.assertRaises(ValueError):
            app.commands.call('page', lambda: int('x'))
        with app.cond:                                              # держит замок сам — применяет сам, а не ждёт себя
            self.assertEqual(app.commands.call('page', lambda: 8), 8)
        self.assertTrue(app.commands.idle(5))
        self.assertEqual(app._carriers, ())

    def test_the_answer_at_the_place_comes_after_the_command_without_the_lock(self):
        app, seen = self.make(), []
        app.commands.put('F2', lambda: False, lambda done: seen.append((done, app.cond._is_owned())))
        self.assertTrue(app.commands.idle(5))
        self.assertEqual(seen, [(False, False)])

    def test_a_failing_command_does_not_stop_the_queue(self):
        app, out = self.make(), io.StringIO()
        with contextlib.redirect_stdout(out):
            bad = app.commands.put('bad', lambda: int('x'))
            good = app.commands.put('good', lambda: 'ok')
            self.assertTrue(app.commands.idle(5))
        self.assertIsInstance(bad['error'], ValueError)
        self.assertEqual(good['result'], 'ok')
        self.assertIn('input: bad failed (ValueError)', out.getvalue())
        self.assertEqual(app._carriers, ())

    def test_a_long_wait_names_who_held_the_state(self):
        app, out = self.make(), io.StringIO()
        with contextlib.redirect_stdout(out):
            th = self.hold(app, 1.2)
            job = app.commands.put('F3', lambda: True)
            self.assertTrue(job['done'].wait(5))
            th.join()
        line = out.getvalue()
        self.assertIn('input: F3 waited ', line)
        self.assertIn('held by state-holder ', line)
        self.assertIn('hold_the_state', line)                       # место в коде того, кто держал замок


LOG = '\n'.join([
    '2026/11/11 20:07:03 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1',
    '2026/11/11 20:07:03 1 a [INFO Client 1] [SCENE] Set Source [Берег реки]',
    '2026/11/11 20:07:04 1 a [INFO Client 1] [Item Filter] Finished reloading online filter f1. Result: true. Hash: abc12345ff.',
    '2026/11/11 20:10:55 1 a [DEBUG Client 1] Generating level 2 area "G1_2" with seed 5',
    '2026/11/11 20:10:56 1 a [INFO Client 1] [SCENE] Set Source [Клирфелл]',
]) + '\n'



def ln(t, text):
    return '2026/11/11 %s 1 a [INFO Client 1] %s\n' % (t, text)


def area(t, level, code, name):
    return ('2026/11/11 %s 1 a [DEBUG Client 1] Generating level %d area "%s" with seed 1\n' % (t, level, code)
            + ln(t, '[SCENE] Set Source [%s]' % name))


def node(t, n):
    return ln(t, 'Successfully allocated passive skill id: AscendancySorceress3Small%d, name: Дух' % n)


CHAR_SCREEN = '[SCENE] Set Source [(unknown)]'

PLAN = {
    'slots': [{'id': 'weapon', 'name': 'Оружие'}],
    'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки', 'filter': 'f1', 'filterName': 'Первый'},
              {'id': 'clearfell', 'zone': 'G1_2', 'name': 'Клирфелл'}],
    'goals': [{'id': 'weapon-crossbow', 'slot': 'weapon', 'title': 'Арбалет', 'need': 'clearfell'},
              {'id': 'weapon-better', 'slot': 'weapon', 'title': 'Арбалет получше'}],
}


class AppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log = root / 'Client.txt'
        self.plan = root / 'plan.json'
        self.runs = root / 'runs'
        self.log.write_text(LOG, encoding='utf-8')
        self.plan.write_text(json.dumps(PLAN, ensure_ascii=False), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, **more):
        app = server.App(self.log, self.plan, self.runs, **more)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        return app

    def test_log_of_another_client_language_gives_game_words(self):
        """Лог английского клиента называет зону и класс героя по-английски («Clearfell», «Sorceress»), а программа считает
        на своём языке: событие получает слово игры по-русски (из таблиц игры, по коду зоны и по слою языка), страница на
        другом языке — название из игры на своём языке. Раньше русская страница показывала «Clearfell», немецкая —
        тоже английское, а шаг плана «Клирфелл» оставался там русским."""
        self.log.write_text('\n'.join([
            '2026/11/11 20:07:03 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1',
            '2026/11/11 20:07:03 1 a [INFO Client 1] [SCENE] Set Source [The Riverbank]',
            '2026/11/11 20:08:00 1 a [INFO Client 1] : Proba (Sorceress) is now level 2',
            '2026/11/11 20:10:55 1 a [DEBUG Client 1] Generating level 2 area "G1_2" with seed 5',
            '2026/11/11 20:10:56 1 a [INFO Client 1] [SCENE] Set Source [Clearfell]',
        ]) + '\n', encoding='utf-8')
        app = server.App(self.log, self.plan, self.runs)
        with app.cond:
            app.load_plan()
            app.set_client_lang('en')
            app.poll_log(initial=True)
            app.attach_run()
        langs = app.base_catalog['lang']
        v = app.view()
        self.assertEqual(v['zone']['name'], langs['ru']['areas']['G1_2'])
        self.assertEqual(app.zone_names(), {'G1_1': langs['ru']['areas']['G1_1'], 'G1_2': langs['ru']['areas']['G1_2']})
        self.assertEqual(v['hero']['cls'], langs['ru']['heroClasses']['Sorceress'])
        de = json.loads(app.view_json('de'))
        self.assertEqual(de['zone']['name'], langs['de']['areas']['G1_2'])
        self.assertEqual(de['step']['name'], langs['de']['areas']['G1_2'])          # шаг плана «Клирфелл»
        self.assertEqual(de['hero']['cls'], langs['de']['heroClasses']['Sorceress'])
        self.assertEqual(json.loads(app.view_json('en'))['hero']['cls'], 'Sorceress')

    def test_tree_nodes_on_the_russian_page_are_named_by_the_game(self):
        """Узел дерева на русской странице назван так, как его называет игра по-русски (таблицы игры, names-ru): и в
        состоянии страницы — какое бы имя ни записали план (узел, взятый на карте, — английским) и лог (клиент на другом
        языке), — и на карте (геометрия дерева получает here). Раньше там оставалось «Spell Critical Damage»."""
        app = self.start()
        ru = gamedata.names_pack(app.catalog, 'ru')
        if not ru:
            self.skipTest('каталог без русского слоя названий')
        want = ru['nodes']['spell_criticals4']
        v = {'tree': {'items': [{'id': 'spell_criticals4', 'name': 'Spell Critical Damage'}],
                      'goalNode': {'id': 'passive_keystone_chaos_inoculation', 'name': 'Узел-цель', 'goal': 'g'}},
             'atlas': {}}
        app._local_nodes(v, 'ru')
        self.assertEqual(v['tree']['items'][0]['name'], want)
        self.assertEqual(v['tree']['goalNode']['name'], 'Узел-цель')             # узел-цель — названием цели
        geo = json.loads(app.geo_file(app.tree_path, 'ru'))
        self.assertEqual(geo['here']['spell_criticals4'], want)
        self.assertNotIn('[', geo['here'].get('jewel_slot1979', ''))            # без разметки игры: «Гнездо для самоцвета»
        self.assertNotIn('here', json.loads(app.geo_file(app.tree_path, 'en')))

    def test_filter_page_is_opened_in_the_system_browser_on_request(self):
        """Во встроенном браузере отдельной вкладки нет: страницу фильтра на сайте игры по просьбе страницы открывает
        программа — в браузере системы. Адрес она собирает сама из кода фильтра."""
        app = self.start()
        opened = []
        app.opener = lambda url: opened.append(url) or True
        self.assertTrue(app.open_filter('Ab3dE6gH'))
        self.assertEqual(opened, ['https://pathofexile2.com/item-filter/Ab3dE6gH'])
        for bad in ('f1', '../evil/x', 'Ab3dE6gH?x=1', None, 7):           # не код фильтра с сайта — ничего не открыто
            self.assertFalse(app.open_filter(bad))
        self.assertEqual(len(opened), 1)
        app.opener = lambda url: False                      # браузера системы нет
        self.assertFalse(app.open_filter('Ab3dE6gH'))

        def broken(url):
            raise OSError('браузер не запустился')
        app.opener = broken
        self.assertFalse(app.open_filter('Ab3dE6gH'))

    def test_plan_stamp_follows_the_files(self):
        """Отпечаток файлов плана меняется вместе с ними: страница, открытая до чужой правки, присылает старый — её
        запись не принимают (server, POST /api/build), и правка другой вкладки не пропадает."""
        app = self.start()
        with app.cond:
            first = app.plan_stamp()
            self.assertEqual(first, app.plan_stamp())
            self.plan.write_text(json.dumps(dict(PLAN, title='другое'), ensure_ascii=False), encoding='utf-8')
            self.assertNotEqual(first, app.plan_stamp())

    def test_pause_is_kept_in_the_run_file(self):
        """«Пауза» / «Продолжить» записываются в файл забега и переживают перезапуск программы."""
        app = self.start()
        self.assertTrue(app.set_hold(True))
        self.assertTrue(app.view()['run']['held'])
        saved = json.loads(app._run_path().read_text(encoding='utf-8'))
        self.assertEqual([h['on'] for h in saved['hold']], [True])
        app.run.hold = []
        app.attach_run()
        self.assertEqual([h['on'] for h in app.run.hold], [True])
        self.assertTrue(app.set_hold(False))
        self.assertFalse(app.view()['run']['held'])

    def test_initial_scan_and_tail(self):
        app = self.start()
        v = app.view()
        self.assertEqual(v['zone']['name'], 'Клирфелл')
        self.assertEqual(v['step']['id'], 'clearfell')
        self.assertEqual(v['filter']['name'], 'Первый')
        self.assertTrue(v['log']['ok'])
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write('2026/11/11 20:15:53 1 a [INFO Client 1] : Герой (Чародейка) достигает 3 уровня\n')
            f.write('2026/11/11 20:20:18 1 a [DEBUG Client 1] Generating level 15 area "G1_town" wi')
        self.assertTrue(app.poll_log())
        self.assertEqual(app.view()['hero']['level'], 3)
        self.assertEqual(app.view()['zone']['name'], 'Клирфелл')
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write('th seed 1\n2026/11/11 20:20:18 1 a [INFO Client 1] [SCENE] Set Source [Лагерь Клирфелл]\n')
        self.assertTrue(app.poll_log())
        self.assertTrue(app.view()['zone']['town'])
        self.assertFalse(app.poll_log())

    def test_a_line_without_an_event_changes_nothing(self):
        """Строка чата и смена окна — не перемена: «Игра» и «Крафт» заново не собираются. Событие той же секунды — перемена."""
        app = self.start()
        app.tick()
        seen = app.version, app.state_version
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write('2026/11/11 20:15:53 1 a [INFO Client 1] #Кто-то: достигает 3 уровня\n'
                    '2026/11/11 20:15:54 1 a [INFO Client 1] [WINDOW] Lost focus\n')
        app.tick()
        self.assertEqual((app.version, app.state_version), seen)
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write('2026/11/11 20:15:54 1 a [INFO Client 1] : Герой (Чародейка) достигает 3 уровня\n')
        app.tick()
        self.assertEqual((app.version, app.state_version), (seen[0] + 1, seen[1] + 1))
        self.assertEqual(app.view()['hero']['level'], 3)

    def test_reading_that_fails_is_not_shown_as_reading(self):
        """Проход цикла чтения упал — страница видит это, а не «лог читается»; удался — снова чисто."""
        app = self.start()
        app.tick()
        self.assertEqual((app.view()['log']['ok'], app.view()['log']['error']), (True, None))
        poll = app.poll_log

        def broken(*a, **k):
            raise RuntimeError('диск не отвечает')

        app.poll_log = broken
        seen = app.version
        with contextlib.redirect_stdout(io.StringIO()) as out:
            app.tick()
            app.tick()
        self.assertEqual(app.view()['log']['error'], 'ошибка программы — подробности в журнале программы')
        self.assertEqual(app.version, seen + 1)       # страницу будят один раз, а не каждые полсекунды
        self.assertEqual(out.getvalue(), "Ошибка в цикле чтения: RuntimeError('диск не отвечает')\n")      # и в журнал — один раз

        def busy(*a, **k):                            # сломалось другое: сказано и об этом
            raise PermissionError(13, 'Permission denied', self.log)

        app.poll_log = busy
        with contextlib.redirect_stdout(io.StringIO()) as out:
            app.tick()
        self.assertEqual((app.view()['log']['error'], app.version),
                         ('нет доступа к «%s» — занято другой программой или не хватает прав' % os.path.basename(self.log), seen + 2))
        self.assertEqual(out.getvalue().count('\n'), 1)
        app.poll_log = poll
        app.tick()
        self.assertEqual((app.view()['log']['error'], app.version), (None, seen + 3))
        # лог пропал — это своё состояние, не ошибка программы
        os.remove(self.log)
        app.tick()
        self.assertEqual((app.view()['log']['ok'], app.view()['log']['error']), (False, None))

    def test_page_is_told_which_pictures_exist(self):
        """Страница рисует картинку вещи, только если файл есть: список имён приходит в состоянии."""
        icons = Path(self.tmp.name) / 'icons'
        app = server.App(self.log, self.plan, self.runs, icons_dir=icons)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        self.assertEqual(app.view()['icons'], [])          # папки ещё нет
        icons.mkdir()
        (icons / 'type-helmet.webp').write_bytes(b'RIFF')
        (icons / 'item-sturdy-crossbow.webp').write_bytes(b'RIFF')
        (icons / 'notes.txt').write_text('не картинка', encoding='utf-8')
        (icons / 'Плохое имя.webp').write_bytes(b'RIFF')
        self.assertEqual(app.view()['icons'], ['item-sturdy-crossbow', 'type-helmet'])
        # новый файл замечается без перезапуска
        (icons / 'type-ring.webp').write_bytes(b'RIFF')
        self.assertEqual(app.view()['icons'], ['item-sturdy-crossbow', 'type-helmet', 'type-ring'])
        # картинки камней (их сотни — все камни игры) и баз в список не идут: страница берёт их по названию
        for name in ('skill-frost-bomb', 'sup-heft', 'art-ring01'):
            (icons / (name + '.webp')).write_bytes(b'RIFF')
        self.assertEqual(app.view()['icons'], ['item-sturdy-crossbow', 'type-helmet', 'type-ring'])

    def test_support_of_an_item_skill_is_marked_again_after_the_item(self):
        # Камень отметили, когда умение давал другой предмет; скипетр надели позже — камень «нет» (core.mark_of), и
        # нажатие «вставлен» пишет новую отметку, хотя записанная та же: раньше она отбрасывалась, и нажатие не работало
        plan = {'slots': [{'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': ['Sceptre']}]}],
                'steps': PLAN['steps'],
                'goals': [{'id': 'sk', 'kind': 'skill', 'title': 'Приспешник скелет-воин (Skeletal Warrior)', 'gemFrom': 1,
                           'need': 'riverbank'},
                          {'id': 'sup', 'kind': 'support', 'title': 'Последний вздох (Last Gasp)', 'for': 'sk',
                           'need': 'riverbank'}]}
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        if not (app.catalog or {}).get('bases'):
            self.skipTest('каталог данных игры не собран')
        rat = itemcopy.identify(app.catalog, itemcopy.parse(
            'Класс предмета: Скипетры\nРедкость: Обычный\nГремящий скипетр\n--------\nДух: 100\n--------\n'
            'Требуется: Уровень 1\n--------\nУровень предмета: 14\n--------\nДарует умение: Приспешник скелет-воин 9 уровня\n'))
        with app.cond:
            app.run.marks.append({'goal': 'sup', 'status': 2, 'ts': 100.0})
            app.run.worn['offhand/'] = {'item': rat, 'at': 200.0}

        def sup():
            for r in app.view()['holders']:
                for lad in r.get('parts') or ():
                    for k in ('have', 'next', 'later'):
                        if (lad.get(k) or {}).get('id') == 'sup':
                            return k
            return None
        self.assertEqual(sup(), 'next')
        self.assertTrue(app.mark('sup', 2))
        self.assertEqual([m['status'] for m in app.run.marks if m['goal'] == 'sup'], [2, 2])
        self.assertEqual(sup(), 'have')
        # уровень камня и обычные цели той же отметкой второй раз не пишутся
        self.assertFalse(app._renews('sk', 2))
        self.assertFalse(app._renews('sup', 0))

    def test_marks_and_validation(self):
        # Отметку снимает нажатие на неё же — отметка 0; отдельной отмены нет (их решение 2026-11-25), и снятие одной
        # цели не трогает соседнюю цепочку слота.
        app = self.start()
        self.assertTrue(app.mark('weapon-crossbow', 2))
        self.assertTrue(app.mark('weapon-better', 1))
        self.assertFalse(app.mark('nope', 2))
        self.assertFalse(app.mark('weapon-crossbow', 5))
        self.assertFalse(app.mark('weapon-crossbow', True))
        self.assertEqual(app.view()['slots'][0]['worn']['id'], 'weapon-crossbow')
        self.assertTrue(app.mark('weapon-crossbow', 0))
        self.assertEqual((app._status('weapon-crossbow'), app._status('weapon-better')), (0, 1))
        self.assertTrue(app.mark('weapon-better', 0))
        self.assertIsNone(app.view()['slots'][0]['worn'])
        self.assertEqual(app.run.marks[0]['zoneName'], 'Клирфелл')
        self.assertFalse(hasattr(app, 'undo_goals') or hasattr(app, 'undo_slot'))

    def test_skill_taken_off_is_kept_in_the_run(self):
        """Кнопка «Снять»: умение сняли на шаге «Снять». Игра снятие камня в лог не пишет — слово игрока хранится в забеге."""
        plan = dict(PLAN, goals=PLAN['goals'] + [
            {'id': 'skill-bomb', 'kind': 'skill', 'group': 'Навыки', 'title': 'Бомба', 'need': 'riverbank',
             'until': 'clearfell'},
            {'id': 'skill-mage', 'kind': 'skill', 'group': 'Навыки', 'title': 'Маг', 'need': 'riverbank'}])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        self.assertTrue(app.mark('skill-bomb', 2))

        def row():
            return next((r for r in app.view()['holders'] if r['id'] == 'skill:skill-bomb'), None)

        self.assertTrue(row()['drop'])                    # лог кончается на Клирфелле — шаг «Снять» бомбы
        # снять так можно только то, что план снимает
        for bad in ({'goal': 'skill-mage'}, {'goal': 'weapon-crossbow'}, {'goal': 'nope'}, {'goal': 7},
                    {'goal': 'skill-bomb', 'on': 'yes'}):
            self.assertFalse(app.take_off(bad))
        self.assertTrue(app.take_off({'goal': 'skill-bomb'}))
        self.assertIsNone(row())
        saved = json.loads((self.runs / ('%s.json' % app.run.id)).read_text(encoding='utf-8'))
        self.assertEqual(list(saved['off']), ['skill-bomb'])
        # программу перезапустили: слово игрока на месте
        app = self.start()
        self.assertIsNone(row())
        # «вернуть» — нажатием на зелёную плашку «снято»
        self.assertTrue(app.take_off({'goal': 'skill-bomb', 'on': False}))
        self.assertTrue(row()['drop'])
        self.assertTrue(app.take_off({'goal': 'skill-bomb', 'on': False}))    # повтор ничего не меняет

    def test_gem_sockets_are_kept_in_the_run(self):
        """Сколько гнёзд открыто у камня умения — слово игрока (сферу златокузнеца игра в лог не пишет): хранится в забеге.
        (Умение восхождения, чьи гнёзда открывает уровень героя, — в test_core.SocketTest: правило гнёзд план получает из
        данных игры, а умения с таким названием в каталоге этого теста нет.)"""
        plan = dict(PLAN, goals=PLAN['goals'] + [
            {'id': 'skill-mage', 'kind': 'skill', 'group': 'Навыки', 'title': 'Маг', 'need': 'riverbank'}])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        self.assertTrue(app.mark('skill-mage', 2))

        def socks():
            return next(r for r in app.view()['holders'] if r['id'] == 'skill:skill-mage')['socks']

        self.assertEqual(socks()['n'], 2)
        for bad in ({'skill': 'skill-mage', 'n': 6}, {'skill': 'skill-mage', 'n': 1}, {'skill': 'skill-mage', 'n': True},
                    {'skill': 'skill-mage', 'n': '3'}, {'skill': 'weapon-crossbow', 'n': 3}, {'skill': 'nope', 'n': 3}):
            self.assertFalse(app.set_gem_sockets(bad))
        self.assertTrue(app.set_gem_sockets({'skill': 'skill-mage', 'n': 4}))
        self.assertEqual(socks()['n'], 4)
        saved = json.loads((self.runs / ('%s.json' % app.run.id)).read_text(encoding='utf-8'))
        self.assertEqual(saved['gemSockets'], {'skill-mage': 4})
        # и когда игрок это сказал: у умения от предмета гнёзда от сферы — у предмета (core: sockets_of)
        self.assertEqual(list(saved['gemSocketsAt']), ['skill-mage'])
        self.assertIsInstance(saved['gemSocketsAt']['skill-mage'], float)
        # программу перезапустили: слово игрока на месте; «гнезда нет» до двух — запись уходит
        app = self.start()
        self.assertEqual(socks()['n'], 4)
        self.assertTrue(app.set_gem_sockets({'skill': 'skill-mage', 'n': 2}))
        saved = json.loads((self.runs / ('%s.json' % app.run.id)).read_text(encoding='utf-8'))
        self.assertEqual((saved['gemSockets'], saved['gemSocketsAt']), ({}, {}))

    def test_late_skill_waits_for_take_off(self):
        """План снял умение на пройденном шаге, а игрок нет: оно у героя и в «Опаздываю», пока не нажмут «Снять»."""
        plan = dict(PLAN, goals=PLAN['goals'] + [
            {'id': 'skill-bomb', 'kind': 'skill', 'group': 'Навыки', 'title': 'Бомба', 'need': 'riverbank',
             'until': 'riverbank'}])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        self.assertTrue(app.mark('skill-bomb', 2))
        view = app.view()
        row = next((r for r in view['holders'] if r['id'] == 'skill:skill-bomb'), None)
        self.assertEqual((row['drop'], row['dropLate']), (True, 1))     # лог кончается на Клирфелле, шаг «Снять» — раньше
        self.assertEqual([d['id'] for d in view['dropLate']], ['skill-bomb'])
        self.assertTrue(app.take_off({'goal': 'skill-bomb'}))
        view = app.view()
        self.assertIsNone(next((r for r in view['holders'] if r['id'] == 'skill:skill-bomb'), None))
        self.assertEqual(view['dropLate'], [])

    def test_level_is_set_from_a_list(self):
        # Уровень камня выбирают из списка: лесенка встаёт на выбранную ступень одним действием. Отметки
        # выше снимаются (иначе уровень не опустить), умение можно заодно взять или снять.
        plan = dict(PLAN, gemLevels=[0, 3, 6, 10, 14], goals=PLAN['goals'] + [
            {'id': 'skill-mage', 'kind': 'skill', 'group': 'Навыки', 'title': 'Маг', 'gemFrom': 2}])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        chain = ['gem2-mage', 'gem3-mage', 'gem4-mage', 'gem5-mage']

        def level():
            row = next(r for r in app.view()['holders'] if r['id'] == 'skill:skill-mage')
            part = next(p for p in row['parts'] if p['key'] == 'level')
            return (row['base']['have'] or {}).get('id'), (part['have'] or {}).get('id')

        self.assertEqual([(x['id'], x['start']) for x in next(
            p for r in app.view()['holders'] if r['id'] == 'skill:skill-mage' for p in r['parts'])['rungs']],
            [('gem2-mage', True), ('gem3-mage', False), ('gem4-mage', False), ('gem5-mage', False)])
        # камня не было: выбрали уровень 4 — умение взято и стоит на 4
        self.assertTrue(app.set_rung({'chain': chain, 'to': 'gem4-mage', 'take': {'goal': 'skill-mage', 'status': 2}}))
        self.assertEqual(level(), ('skill-mage', 'gem4-mage'))
        # опустили до 3: отметка 4 снята
        self.assertTrue(app.set_rung({'chain': chain, 'to': 'gem3-mage'}))
        self.assertEqual((level(), app._status('gem4-mage')), (('skill-mage', 'gem3-mage'), 0))
        # стартовый уровень своей отметки не требует: снимаются все
        self.assertTrue(app.set_rung({'chain': chain, 'to': None}))
        self.assertEqual((level(), app._status('gem3-mage')), (('skill-mage', 'gem2-mage'), 0))
        # «нет» — камня больше нет
        self.assertTrue(app.set_rung({'chain': chain, 'to': 'gem5-mage'}))
        self.assertTrue(app.set_rung({'chain': chain, 'to': None, 'drop': 'skill-mage'}))
        self.assertEqual((level(), app._status('gem5-mage')), ((None, None), 0))
        # чужие и кривые запросы не проходят и ничего не меняют
        before = len(app.run.marks)
        for bad in ({'chain': chain, 'to': 'weapon-crossbow'}, {'chain': ['nope'], 'to': None}, {'chain': [], 'to': None},
                    {'chain': chain, 'to': None, 'drop': 'nope'}, {'chain': [{}], 'to': None},
                    {'chain': chain, 'to': 'gem3-mage', 'take': {'goal': 'skill-mage', 'status': 0}}):
            self.assertFalse(app.set_rung(bad))
        self.assertEqual(len(app.run.marks), before)

    def test_manual_move_and_persistence(self):
        app = self.start()
        self.assertTrue(app.move_to('riverbank'))
        self.assertFalse(app.move_to('nope'))
        self.assertTrue(app.mark('weapon-crossbow', 2))
        self.assertEqual(app.view()['step']['id'], 'riverbank')
        saved = json.loads((self.runs / '20261111-200703.json').read_text(encoding='utf-8'))
        self.assertEqual(len(saved['marks']), 1)
        self.assertEqual(len(saved['moves']), 1)
        self.assertEqual(saved['plan']['steps'][1]['id'], 'clearfell')
        again = self.start()
        self.assertEqual(again.view()['step']['id'], 'riverbank')
        self.assertEqual(again.view()['slots'][0]['worn']['id'], 'weapon-crossbow')

    def test_older_hero_played_again(self):
        # В логе нет имени вошедшего героя. Новый герой сам начинает новый забег, а к прежнему герою
        # возвращает слово игрока — и действует оно с экрана выбора персонажа, а не с момента нажатия.
        app = self.start()
        a = app.run.id
        self.assertTrue(app.mark('weapon-crossbow', 2))
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('20:12:00', ': Герой (Чародейка) достигает 2 уровня')
                    + ln('20:13:00', ': Герой (Чародейка) достигает 3 уровня')
                    + node('20:14:00', 1) + node('20:14:01', 2)
                    + ln('20:30:00', CHAR_SCREEN) + area('20:31:00', 1, 'G1_1', 'Берег реки')
                    + ln('20:36:00', ': Новый (Чародейка) достигает 2 уровня'))
        self.assertTrue(app.poll_log())
        b = app.run.id
        self.assertEqual((a, b), ('20261111-200703', '20261111-203100'))
        self.assertTrue(app.mark('weapon-better', 1))
        # прежний герой снова в игре: экран персонажей, город, Клирфелл, новый уровень
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('21:00:00', CHAR_SCREEN) + area('21:01:00', 15, 'G1_town', 'Лагерь Клирфелл')
                    + area('21:02:00', 2, 'G1_2', 'Клирфелл') + ln('21:03:00', ': Герой (Чародейка) достигает 4 уровня'))
        self.assertTrue(app.poll_log())
        v = app.view()
        # без слова игрока всё это легло в новый забег; страница замечает это по уровню не по порядку
        self.assertEqual((app.run.id, v['step']['id'], v['hero']['level']), (b, 'clearfell', 4))
        self.assertEqual((v['stranger']['level'], v['stranger']['after']), (4, 2))
        self.assertEqual([(r['id'], r['current'], r['level']) for r in v['runs']], [(a, False, 3), (b, True, 4)])
        # чистое время первого забега: от старта 20:07:03 до выхода к списку героев в 20:30
        self.assertEqual(v['runs'][0]['spent'], 22 * 60 + 57)
        self.assertFalse(app.switch_run('nope'))
        self.assertFalse(app.switch_run(b))
        version = app.version
        self.assertTrue(app.switch_run(a))
        self.assertGreater(app.version, version)
        v = app.view()
        self.assertEqual((app.run.id, v['hero']['level'], v['zone']['name']), (a, 4, 'Клирфелл'))
        self.assertIsNone(v['stranger'])
        self.assertEqual(v['slots'][0]['worn']['id'], 'weapon-crossbow')      # отметки своего забега на месте
        self.assertEqual([(r['id'], r['current'], r['level'], r['zone']) for r in v['runs']],
                         [(a, True, 4, 'Клирфелл'), (b, False, 2, 'Берег реки')])
        # у каждого забега имя его героя (по первой строке об уровне); оба героя живы — играть можно любым
        self.assertEqual([(r['name'], r['fate']) for r in v['runs']], [('Герой', 'alive'), ('Новый', 'alive')])
        # второй забег после переключения: его время — от старта 20:31 до экрана героев в 21:00
        self.assertEqual(v['runs'][1]['spent'], 29 * 60)
        # из журнала нового забега чужие события ушли, его отметки остались
        left = json.loads((self.runs / (b + '.json')).read_text(encoding='utf-8'))
        self.assertEqual([e['type'] for e in left['events']], ['filter', 'zone', 'level', 'leave'])
        self.assertEqual([m['goal'] for m in left['marks']], ['weapon-better'])
        # после перезапуска — то же самое, и счёт вознесений у героя свой: третий узел — второе вознесение
        again = self.start()
        self.assertEqual(again.run.id, a)
        self.assertEqual(again.view()['slots'][0]['worn']['id'], 'weapon-crossbow')
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(node('21:10:00', 3))
        self.assertTrue(again.poll_log())
        self.assertEqual([e['n'] for e in again.run.events if e['type'] == 'ascend'], [1, 2])
        # новый герой снова начинает свой забег сам; сессию, в которой он создан, другому забегу не отдать
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('21:20:00', CHAR_SCREEN) + area('21:21:00', 1, 'G1_1', 'Берег реки'))
        self.assertTrue(again.poll_log())
        c = again.run.id
        self.assertEqual(c, '20261111-212100')
        self.assertFalse(again.switch_run(b))
        self.assertEqual(again.run.id, c)
        saved = json.loads((self.runs / 'switches.json').read_text(encoding='utf-8'))
        self.assertEqual([s['run'] for s in saved], [a])
        # Третий герой назван так же, как первый: значит, первого уже удалили (имя в игре занято, пока
        # герой есть). Потом третий гибнет — и чужая гибель в его забеге его не убивает.
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('21:25:00', ': Герой (Чародейка) достигает 2 уровня')
                    + ln('21:26:00', ': Прохожий был повержен.'))
        self.assertTrue(again.poll_log())
        fate = lambda: [(r['id'], r['name'], r['fate']) for r in again.view()['runs']]
        self.assertEqual(fate(), [(a, 'Герой', 'gone'), (b, 'Новый', 'alive'), (c, 'Герой', 'alive')])
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('21:30:00', ': Герой был повержен.') + ln('21:31:00', CHAR_SCREEN))
        self.assertTrue(again.poll_log())
        self.assertEqual(fate(), [(a, 'Герой', 'gone'), (b, 'Новый', 'alive'), (c, 'Герой', 'dead')])
        # погибшим и удалённым героем играть нельзя; живым — можно
        self.assertFalse(again.switch_run(a))
        self.assertTrue(again.switch_run(b))
        self.assertFalse(again.switch_run(c))
        # Героя, о котором лог молчит, называет ушедшим сам игрок: переключиться на него больше нельзя.
        # Текущему забегу такого не сказать; слово переживает перезапуск, и его можно взять обратно.
        self.assertTrue(again.switch_run(b) or again.run.id == b)
        self.assertFalse(again.mark_gone({'run': b, 'on': True}))                 # им сейчас играют
        self.assertFalse(again.mark_gone({'run': 'нет-такого', 'on': True}))
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('21:40:00', CHAR_SCREEN) + area('21:41:00', 1, 'G1_1', 'Берег реки') + ln('21:42:00', ': Третий (Монах) достигает 2 уровня'))
        self.assertTrue(again.poll_log())
        d = again.run.id
        self.assertTrue(again.mark_gone({'run': b, 'on': True}))
        self.assertFalse(again.mark_gone({'run': b, 'on': True}))                 # уже сказано
        rows = {r['id']: r for r in again.view()['runs']}
        self.assertEqual((rows[b]['fate'], rows[b].get('byHand'), rows[d]['fate'], rows[a].get('byHand')), ('gone', True, 'alive', None))
        self.assertFalse(again.switch_run(b))
        self.assertEqual([x['run'] for x in json.loads((self.runs / 'gone.json').read_text(encoding='utf-8'))], [b])
        third = self.start()
        self.assertEqual({r['id']: r['fate'] for r in third.view()['runs']}[b], 'gone')
        self.assertTrue(third.mark_gone({'run': b, 'on': False}))
        self.assertEqual({r['id']: r['fate'] for r in third.view()['runs']}[b], 'alive')
        self.assertEqual(json.loads((self.runs / 'gone.json').read_text(encoding='utf-8')), [])

    def test_atlas_of_the_league_by_the_players_word(self):
        """Дерево атласа общее у героев одной лиги, а лигу лог не пишет: чей атлас продолжает герой, говорит
        игрок. Взятое до героя — клики того героя из того же лога, до его гибели: погибший в «Хардкоре» уходит
        в обычную лигу и кликает уже по её атласу. Вопрос — когда герой на картах, слова нет, а в логе есть атлас
        другого героя. Узлы, взятые до лога, игрок отмечает сам. Слова переживают перезапуск (runs/atlas.json)."""
        click = lambda t, nid: ln(t, 'Successfully allocated passive skill id: %s, name: %s' % (nid, nid))
        a1, b1, c1 = 'AtlasIncursionSmall1', 'AtlasIncursionNotable1', 'AtlasIncursionSmall18'   # путь от корня
        far = 'AtlasIncursionSmall10'                                                              # далеко от них
        app = self.start()
        first = app.run.id
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('20:12:00', ': Первый (Чародейка) достигает 2 уровня')
                    + area('20:20:00', 65, 'G_Endgame_Town', 'Убежище') + click('20:21:00', a1) + click('20:21:05', b1)
                    + ln('20:25:00', ': Первый был повержен.') + click('20:26:00', far)      # после гибели — другая лига
                    + ln('20:30:00', CHAR_SCREEN) + area('20:31:00', 1, 'G1_1', 'Берег реки')
                    + ln('20:36:00', ': Второй (Чародейка) достигает 2 уровня'))
        self.assertTrue(app.poll_log())
        second = app.run.id
        a = app.view()['atlas']
        # в кампании не спрашивают: атласа у героя ещё нет
        self.assertEqual((a['open'], a['ask'], a['from'], a['offers']), (False, False, None, []))
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(area('20:40:00', 65, 'G_Endgame_Town', 'Убежище') + click('20:41:00', c1))
        self.assertTrue(app.poll_log())
        a = app.view()['atlas']
        # на картах, слова нет — но свой клик сам по себе не от взятого, а рядом с узлом первого героя: атлас тот же,
        # программа узнала это по логу и не спрашивает
        self.assertEqual((a['ask'], a['from'], a['how'], a['with'], a['have'], a['gaps']),
                         (False, None, 'log', ['Первый'], [a1, b1, c1], []))
        self.assertEqual([(o['run'], o['names'], o['nodes'], o['on'], o['fit']) for o in a['offers']],
                         [(first, ['Первый'], 2, True, True)])
        self.assertFalse(app.atlas_answer({'run': second}))          # свой же забег
        self.assertFalse(app.atlas_answer({'run': 'нет-такого'}))
        self.assertTrue(app.atlas_answer({'run': first}))
        a = app.view()['atlas']
        self.assertEqual((a['ask'], a['from'], a['how'], a['have'], a['before'], a['gaps']),
                         (False, first, 'word', [a1, b1, c1], {a1: first, b1: first}, []))
        self.assertEqual([(o['run'], o['on']) for o in a['offers']], [(first, True)])
        # слово переживает перезапуск; файл забега первого героя для этого не нужен
        (self.runs / (first + '.json')).unlink()
        again = self.start()
        self.assertEqual((again.run.id, again.view()['atlas']['have']), (second, [a1, b1, c1]))
        # «новый атлас»: только свои клики — и проверка зовёт отметить взятое до лога; слово игрока важнее лога
        self.assertTrue(again.atlas_answer({'run': ''}))
        a = again.view()['atlas']
        self.assertEqual((a['ask'], a['from'], a['how'], a['have'], [g['id'] for g in a['gaps']]), (False, '', 'word', [c1], [c1]))
        self.assertFalse(again.atlas_mark({'node': 'AtlasIncursionStart_', 'on': True}))     # корень
        self.assertFalse(again.atlas_mark({'node': 'нет-такого', 'on': True}))
        self.assertFalse(again.atlas_mark({'node': b1, 'on': False}))                        # отметки нет
        self.assertTrue(again.atlas_mark({'node': b1, 'on': True}))
        self.assertFalse(again.atlas_mark({'node': b1, 'on': True}))                         # уже отмечен
        a = again.view()['atlas']
        self.assertEqual((a['have'], a['before'], a['gaps']), ([b1, c1], {b1: 'hand'}, []))
        self.assertEqual(json.loads((self.runs / 'atlas.json').read_text(encoding='utf-8')), {'from': {second: ''}, 'had': {second: [b1]}})
        self.assertTrue(again.atlas_mark({'node': b1, 'on': False}))
        self.assertEqual(again.view()['atlas']['before'], {})
        # Герой, чей атлас продолжили, видит и клики продолжившего: атлас один на двоих.
        self.assertTrue(again.atlas_answer({'run': first}))
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('21:00:00', CHAR_SCREEN) + area('21:01:00', 1, 'G1_1', 'Берег реки')
                    + ln('21:02:00', ': Третий (Монах) достигает 2 уровня') + area('21:10:00', 65, 'G_Endgame_Town', 'Убежище'))
        self.assertTrue(again.poll_log())
        a = again.view()['atlas']
        # третий герой: в логе один атлас (первый и второй — один), он и предложен — по герою, кликавшему последним;
        # кнопка называет всех его героев
        self.assertEqual((a['ask'], [(o['run'], o['names'], o['nodes'], o['on']) for o in a['offers']]),
                         (True, [(second, ['Первый', 'Второй'], 3, False)]))

    def test_atlas_is_found_by_the_log(self):
        """Чей атлас продолжает герой, программа узнаёт сама — по правилу игры: узел атласа берут только рядом со
        взятым. Клик героя сам по себе не от взятого, а рядом с узлом атласа другого героя — значит, атлас тот же.
        Клики считаются по герою, которого называют строки лога, а не по забегу: здесь «Первый» доиграл после гибели
        «Второго» в его забеге (программе об этом не сказали), и его клик раньше терялся вместе с забегом погибшего.
        Когда лог не решает (первый клик — рядом с корнем дерева), программа спрашивает, а кнопка называет героев атласа."""
        click = lambda t, nid: ln(t, 'Successfully allocated passive skill id: %s, name: %s' % (nid, nid))
        a1, b1, c1, d1 = 'AtlasIncursionSmall1', 'AtlasIncursionNotable1', 'AtlasIncursionSmall18', 'AtlasIncursionNotable4'
        e1 = 'AtlasIncursionSmall16'                                      # рядом с корнем дерева
        app = self.start()
        first = app.run.id
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('20:12:00', ': Первый (Чародейка) достигает 2 уровня')
                    + area('20:20:00', 65, 'G_Endgame_Town', 'Убежище') + click('20:21:00', a1) + click('20:21:05', b1)
                    + ln('20:30:00', CHAR_SCREEN) + area('20:31:00', 1, 'G1_1', 'Берег реки')
                    + ln('20:36:00', ': Второй (Чародейка) достигает 2 уровня') + ln('20:38:00', ': Второй был повержен.')
                    # снова играют «Первым», а программе не сказали: события идут в забег «Второго»
                    + ln('20:39:00', CHAR_SCREEN) + area('20:40:00', 65, 'G_Endgame_Town', 'Убежище')
                    + ln('20:41:00', ': Первый (Чародейка) достигает 3 уровня') + click('20:42:00', c1)
                    + ln('20:50:00', CHAR_SCREEN) + area('20:51:00', 1, 'G1_1', 'Берег реки')
                    + ln('20:52:00', ': Третий (Монах) достигает 2 уровня')
                    + area('20:55:00', 65, 'G_Endgame_Town', 'Убежище') + click('20:56:00', d1))
        self.assertTrue(app.poll_log())
        third = app.run.id
        self.assertEqual(len({first, third} | set(app.runs)), 3)
        a = app.view()['atlas']
        # клик «Третьего» стоит только на клике «Первого» из забега погибшего «Второго»: атлас «Первого», узнан по логу
        self.assertEqual((a['ask'], a['from'], a['how'], a['with'], a['have'], a['gaps']),
                         (False, None, 'log', ['Первый'], [a1, b1, c1, d1], []))
        self.assertEqual(a['before'], {a1: first, b1: first, c1: first})
        self.assertEqual([(o['run'], o['names'], o['nodes'], o['on'], o['fit']) for o in a['offers']],
                         [(first, ['Первый'], 3, True, True)])
        # четвёртый герой берёт узел рядом с корнем: так можно и в новом атласе — лог не решает, программа спрашивает;
        # атлас «Первого» и «Третьего» — один (узнан по логу), его кнопка называет обоих
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('21:00:00', CHAR_SCREEN) + area('21:01:00', 1, 'G1_1', 'Берег реки')
                    + ln('21:02:00', ': Четвёртый (Монах) достигает 2 уровня')
                    + area('21:05:00', 65, 'G_Endgame_Town', 'Убежище') + click('21:06:00', e1))
        self.assertTrue(app.poll_log())
        a = app.view()['atlas']
        self.assertEqual((a['ask'], a['from'], a['how'], a['with'], a['have'], a['gaps']), (True, None, None, [], [e1], []))
        self.assertEqual([(o['run'], o['names'], o['nodes'], o['on'], o['fit']) for o in a['offers']],
                         [(third, ['Первый', 'Третий'], 4, False, False)])
        self.assertTrue(app.atlas_answer({'run': third}))
        a = app.view()['atlas']
        self.assertEqual((a['ask'], a['from'], a['how'], a['with'], a['have']),
                         (False, third, 'word', ['Первый', 'Третий'], [a1, b1, c1, d1, e1]))
        self.assertEqual(a['before'], {a1: first, b1: first, c1: first, d1: third})

    def test_filter_check_and_archive(self):
        root = Path(self.tmp.name)
        fdir = root / 'OnlineFilters'
        fdir.mkdir()
        (fdir / 'f1').write_text('Hide\n\tRarity Magic\n\tClass == "Sceptres"\n\nShow\n\tRarity Magic\n',
                                 encoding='utf-8')
        ts = core.line_ts('2026/11/11 20:07:04 x')
        os.utime(fdir / 'f1', (ts, ts))
        plan = dict(PLAN, goals=PLAN['goals'] + [
            {'id': 'sc', 'group': 'Проверка', 'title': 'Скипетр',
             'probe': {'Class': 'Sceptres', 'BaseType': 'Rattling Sceptre', 'Rarity': 'Magic'}},
            {'id': 'cb', 'group': 'Проверка', 'title': 'Самострел',
             'probe': {'Class': 'Crossbows', 'BaseType': 'Makeshift Crossbow'}},
            {'id': 'plain', 'group': 'Проверка', 'title': 'Без проверки'},
            # база для карт: в зоне первого акта она не падает — фильтру нечего скрывать, проверки нет
            {'id': 'far', 'group': 'Проверка', 'title': 'Скипетр для карт',
             'probe': {'Class': 'Sceptres', 'BaseType': 'Omen Sceptre', 'Rarity': 'Magic', 'DropLevel': 65}}])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = server.App(self.log, self.plan, self.runs, fdir, root / 'filters')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        v = app.view()
        goals = {g['id']: g for grp in v['groups'] for g in grp['goals']}
        self.assertEqual(goals['sc']['ground'], 'hide')
        self.assertEqual(goals['cb']['ground'], 'show')
        self.assertIsNone(goals['plain']['ground'])
        self.assertIsNone(goals['far']['ground'])
        self.assertNotIn('samples', v['filter'])            # своих образцов «что показывает» у программы больше нет
        ev = [e for e in app.run.events if e['type'] == 'filter'][-1]
        dst = app.archive_filter(ev)
        self.assertEqual(dst.name, 'f1_20261111-200704_abc12345.filter')
        self.assertTrue(dst.exists())
        # файл в папке игры уже переписан более поздней версией: копию под старым именем не делаем
        os.utime(fdir / 'f1', (ts + 900, ts + 900))
        self.assertIsNone(app.archive_filter(ev))

    def test_filter_loaded_before_maps_is_checked_for_maps(self):
        """Фильтр для карт загружают в убежище: его правила начинаются с уровня карт (AreaLevel >= 65), а последняя
        боевая зона — зона кампании 64-го уровня. Шаг «Выход на карты» своей боевой зоны не имеет: фильтр
        проверяется для этапа карт впереди — цель не «скрыта». В боевой зоне проверяется её уровень."""
        root = Path(self.tmp.name)
        fdir = root / 'OnlineFilters'
        fdir.mkdir()
        (fdir / 'f1').write_text('Show\n\tAreaLevel >= 65\n\tClass == "Sceptres"\n\tBaseType == "Rattling Sceptre"\n\n'
                                 'Hide\n\tClass == "Sceptres"\n', encoding='utf-8')
        plan = dict(PLAN, steps=PLAN['steps'] + [{'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Выход на карты'},
                                                 {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'}],
                    goals=PLAN['goals'] + [{'id': 'sc', 'group': 'Проверка', 'title': 'Скипетр', 'probe': {
                        'Class': 'Sceptres', 'BaseType': 'Rattling Sceptre', 'Rarity': 'Normal', 'DropLevel': 1}}])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')

        def look(log):
            self.log.write_text(log, encoding='utf-8')
            app = server.App(self.log, self.plan, self.runs, fdir, root / 'filters')
            with app.cond:
                app.load_plan()
                app.poll_log(initial=True)
                app.attach_run()
            v = app.view()
            goals = {g['id']: g for grp in v['groups'] for g in grp['goals']}
            return v['step']['id'], v['filter']['level'], goals['sc']['ground']

        camp = LOG + area('21:00:00', 64, 'G1_2', 'Клирфелл')
        self.assertEqual(look(camp), ('clearfell', 64, 'hide'))
        hub = camp + area('21:10:00', 65, 'G_Endgame_Town', 'Убежище в зиккурате')
        self.assertEqual(look(hub), ('maps', 65, 'show'))
        self.assertEqual(look(hub + area('21:20:00', 67, 'MapAugury', 'Карта')), ('maps-65', 67, 'show'))

    def test_filter_sample_follows_the_goal_name(self):
        """Образец для проверки фильтра называет сама цель-предмет: её переименовали — проверяется новая база.
        От записанного образца остаются редкость и слово класса."""
        root = Path(self.tmp.name)
        fdir = root / 'OnlineFilters'
        fdir.mkdir()
        # игра 1.0: щиты — три класса (в фильтре — «Tower Shields», «Crest Shields», «Targes»): «Shields» без «==» — часть
        # названия класса, ей отвечают ростовые и гербовые щиты 1.0 и слово класса прежней записи образца («Shields»)
        (fdir / 'f1').write_text('Hide\n\tClass "Shields"\n\tBaseEnergyShield == 0\n\n'      # щит без энергощита скрыт
                                 'Show\n\tClass "Shields"\n\tRarity Rare\n\tDropLevel <= 16\n\n'
                                 'Hide\n\tClass "Shields"\n', encoding='utf-8')
        cat = gamedata.load(server.ROOT / 'catalog' / 'data')
        if not cat or not (cat.get('lang') or {}).get('ru'):
            self.skipTest('нет каталога данных игры')
        ru = cat['lang']['ru']['bases']
        hand = ['TowerShield', 'CrestShield', 'Focus']
        tower = gamedata.named_bases(cat, 'Ростовой щит (Tower Shield)', hand)[1]
        crest = gamedata.named_bases(cat, 'Гербовый щит (Crest Shield)', hand)[1]
        self.assertTrue(tower and crest and all('str_armour' in b['tags'] for b in tower) and all('str_int_armour' in b['tags'] for b in crest))
        late = next(b for b in sorted(crest, key=lambda b: b['level']) if b['level'] > 2 and ru.get(b['name']))
        focus = next(b for b in cat['bases'].values() if b['class'] == 'Focus' and b['level'] == 1 and ru.get(b['name'])
                     and 'runeforged' not in b['tags'])
        probe = {'Class': 'Shields', 'BaseType': 'Barricade Tower Shield', 'Rarity': 'Rare', 'DropLevel': 16}

        def ground(title, log=LOG, table=True, **more):
            goal = {k: v for k, v in dict({'id': 'shield', 'slot': 'offhand', 'title': title, 'probe': probe}, **more).items() if v is not None}
            plan = dict(PLAN, slots=PLAN['slots'] + [{'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': hand}]}],
                        goals=PLAN['goals'] + [goal])
            self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
            self.log.write_text(log, encoding='utf-8')
            app = server.App(self.log, self.plan, self.runs, fdir, root / 'filters')
            with app.cond:
                app.load_plan()
                app.poll_log(initial=True)
                app.attach_run()
            if not table:       # каталог, собранный до таблицы классов игры
                app.base_catalog['lang']['en'].pop('classNames', None)
            self.assertFalse([x for x in app.plan_problems if 'rarity' in x])
            return app.filter_check().get('shield')

        # зона 2. Ростовой щит: здесь падает младшая база семейства, энергощита у неё нет — скрыт (по записанному
        # образцу проверки не было бы вовсе: его база падает с 16-й зоны)
        self.assertEqual(ground('Ростовой щит (Tower Shield)'), 'hide')
        # цель переименовали — образец записан прежний, а проверяется гербовый щит: энергощит есть, жёлтый — показан
        self.assertEqual(ground('Гербовый щит (Crest Shield)'), 'show')
        self.assertEqual(ground('Гербовый щит (Crest Shield): жёлтый'), 'show')
        # точная база, которая здесь ещё не падает, — проверять нечего; в своей зоне — проверяется она
        name = '%s (%s)' % (ru[late['name']], late['name'])
        self.assertIsNone(ground(name))
        deep = LOG + area('21:00:00', late['level'], 'G2_2', 'Тропа Изменницы')
        self.assertEqual(ground(name, log=deep), 'show' if late['level'] <= 16 else 'hide')
        # редкость — из записанного образца: синий гербовый щит не показан
        self.assertEqual(ground('Гербовый щит (Crest Shield)', probe=dict(probe, Rarity='Magic')), 'hide')
        # предмет другого класса (щит стал фокусом): класс называет таблица классов игры — фильтр о фокусах молчит,
        # предмет виден; без таблицы слово класса образца (о щитах) к фокусу не подходит — проверки нет
        self.assertEqual(gamedata.filter_class(cat, 'Focus'), 'Foci')
        self.assertEqual(ground('%s (%s)' % (ru[focus['name']], focus['name'])), 'show')
        self.assertIsNone(ground('%s (%s)' % (ru[focus['name']], focus['name']), table=False))
        # редкость — параметр самой цели: записанный образец ей не нужен, а его редкость она перекрывает
        self.assertEqual(ground('Гербовый щит (Crest Shield)', probe=None, rarity='Rare'), 'show')
        self.assertEqual(ground('Гербовый щит (Crest Shield)', probe=None, rarity='Magic'), 'hide')
        self.assertEqual(ground('Гербовый щит (Crest Shield)', rarity='Magic'), 'hide')
        self.assertEqual(ground('Ростовой щит (Tower Shield)', probe=None, rarity='Normal'), 'hide')
        # редкость не выбрана и образца нет — проверки нет; нет таблицы классов и образца — тоже
        self.assertIsNone(ground('Гербовый щит (Crest Shield)', probe=None))
        self.assertIsNone(ground('Гербовый щит (Crest Shield)', probe=None, rarity='Rare', table=False))
        # прежняя запись: её слово класса — у цели того же класса, что база образца (ростовой щит); в 1.0 гербовый щит —
        # другой класс игры (таблицы 1.0.0.2: щиты — три класса), слово класса образца к нему не подходит — проверки нет
        self.assertEqual(ground('Ростовой щит (Tower Shield)', table=False), 'hide')
        self.assertIsNone(ground('Гербовый щит (Crest Shield)', table=False))
        # название не из игры — образец как записан: его база с 16-й зоны, здесь не падает
        self.assertIsNone(ground('жёлтый щит'))
        self.assertEqual(ground('жёлтый щит', probe=dict(probe, DropLevel=1)), 'unsure')      # защита образца неизвестна

    def test_client_language_comes_from_game_config(self):
        # Лог английского клиента: язык назван в настройках игры, строки уровня читаются по английскому шаблону
        # игры; без строки language= язык узнаётся по самому логу.
        root = Path(self.tmp.name)
        cfg = root / 'poe2_production_Config.ini'
        cfg.write_text('[LANGUAGE]\nlanguage=en\n[UI]\nitem_filter=None\n', encoding='utf-8')
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('20:40:00', ': Varra (Sorceress) is now level 9'))
        app = server.App(self.log, self.plan, self.runs, None, None, cfg)
        if not (app.base_catalog or {}).get('logs'):
            self.skipTest('в каталоге нет текстов лога')
        with app.cond:
            app.load_plan()
            app.load_config()
            app.poll_log(initial=True)
            app.attach_run()
        self.assertEqual(app.client_lang, 'en')
        self.assertEqual([e['level'] for e in app.run.events if e['type'] == 'level'], [9])
        cfg.write_text('[UI]\nitem_filter=None\n', encoding='utf-8')
        os.utime(cfg, (1, 4102444800))
        with app.cond:
            app.load_config()
        self.assertEqual(app.client_lang, 'en')
        # язык страницы, пока пользователь его не выбрал, — язык клиента игры, если на него есть перевод
        self.assertEqual(app.page_lang('auto'), 'en')
        app.client_lang = 'ru'
        self.assertEqual((app.page_lang('auto'), app.page_lang('en'), app.page_lang(None)), ('ru', 'en', 'ru'))
        app.client_lang = 'zh-Hant'                      # перевода страницы на этот язык нет — язык по умолчанию
        self.assertEqual(app.page_lang('auto'), 'en')
        app.client_lang = 'en'
        # реплики игры для поля редактора — на языке страницы
        self.assertEqual(app.speech_lines('ru')['AsalaA2DreadnoughtCutOffHisHead'], 'Сехема Асала: Дело сделано.')
        self.assertEqual(app.speech_lines('en')['AsalaA2DreadnoughtCutOffHisHead'], 'Sekhema Asala: It is done.')

    def test_tree_names_in_page_language(self):
        # карта деревьев на языке игры, кроме английского: к файлу геометрии добавлены названия узлов на этом языке (here) —
        # и по-русски тоже (в файле названия английские); по-английски — файл как есть
        app = server.App(self.log, self.plan, self.runs, None, None)
        with app.cond:
            app.load_plan()
        if not {'de', 'ru'} <= set((app.catalog or {}).get('namePacks') or ()):
            self.skipTest('в каталоге нет названий из игры на немецком и русском')
        path = Path(self.tmp.name) / 'tree.json'
        path.write_text(json.dumps({'nodes': [['fire37', 0, 0, 1, 'Volcanic Skin'], ['nope', 0, 0, 1, 'X']]}), encoding='utf-8')
        self.assertEqual(json.loads(app.geo_file(path, 'de'))['here'], {'fire37': 'Vulkanische Haut'})
        self.assertEqual(json.loads(app.geo_file(path, 'ru'))['here'], {'fire37': 'Вулканическая кожа'})
        self.assertEqual(app.geo_file(path, 'en'), path.read_bytes())

    def test_selected_filter_comes_from_game_config(self):
        root = Path(self.tmp.name)
        cfg = root / 'poe2_production_Config.ini'
        cfg.write_text('[UI]\nitem_filter_loaded_successfully=None\nitem_filter=None\n', encoding='utf-8')
        app = server.App(self.log, self.plan, self.runs, None, None, cfg)
        with app.cond:
            app.load_plan()
            self.assertTrue(app.load_config())
            app.poll_log(initial=True)
            app.attach_run()
        self.assertEqual(app.selected_filter, 'None')
        self.assertTrue(app.view()['filter']['off'])
        self.assertFalse(app.load_config())
        cfg.write_text('[UI]\nitem_filter=f1\n', encoding='utf-8')
        os.utime(cfg, (1, 4102444800))
        self.assertTrue(app.load_config())
        v = app.view()
        self.assertFalse(v['filter']['off'])
        self.assertEqual(v['filter']['name'], 'Первый')

    def test_no_filter_folder_is_fine(self):
        app = self.start()
        v = app.view()
        self.assertNotIn('samples', v['filter'])
        self.assertIsNone(v['slots'][0]['next']['ground'])

    def test_broken_plan_keeps_previous_one(self):
        app = self.start()
        self.plan.write_text('{ это не json', encoding='utf-8')
        os.utime(self.plan, (1, 4102444800))
        self.assertTrue(app.load_plan())
        self.assertIn('План не прочитан', app.plan_error)
        self.assertEqual(app.view()['step']['id'], 'clearfell')

    def copy_app(self, **more_args):
        """Программа с планом, где у доспеха есть слот, билд ведёт сопротивления, а к шагу «Клирфелл»
        на доспехе должно быть не меньше 30% сопротивления огню (цель по стату)."""
        # слотов с вещами пять: сопротивление бывает на каждом, поэтому оно обычный стат, а не редкий
        more = [{'id': s.lower(), 'name': s, 'classes': [s], 'gear': s} for s in ('Helmet', 'Gloves', 'Boots', 'Belt')]
        plan = dict(PLAN, slots=PLAN['slots'] + [{'id': 'body', 'name': 'Нательный доспех', 'classes': ['Нательные доспехи'],
                                                  'gear': 'Body Armour str_armour'}] + more,
                    stages=[{'id': 'start', 'name': 'Старт', 'stats': ['res_fire', 'res_cold', 'res_lightning', 'nope']}],
                    goals=PLAN['goals'] + [{'id': 'body-any', 'slot': 'body', 'title': 'любой', 'any': True},
                                           {'id': 'body-fire', 'slot': 'body', 'part': 'fire', 'label': 'сопротивление огню',
                                            'stat': 'res_fire', 'min': 30, 'title': 'от 30%', 'need': 'clearfell'},
                                           {'id': 'beira', 'title': 'Бейра: +10% к сопротивлению холоду',
                                            'gives': {'res_cold': 10}}])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        return self.start(**more_args)

    def test_copied_item_is_shown_and_worn(self):
        """Игрок скопировал вещь в игре: страница показывает её против слота, но сама ничего не меняет.
        «Надеть» запоминает вещь и отмечает её базу в плане одним действием. Отмены нет: надел не то — копируют то, что
        надето на деле, и снова «Надеть» (их решение 2026-11-25)."""
        app = self.copy_app()
        self.assertIn('Этап «start»: стата «nope» нет в таблице статов данных игры', app.plan_problems)
        # этап прежнего вида переведён при загрузке: сопротивления редкими не бывают — в «складываются»
        self.assertEqual(app.plan['stages'][0]['stats']['sum'], [{'id': 'res_fire'}, {'id': 'res_cold'}, {'id': 'res_lightning'}])
        v = app.view()
        self.assertEqual((v['copy'], v['wore'], v['clip']), (None, None, 'off'))
        # в буфере не вещь — ничего не запоминается
        self.assertFalse(app.take_copy('пароль от почты'))
        self.assertIsNone(app.copied)
        self.assertFalse(app.wear({'row': 'slot:body:'}))
        self.assertTrue(app.take_copy(ITEM, ts=100.0))
        c = app.view()['copy']
        row = c['rows'][0]
        # слот пуст: любая вещь лучше, и запомнить её можно
        self.assertEqual((c['at'], c['name'], c['pick'], row['verdict'], row['empty'], row['keep'], row['key']),
                         (100.0, 'Колючий спаситель', 'slot:body:', 'better', True, True, 'body/'))
        self.assertEqual((app._status('body-any'), app.run.worn), (0, {}))      # копия сама ничего не отметила
        self.assertFalse(app.wear({'row': 'slot:nowhere:'}))
        self.assertFalse(app.wear({'row': 7}))
        self.assertTrue(app.wear({'row': 'slot:body:'}))
        self.assertEqual((app._status('body-any'), app.run.worn['body/']['item']['name']), (2, 'Колючий спаситель'))
        v = app.view()
        self.assertIsNone(v['copy'])
        # окно страницы коротко говорит «НАДЕТО» — что и куда
        self.assertEqual((v['wore']['row'], v['wore']['name']), ('slot:body:', 'Колючий спаситель'))
        # отметка и вещь ушли в файл забега
        saved = json.loads((self.runs / (app.run.id + '.json')).read_text(encoding='utf-8'))
        self.assertEqual((saved['marks'][-1]['zoneName'], saved['worn']['body/']['item']['base']), ('Клирфелл', 'Полные латы'))
        # отмены нет: прежнего слова «вернуть» программа не знает — отметка и вещь на месте
        self.assertFalse(app.wear({'undo': True}))
        self.assertEqual((app._status('body-any'), sorted(app.run.worn)), (2, ['body/']))
        # «убрать» ничего не меняет
        self.assertTrue(app.take_copy(ITEM))
        before = len(app.run.marks)
        self.assertTrue(app.wear({'drop': True}))
        self.assertEqual((app.view()['copy'], len(app.run.marks), sorted(app.run.worn)), (None, before, ['body/']))
        # надел не то — снова «Надеть» тем, что надето на деле: слот помнит его, окно называет его
        self.assertTrue(app.take_copy(WINTER, ts=200.0) and app.wear({'row': 'slot:body:'}))
        self.assertEqual(app.run.worn['body/']['item']['name'], 'Зимний панцирь')
        self.assertTrue(app.take_copy(ITEM, ts=300.0) and app.wear({'row': 'slot:body:'}))
        self.assertEqual((app.run.worn['body/']['item']['name'], app.view()['wore']['name']), ('Колючий спаситель',) * 2)

    def test_the_same_item_worn_again_keeps_its_time(self):
        """Тот же предмет, скопированный и надетый ещё раз, не снимали: время надевания прежнее (камни поддержки в умении
        от него не выпадают — core). Другой предмет в слоте — новое время."""
        app = self.copy_app()
        self.assertTrue(app.take_copy(ITEM, ts=100.0) and app.wear({'row': 'slot:body:'}))
        first = app.run.worn['body/']['at']
        self.assertTrue(app.take_copy(ITEM, ts=200.0) and app.wear({'row': 'slot:body:'}))
        self.assertEqual(app.run.worn['body/']['at'], first)
        self.assertTrue(app.take_copy(WINTER, ts=300.0) and app.wear({'row': 'slot:body:'}))
        self.assertGreater(app.run.worn['body/']['at'], first)

    def test_an_item_improved_by_orbs_keeps_its_time(self):
        """Синий доспех, улучшенный сферами (усиление — второе свойство, царская сфера и возвышение — редкий с теми же
        свойствами и новыми), — тот же предмет: время надевания прежнее. Его имя меняется с каждым свойством, а база —
        та же (по каталогу). Синий, на котором прежнего свойства нет, — уже другой предмет."""
        app = self.copy_app()
        self.assertTrue(app.take_copy(MAGIC, ts=100.0) and app.wear({'row': 'slot:body:'}))
        first = app.run.worn['body/']['at']
        base = app.run.worn['body/']['item'].get('base_en')
        self.assertTrue(base)                                        # база синего — по каталогу, без слов свойств
        self.assertTrue(app.take_copy(MAGIC2, ts=200.0) and app.wear({'row': 'slot:body:'}))
        self.assertEqual(app.run.worn['body/']['at'], first)
        self.assertTrue(app.take_copy(ITEM, ts=300.0) and app.wear({'row': 'slot:body:'}))
        self.assertEqual((app.run.worn['body/']['at'], app.run.worn['body/']['item']['name'], app.run.worn['body/']['item']['base_en']),
                         (first, 'Колючий спаситель', base))
        self.assertTrue(app.take_copy(MAGIC, ts=400.0) and app.wear({'row': 'slot:body:'}))
        self.assertGreater(app.run.worn['body/']['at'], first)       # с редкого обратно на синий — другой предмет
        second = app.run.worn['body/']['at']
        self.assertTrue(app.take_copy(MAGIC.replace('+36(28-56)', '+40(28-56)'), ts=500.0) and app.wear({'row': 'slot:body:'}))
        self.assertGreater(app.run.worn['body/']['at'], second)      # другое число свойства — другой предмет

    def test_worn_item_is_remembered_and_the_next_one_is_compared_by_stats(self):
        """«Надеть» запоминает вещь целиком. Следующая вещь для слота сравнивается с ней по статам билда.
        Память лежит в файле забега; «Надеть» другой вещи и «забыть» её правят; цель по стату отмечается по ней сама."""
        # в папке картинок лежит рисунок базы «Полные латы» (имя файла — из каталога данных игры)
        icons = Path(self.tmp.name) / 'icons'
        icons.mkdir()
        (icons / 'art-bodystr07.webp').write_bytes(b'RIFF\x04\x00\x00\x00WEBP')
        app = self.copy_app(icons_dir=icons)
        self.assertTrue(app.take_copy(ITEM, ts=100.0) and app.wear({'row': 'slot:body:'}))
        v = app.view()
        body = next(r for r in v['holders'] if r['id'] == 'slot:body:')
        self.assertEqual((body['wornKey'], body['item']['name'], body['item']['base']), ('body/', 'Колючий спаситель', 'Полные латы'))
        # надетая вещь нарисована рисунком своей базы; в общий список картинок страницы рисунки баз не идут
        self.assertEqual((body['item']['icon'], v['icons']), ('art-bodystr07', []))
        # и вещь из буфера — тоже: рисунок её базы идёт в шапку карточки сравнения
        self.assertTrue(app.take_copy(WINTER, ts=150.0))
        self.assertEqual(app.view()['copy']['icon'], 'art-bodystr07')
        os.remove(icons / 'art-bodystr07.webp')
        v = app.view()
        self.assertIsNone(next(r for r in v['holders'] if r['id'] == 'slot:body:')['item']['icon'])   # файла нет — имени нет
        self.assertIsNone(v['copy']['icon'])
        self.assertTrue(app.wear({'drop': True}))
        self.assertEqual([(ln['id'], ln['value'], ln['cls']) for ln in body['item']['lines']],
                         [('res_fire', 6, 'need'), ('res_lightning', 25, 'need')])
        # у вещи три аффикса из шести; броня билду не нужна, оба сопротивления — нужны
        self.assertEqual([(c['stat'], c['free']) for c in body['item']['bar']],
                         [('res_lightning', False), ('res_fire', False), (None, False)] + [(None, True)] * 3)
        # цель по стату: огня на доспехе 6 из 30 — не сделана, и нажатием её не отметить
        fire = next(p for p in body['parts'] if p['key'] == 'fire')
        self.assertEqual((fire['stat'], fire['have'], fire['next']['id'], fire['next']['locked']), ('res_fire', None, 'body-fire', True))
        # награда маршрута идёт в стат героя помимо вещей (её видно ниже, в сравнении: порог — от суммы героя)
        self.assertTrue(app.mark('beira', 2))
        # та же вещь — «надето»
        self.assertTrue(app.take_copy(ITEM, ts=200.0))
        self.assertEqual(app.view()['copy']['rows'][0]['verdict'], 'worn')
        # другая вещь: огня и холода больше, молнии меньше — решает их сумма, «Выживаемость героя», а статы билда — под ней
        self.assertTrue(app.take_copy(WINTER, ts=300.0))
        c = app.view()['copy']
        row = c['rows'][0]
        self.assertEqual((row['verdict'], row['up'], row['down'], c['pick'], row['empty']), ('better', 1, 0, 'slot:body:', False))
        whole, *parts = row['st']['lines']
        self.assertEqual((whole['id'], whole['new'] > whole['now']), (herostats.SURVIVAL, True))
        self.assertEqual([(ln['id'], ln['now'], ln['new']) for ln in parts],
                         [('res_fire', 6, 35), ('res_cold', 0, 33), ('res_lightning', 25, 20)])
        # холод героя: 10 — награда маршрута, с новой вещью 33 + 10
        cold = next(ln for ln in row['st']['lines'] if ln['id'] == 'res_cold')
        self.assertEqual((cold['hero'], cold['heroNew']), (10, 43))
        self.assertTrue(app.wear({'row': 'slot:body:'}))
        self.assertEqual(app.run.worn['body/']['item']['name'], 'Зимний панцирь')
        body = next(r for r in app.view()['holders'] if r['id'] == 'slot:body:')
        self.assertEqual(next(p for p in body['parts'] if p['key'] == 'fire')['have']['id'], 'body-fire')   # огня 35 из 30
        # надели прежнюю снова — скопировали её и «Надеть»: в слоте снова она
        self.assertTrue(app.take_copy(ITEM, ts=350.0) and app.wear({'row': 'slot:body:'}))
        self.assertEqual(app.run.worn['body/']['item']['name'], 'Колючий спаситель')
        # память переживает перезапуск программы
        again = self.start()
        self.assertEqual(again.run.worn['body/']['item']['name'], 'Колючий спаситель')
        # «забыть»: вещь сняли, а новую не скопировали
        self.assertTrue(again.wear({'forget': 'body/'}))
        self.assertFalse(again.wear({'forget': 'body/'}))
        v = again.view()
        self.assertEqual(again.run.worn, {})
        self.assertIsNone(next(r for r in v['holders'] if r['id'] == 'slot:body:')['item'])
        # подсказка кнопки — «слот останется пустым»: отметка «надето» уходит вместе с вещью
        self.assertEqual(again._status('body-any'), 0)
        self.assertTrue(again.take_copy(WINTER, ts=400.0))
        row = again.view()['copy']['rows'][0]
        self.assertEqual((row['verdict'], row['keep'], row['empty'], str(row['answer']['why'])), ('better', True, True, 'слот пуст'))
        # слот отмечен занятым рукой, а что в нём надето, программа не видела: сравнить не с чем
        self.assertTrue(again.mark('body-any', 2))
        row = again.view()['copy']['rows'][0]
        self.assertEqual((row['verdict'], row['lost'], row['keep'], row['empty']), ('unknown', True, True, False))
        self.assertTrue(again.wear({'row': 'slot:body:'}))
        self.assertEqual(again.run.worn['body/']['item']['name'], 'Зимний панцирь')

    def test_put_on_keeps_one_item_per_slot(self):
        """Слот помнит один предмет — тот, что надет (рюкзака нет). «Надеть» вытесняет прежние записи слота (и запись
        прежнего вида — место по периоду), тот же предмет в другом слоте (его переложили) и руку, которая по правилу рук
        уходит (gone: hands.py — вторая рука, когда в основную встаёт двуручное)."""
        app = self.copy_app()
        staff = {'name': 'Посох', 'cls_id': 'Staff', 'tags': ['staff', 'twohand']}
        wand = {'name': 'Жезл', 'cls_id': 'Wand', 'tags': ['wand', 'onehand']}
        shield = {'name': 'Щит', 'cls_id': 'CrestShield', 'tags': ['shield']}
        sceptre = {'name': 'Скипетр', 'cls_id': 'Sceptre', 'tags': ['sceptre', 'onehand']}
        on = lambda **places: {k: {'item': v, 'at': 1} for k, v in places.items()}      # noqa: E731
        app.run.worn = dict(on(weapon=staff), **{'helmet/': {'item': wand, 'at': 1}})
        self.assertEqual(app.displaced('offhand/', shield), [])
        app.run.worn = {'weapon/': {'item': staff, 'at': 1}}
        self.assertEqual(app.displaced('offhand/', shield), [])                    # что уходит, решает правило рук, не «Надеть»
        self.assertEqual(app.displaced('weapon/', wand), [])                      # своё место перезаписывается
        app.run.worn = {'offhand/': {'item': shield, 'at': 1}}
        self.assertEqual(app.displaced('weapon/', staff, ['offhand']), ['offhand/'])   # посох вытесняет щит (gone)
        self.assertEqual(app.displaced('weapon/', wand), [])
        app.run.worn = {'offhand/': {'item': sceptre, 'at': 1}, 'weapon/after': {'item': wand, 'at': 1}}
        self.assertEqual(sorted(app.displaced('weapon/', dict(sceptre, at=9))), ['offhand/', 'weapon/after'])
        # целиком: запись прежнего вида уходит
        app.run.worn = {'body/old': {'item': {'name': 'Старые латы'}, 'at': 1}}
        self.assertEqual(app.view()['wornAt'], {'body': 'body/old'})
        self.assertTrue(app.take_copy(ITEM, ts=100.0) and app.wear({'row': 'slot:body:'}))
        self.assertEqual((sorted(app.run.worn), app.view()['wornAt']), (['body/'], {'body': 'body/'}))
        # «Снять» забывает все записи слота
        app.run.worn = {'body/': {'item': {'name': 'А'}, 'at': 2}, 'body/old': {'item': {'name': 'Б'}, 'at': 1}}
        self.assertTrue(app.wear({'forget': 'body/'}))
        self.assertEqual(app.run.worn, {})

    def test_copied_waystone_gets_its_own_answer(self):
        """Путевой камень из буфера — не вещь для слота: на него страница отвечает ступенью опасности,
        а вещь, которая сейчас сравнивается со слотом, остаётся на месте. Очки свойств берутся из базы
        знаний, и она перечитывается при изменении файла."""
        folder = Path(self.tmp.name) / 'knowledge'
        folder.mkdir()
        path = folder / 'waystones.json'

        def know(pen):
            path.write_text(json.dumps({'mods': {
                'MapMonsterLifeIncrease': {'points': 0},
                'MapMonstersElementalPenetration': {'points': pen, 'why': 'пробивание'}}}), encoding='utf-8')

        know(3)
        app = self.start(knowledge_dir=folder)
        if not app.catalog or not app.catalog.get('waystones'):
            self.skipTest('каталог данных игры не собран')
        # здесь — очки по таблице: чисел героя нет (по числам героя окно проверяет planner.test_bossview)
        app._boss_view = lambda v, lang: v.update(bz=None)
        self.assertTrue(app.load_know())
        self.assertFalse(app.load_know())                    # файл не менялся — второй раз не читается
        self.assertIsNone(app.view()['way'])
        self.assertTrue(app.take_copy(ITEM, ts=100.0))
        self.assertTrue(app.take_copy(WAYSTONE, ts=200.0))
        v = app.view()
        self.assertEqual(v['copy']['at'], 100.0)             # вещь для слота осталась
        # у вещи — паспорт: её статы суммой (броня доспеха здесь — свойство самой вещи, в сумму не идёт);
        # скорость −5 — штраф базы «Полные латы», которого на самой вещи не написано
        self.assertEqual({r['id']: r['value'] for r in v['copy']['stats']['rows']},
                         {'speed': -5, 'res_fire': 6, 'res_lightning': 25})
        w = v['way']
        self.assertEqual((w['at'], w['tier'], w['area'], w['verdict'], w['score']), (200.0, 4, 68, 'fair', 3))
        self.assertEqual((w['by'], w['why'], w['bz']), ('table', 'hero', None))
        self.assertEqual([(r['fam'], r['pts'], r['val']) for r in w['rows']],
                         [('MapMonstersElementalPenetration', 3, '8%'), ('MapMonsterLifeIncrease', 0, '+10%')])
        self.assertEqual(w['over'], 68 - v['hero']['level'])
        # остальным свойствам игры очки в этом файле не заданы — страница об этом скажет
        self.assertTrue(any('не заданы очки' in p for p in v['wayProblems']))
        # базу знаний поправили: ответ по тому же камню меняется без новой копии
        know(9)
        os.utime(path, (time.time() + 5, time.time() + 5))
        self.assertTrue(app.load_know())
        self.assertEqual(app.view()['way']['verdict'], 'deadly')
        # обычная вещь после камня: окно камня остаётся, вещь встаёт к своему слоту
        self.assertTrue(app.take_copy(ITEM, ts=300.0))
        v = app.view()
        self.assertEqual((v['copy']['at'], v['way']['at']), (300.0, 200.0))

    def test_comparison_leaves_the_page_by_itself(self):
        """Сравнение скопированной вещи само уходит со страницы через минуту после копии. Продлить его
        нельзя: вещь копируют в игре заново. «Надеть» и «убрать» работают как раньше."""
        app = self.copy_app()
        self.assertFalse(app.expire_copy())                      # копии нет — убирать нечего
        self.assertTrue(app.take_copy(ITEM, ts=1000.0))
        self.assertEqual(app.view()['copy']['until'], 1000.0 + server.COPY_SECONDS)
        self.assertFalse(app.expire_copy(now=1059.0))
        self.assertIsNotNone(app.view()['copy'])
        self.assertTrue(app.expire_copy(now=1060.0))
        self.assertEqual((app.view()['copy'], app.run.worn, app._status('body-any')), (None, {}, 0))   # ничего не отмечено
        self.assertFalse(app.expire_copy(now=2000.0))
        # продлить сравнение нельзя: такого слова у программы нет
        self.assertTrue(app.take_copy(ITEM, ts=3000.0))
        self.assertFalse(app.wear({'hold': True}))
        self.assertEqual(app.view()['copy']['until'], 3060.0)
        # новая копия той же или другой вещи начинает свою минуту заново
        self.assertTrue(app.take_copy(WINTER, ts=5000.0))
        self.assertEqual(app.view()['copy']['until'], 5060.0)
        self.assertTrue(app.expire_copy(now=5060.0))

    def test_the_window_stays_until_its_answer(self):
        """Счёт урона новому герою бывает долог (pobcount.WAIT): пока ответа нет, сравнение само не уходит, а готов он — прочесть его успевают. Счёт, что
        не кончится вовсе, окна навсегда не оставит."""
        from unittest import mock
        app = self.copy_app()
        waits, clock = [True], [1000.0]
        with mock.patch.object(app, '_count_hold', lambda _cp: waits[0]), mock.patch.object(server.time, 'time', lambda: clock[0]):
            self.assertTrue(app.take_copy(ITEM, ts=1000.0))
            app.view()
            self.assertEqual([app.expire_copy(now=x) for x in (1059.0, 1061.0, 1119.0)], [False] * 3)
            waits[0], clock[0] = False, 1070.0
            app._bump()
            self.assertEqual(app.view()['copy']['until'], 1070.0 + server.READ_SECONDS)
            self.assertEqual([app.expire_copy(now=x) for x in (1089.0, 1090.0)], [False, True])
            # ответ пришёл быстро — минута прежняя
            self.assertTrue(app.take_copy(WINTER, ts=2000.0))
            waits[0], clock[0] = True, 2001.0
            app.view()
            waits[0], clock[0] = False, 2009.0
            app._bump()
            self.assertEqual(app.view()['copy']['until'], 2060.0)
            waits[0] = True
            self.assertTrue(app.take_copy(ITEM, ts=3000.0))
            app.view()
            self.assertEqual([app.expire_copy(now=x) for x in (3119.0, 3120.0)], [False, True])

    def test_clipboard_gives_only_items(self):
        """Из буфера дальше уходит только текст вещи; то, что лежало в нём до запуска, не читается."""
        class Fake:
            def __init__(self):
                self.n, self.value, self.reads = 0, 'пароль, скопированный до запуска', 0

            def seq(self):
                return self.n

            def text(self):
                self.reads += 1
                return self.value

        src, got = Fake(), []
        w = clip.Watcher(src, got.append)
        self.assertFalse(w.poll())
        self.assertEqual(src.reads, 0)                       # буфер не менялся — его не читали
        src.n, src.value = 1, 'письмо другу'
        self.assertFalse(w.poll())
        self.assertEqual((got, src.reads), ([], 1))
        src.n, src.value = 2, ITEM
        self.assertTrue(w.poll())
        self.assertFalse(w.poll())                           # та же копия второй раз не читается
        self.assertEqual((got, src.reads), ([ITEM], 2))
        src.n, src.value = 3, None                           # окно игры не активно: буфер не отдан
        self.assertFalse(w.poll())
        self.assertEqual(got, [ITEM])
        # пробный «буфер» из файла
        path = Path(self.tmp.name) / 'clip.txt'
        f = clip.FileClipboard(path)
        self.assertEqual((f.seq(), f.text()), (None, None))
        w = clip.Watcher(f, got.append)
        path.write_text(ITEM, encoding='utf-8')
        self.assertTrue(w.poll())
        self.assertEqual(len(got), 2)

    @unittest.skipUnless(sys.platform == 'win32', 'клавиши в игре — Windows')
    def test_keys_are_held_only_while_the_game_is_in_front(self):
        """«Надеть» (F2) и «Закрыть» (F3) регистрируются в системе, только пока впереди окно игры, и снимаются, когда
        впереди другое (там клавиши работают как обычно); нажатие — своё действие у каждой. Клавишу держит другая
        программа — «busy» у неё одной, повторная попытка только при следующем переходе в игру. Игра заняла клавишу (выбор
        сменился) — программа переходит на другую. Системные вызовы подменены: настоящие клавиши не регистрируются."""
        class User32:
            def __init__(self):
                self.calls, self.taken, self.queue = [], set(), []

            def RegisterHotKey(self, hwnd, kid, mods, key):
                self.calls.append(('reg', kid, mods, key))
                return key not in self.taken

            def UnregisterHotKey(self, hwnd, kid):
                self.calls.append(('unreg', kid))
                return True

            def PeekMessageW(self, ref, hwnd, lo, hi, remove):
                if not self.queue:
                    return False
                ref._obj.wParam = self.queue.pop(0)
                return True

        F2, F3, F7 = 0x71, 0x72, 0x76
        game, pressed, choice = [False], [], [clip.pick_keys()]
        k = clip.WinKeys(lambda: game[0], lambda: choice[0],
                         {'wear': lambda: pressed.append('wear'), 'close': lambda: pressed.append('close')})
        u = k.user32 = User32()
        self.assertEqual(choice[0], {'wear': F2, 'close': F3})
        k.step()
        self.assertEqual((k.state, u.calls), ({'wear': 'idle', 'close': 'idle'}, []))   # игра не впереди — клавиши свободны
        game[0] = True
        k.step()
        self.assertEqual((k.state, sorted(c[3] for c in u.calls)), ({'wear': 'on', 'close': 'on'}, [F2, F2, F3]))
        # одиночные клавиши; «Сравнить / Надеть» слушается ещё и с зажатым Alt (игрок держит его, чтобы видеть тиры)
        self.assertEqual(sorted(c[2] for c in u.calls), [clip.MOD_NOREPEAT, clip.MOD_NOREPEAT, clip.MOD_NOREPEAT | clip.MOD_ALT])
        u.queue = [clip.KEY_IDS['close'], clip.KEY_IDS['wear']]
        k.step()
        self.assertEqual(pressed, ['close', 'wear'])
        game[0] = False
        k.step()
        self.assertEqual((k.state['wear'], k.held, [c[0] for c in u.calls[-2:]]), ('idle', {}, ['unreg', 'unreg']))
        # F3 держит другая программа: «busy» только у «Закрыть», и каждые 50 мс её не перехватывают
        u.taken, game[0] = {F3}, True
        k.step()
        k.step()
        self.assertEqual((k.state, [c[3] for c in u.calls if c[0] == 'reg'].count(F3)), ({'wear': 'on', 'close': 'busy'}, 2))
        # игра заняла F2 (игрок переназначил клавиши): «Надеть» переходит на F3, «Закрыть» — на F7 (F4 программа не
        # берёт: Alt+F4 закрывает игру)
        u.taken = set()
        choice[0] = clip.pick_keys({F2})
        k.step()
        self.assertEqual((k.held, k.state), ({'wear': F3, 'close': F7}, {'wear': 'on', 'close': 'on'}))

    def test_game_keys_from_the_config_decide_which_keys_the_program_takes(self):
        """Клавиши игры — из её файла настроек: привязки обоих режимов управления, только без модификаторов. Программа
        берёт первые свободные функциональные клавиши: «Сравнить / Надеть» и «Закрыть» — по умолчанию F2 и F3,
        «Программа ↔ игра» — F7 (F4 не берётся: Alt+F4 закрывает игру; F5 оставлена программам торговли)."""
        cfg = ('[GENERAL]\nuser_input_mode=wasd\n[ACTION_KEYS]\nperformance_overlay=112\nuse_bound_skill9=113 2\n'
               'take_screenshot=119\n[WASD_ACTION_KEYS]\nmove_up=87\n[UI]\nwhatever=113\n')
        taken = clip.game_keys(cfg)
        self.assertEqual(taken, {112, 119, 87})            # Ctrl+F2 и строка не из раздела привязок не в счёт
        self.assertEqual(clip.pick_keys(taken), {'wear': 0x71, 'close': 0x72})
        self.assertEqual(clip.pick_keys(clip.game_keys(cfg + '[WASD_ACTION_KEYS]\nfoo=113\n')), {'wear': 0x72, 'close': 0x76})
        self.assertEqual(clip.pick_keys(taken, clip.ALL_KEYS), {'wear': 0x71, 'close': 0x72, 'app': 0x76})
        self.assertNotIn(0x73, clip.pick_keys(set(), ('a', 'b', 'c', 'd', 'e', 'f', 'g')).values())   # F4 — никогда
        # клавиша подробного описания предмета (с ней игра копирует тиры): из настроек игры, без модификаторов
        self.assertEqual(clip.game_key(cfg + '[ACTION_KEYS]\nshow_advanced_item_descriptions=18\n', 'show_advanced_item_descriptions'), 18)
        self.assertIsNone(clip.game_key(cfg + '[ACTION_KEYS]\nshow_advanced_item_descriptions=18 2\n', 'show_advanced_item_descriptions'))
        self.assertIsNone(clip.game_key(cfg, 'show_advanced_item_descriptions'))
        self.assertEqual((clip.key_name(0x71), clip.key_name(0x7A), clip.key_name(0x56), clip.key_name(None)),
                         ('F2', 'F11', None, None))
        # программа читает клавиши вместе с фильтром; сменились — страница узнаёт новые
        root = Path(self.tmp.name)
        path = root / 'poe2_production_Config.ini'
        path.write_text('[UI]\nitem_filter=None\n', encoding='utf-8')
        app = server.App(self.log, self.plan, self.runs, None, None, path)
        with app.cond:
            app.load_plan()
            app.load_config()
            app.poll_log(initial=True)
            app.attach_run()
        self.assertEqual(app.key_choice, {'wear': 0x71, 'close': 0x72, 'app': 0x76})
        self.assertEqual(app.copy_mod, clip.VK_MENU)                          # в настройках клавиши нет — Alt
        path.write_text('[ACTION_KEYS]\nfoo=113\nshow_advanced_item_descriptions=20\n[UI]\nitem_filter=None\n', encoding='utf-8')
        os.utime(path, (1, 4102444800))
        before = app.version
        with app.cond:
            app.load_config()
        self.assertEqual((app.key_choice, app.version > before),
                         ({'wear': 0x72, 'close': 0x76, 'app': 0x75}, True))
        self.assertEqual(app.copy_mod, 20)

    def test_own_copy_key_reads_once_and_gives_the_clipboard_back(self):
        """Своя копия по клавише: одно нажатие игрока — одна копия в игре, одно чтение буфера, и в буфере снова то, что
        лежало до нажатия. Под курсором не предмет — буфер не трогается. Окно игры не впереди — в чужое окно ничего не
        нажимается. Слежение за буфером своих перемен за новую копию не принимает. Буфер и клавиши подменены."""
        class Fake:
            def __init__(self):
                self.n, self.value, self.front, self.answer = 5, 'пароль', True, ITEM
                self.sent, self.restored, self.reads = [], [], 0

            def seq(self):
                return self.n

            def text(self):
                self.reads += 1
                return self.value

            def game_in_front(self):
                return self.front

            def snapshot(self):
                return [(13, self.value)]

            def restore(self, snap):
                self.restored.append(snap)
                self.n, self.value = self.n + 1, snap[0][1]
                return True

            def send_copy(self, mod):
                self.sent.append(mod)
                if self.answer is not None:                 # игра кладёт текст предмета под курсором в буфер
                    self.n, self.value = self.n + 1, self.answer

        src, got = Fake(), []
        w = clip.Watcher(src, got.append)
        c = clip.Copier(src, w, mod=lambda: 20, wait=0.2, pause=0.001)
        self.assertEqual(c.grab(), ITEM)
        self.assertEqual((src.sent, src.reads), ([20], 1))                    # клавиша подробного описания — из настроек
        self.assertEqual((src.value, src.restored), ('пароль', [[(13, 'пароль')]]))   # буфер — как до нажатия
        self.assertFalse(w.poll())                                            # возврат буфера — не новая копия
        self.assertEqual((src.reads, got), (1, []))
        # под курсором не предмет: игра ничего не положила — буфер не открывали и не меняли
        src.answer = None
        self.assertIsNone(c.grab())
        self.assertEqual((len(src.sent), src.reads, len(src.restored)), (2, 1, 1))
        # в буфер легло не то (чужая программа успела раньше игры): дальше не идёт, прежнее возвращается
        src.answer = 'не предмет'
        self.assertIsNone(c.grab())
        self.assertEqual((src.value, len(src.restored)), ('пароль', 2))
        # окно игры не впереди — ни клавиш, ни чтения
        src.front, src.answer = False, ITEM
        self.assertIsNone(c.grab())
        self.assertEqual((len(src.sent), src.reads), (3, 2))
        # обычное Ctrl+Alt+C самим игроком работает как раньше
        src.front, src.n, src.value = True, src.n + 1, ITEM
        self.assertTrue(w.poll())
        self.assertEqual(got, [ITEM])

    def test_one_key_compares_and_then_wears(self):
        """Одна клавиша в игре: по предмету под курсором — сравнить; по тому же предмету ещё раз — «Надеть». Новый
        предмет при открытом сравнении — новое сравнение, а не «Надеть» (предметы перебирают подряд). Второе нажатие
        сразу за первым (случайное) ничего не отмечает. Под курсором не предмет — ничего."""
        app = self.copy_app()
        self.assertFalse(app.hotkey_item(None, now=90.0))
        self.assertTrue(app.hotkey_item(ITEM, now=100.0))                     # сравнить
        self.assertEqual((app.copied['name'], app.view()['copy']['at'], app.run.worn), ('Колючий спаситель', 100.0, {}))
        self.assertFalse(app.hotkey_item(ITEM, now=100.2))                    # тут же ещё раз — случайное: не «Надеть»
        self.assertFalse(app.hotkey_item(None, now=102.0))                    # под курсором пусто — не «Надеть»
        self.assertEqual(app.run.worn, {})
        self.assertTrue(app.hotkey_item(WINTER, now=103.0))                   # другой предмет — новое сравнение
        self.assertEqual((app.copied['name'], app.run.worn), ('Зимний панцирь', {}))
        self.assertTrue(app.hotkey_item(ITEM, now=106.0))                     # вернулись к первому — снова сравнение
        self.assertEqual((app.copied['name'], app.run.worn), ('Колючий спаситель', {}))
        # тот же ещё раз через треть секунды — уже «Надеть» (было: не раньше секунды — нажимали трижды)
        self.assertTrue(app.hotkey_item(ITEM.replace('\n', '\r\n') + '\r\n', now=106.35))
        self.assertEqual((app.run.worn['body/']['item']['name'], app.copied), ('Колючий спаситель', None))
        self.assertTrue(app.hotkey_item(ITEM, now=112.0))                     # надетый предмет ещё раз — просто показать
        self.assertEqual(app.view()['copy']['rows'][0]['verdict'], 'worn')
        self.assertFalse(app.hotkey_item(ITEM, now=115.0))                    # и «Надеть» по нему — уже нечего
    @unittest.skipUnless(sys.platform == 'win32', 'клавиши в игре — Windows')
    def test_extra_keys_are_held_only_with_an_action_and_on_their_own_condition(self):
        """«Программа ↔ игра» программа держит, только если для неё есть действие, и слушает её и когда впереди окно
        самой программы — иначе из него не вернуться в игру той же клавишей. «Сравнить / Надеть» слушается и с зажатым
        Alt (игрок держит его, чтобы видеть тиры)."""
        class User32:
            def __init__(self):
                self.held, self.queue = {}, []

            def RegisterHotKey(self, hwnd, kid, mods, key):
                self.held[kid] = (key, mods & clip.MOD_ALT)
                return True

            def UnregisterHotKey(self, hwnd, kid):
                self.held.pop(kid, None)
                return True

            def PeekMessageW(self, ref, hwnd, lo, hi, remove):
                if not self.queue:
                    return False
                ref._obj.wParam = self.queue.pop(0)
                return True

        ids, game, own, pressed = clip.KEY_IDS, [False], [False], []
        press = {name: (lambda n=name: pressed.append(n)) for name in ('wear', 'close', 'app')}
        k = clip.WinKeys(lambda: game[0], lambda: clip.pick_keys(names=clip.ALL_KEYS), press,
                         {'app': lambda: game[0] or own[0]})
        u = k.user32 = User32()
        k.step()
        self.assertEqual((u.held, set(k.state.values())), ({}, {'idle'}))
        game[0] = True
        k.step()
        self.assertEqual(u.held, {ids['wear']: (0x71, 0), ids['wear'] + clip.ALT_ID: (0x71, clip.MOD_ALT),
                                  ids['close']: (0x72, 0), ids['app']: (0x76, 0)})
        u.queue = [ids['wear'], ids['app'], ids['wear'] + clip.ALT_ID]
        k.step()
        self.assertEqual(pressed, ['wear', 'app', 'wear'])
        # впереди окно программы: держится одна «Программа ↔ игра»
        game[0], own[0] = False, True
        k.step()
        self.assertEqual((u.held, k.state['app'], k.state['wear']), ({ids['app']: (0x76, 0)}, 'on', 'idle'))
        u.queue = [ids['app']]
        k.step()
        self.assertEqual(pressed, ['wear', 'app', 'wear', 'app'])
        own[0] = False
        k.step()
        self.assertEqual(u.held, {})
        # без действия клавиша не берётся вовсе: игрок её не теряет
        k = clip.WinKeys(lambda: True, lambda: clip.pick_keys(names=clip.ALL_KEYS), {'wear': print, 'close': print})
        u = k.user32 = User32()
        k.step()
        self.assertEqual((sorted(k.state), ids['app'] in u.held), (['close', 'wear'], False))
    def test_versions_of_the_program_and_of_the_game(self):
        """Версия программы — «версия игры, под которую она сделана» (из каталога данных в программе) и номер сборки.
        Какая игра у игрока, называет её лог при каждом запуске; игра новее программы — страница скажет «нужна новая
        версия программы»; исправление внутри версии (буква) или ещё не обновлённая игра — нет."""
        app = self.start()
        app.base_catalog = None                                               # каталога данных игры нет — версии нет
        self.assertEqual(app.view()['version'], {'program': None, 'made': None, 'game': None, 'newer': False})
        app.base_catalog = {'version': '0.5.5.10'}
        program = '0.5.5.%d' % server.appversion.BUILD
        self.assertEqual(app.view()['version'], {'program': program, 'made': '0.5.5', 'game': None, 'newer': False})
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('21:00:00', '#Сосед: [HTTP2] User agent: PoE poe2_production/tags/9.9.9 Windows x64'))   # чат — не версия
            f.write(ln('21:00:01', '[HTTP2] User agent: PoE poe2_production/tags/0.5.5h Windows x64'))
        before = app.version
        with app.cond:
            self.assertTrue(app.poll_log())
        self.assertEqual(app.view()['version'], {'program': program, 'made': '0.5.5', 'game': '0.5.5h', 'newer': False})
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('22:00:00', '[HTTP2] User agent: PoE poe2_production/tags/0.6.0 Windows x64'))
        with app.cond:
            app.poll_log()
        self.assertEqual(app.view()['version'], {'program': program, 'made': '0.5.5', 'game': '0.6.0', 'newer': True})
        app.base_catalog = {'version': '0.7.0.1'}                             # программу обновили раньше игры
        self.assertEqual((app.view()['version']['made'], app.view()['version']['newer']), ('0.7.0', False))
        # лог перечитан с начала (другой герой, другая папка игры) — версия игры находится заново
        with app.cond:
            app.replay()
        self.assertEqual(app.game_tag, '0.6.0')
        self.assertIsInstance(before, int)

    def test_keys_from_a_file_for_trial_runs(self):
        """Пробные запуски вместо клавиш следят за файлом: каждая его смена — одно нажатие, клавишу называет первое
        слово (после него пишут время, чтобы файл менялся); иначе — «Надеть»."""
        path, pressed = Path(self.tmp.name) / 'key.txt', []
        path.write_text('', encoding='utf-8')
        k = clip.FileKeys(path, {name: (lambda n=name: pressed.append(n)) for name in ('wear', 'close', 'app')})
        self.assertIsNone(k.poll())                                           # файл не менялся
        for text in ('close 1795.25', 'app 1795.5', 'wear 1796', '1797', 'copy 1798.123'):
            path.write_text(text, encoding='utf-8')
            k.poll()
        self.assertEqual(pressed, ['close', 'app', 'wear', 'wear', 'wear'])

    def test_overlay_switch_lives_in_the_settings(self):
        """«поверх игры: вкл / выкл» — настройка программы: есть только у её собственного окна (overlay.can) и помнится в
        settings.json; страница узнаёт о смене сразу."""
        app = self.start()
        self.assertEqual(app.view()['overlay'], {'can': False, 'on': True, 'list': 'fold', 'alt': 'any', 'clear': 30})
        self.assertFalse(app.set_overlay(False))                             # окон нет — выключать нечего
        app.overlay = {'can': True, 'on': True}
        app.settings_path = Path(self.tmp.name) / 'settings.json'
        before = app.version
        self.assertFalse(app.set_overlay('off'))
        self.assertTrue(app.set_overlay(False))
        self.assertEqual((app.view()['overlay'], app.version > before), ({'can': True, 'on': False}, True))
        self.assertIs(json.loads(app.settings_path.read_text(encoding='utf-8'))['overlay'], False)
        self.assertTrue(app.set_overlay(True))
        self.assertIs(json.loads(app.settings_path.read_text(encoding='utf-8'))['overlay'], True)

    def test_overlay_choices_live_in_the_settings(self):
        """Что игрок выбирает об окнах поверх игры в окне «Настройки»: список свёрнут или раскрыт, по Alt он раскрыт
        всегда или под курсором, его прозрачность. Есть только вместе с окнами поверх игры, помнится в settings.json,
        страница узнаёт о смене сразу. Значение не из возможных (и похожее на него: 1 вместо True, '30' вместо 30) не
        принимается. Своей клавиши в игре у этих настроек нет."""
        app = self.start()
        self.assertEqual(app.overlay, dict(server.overlay_from({}), can=False))
        self.assertFalse(app.set_overlay_opt('list', 'open'))                 # окон нет — менять нечего
        app.overlay = dict(server.overlay_from({}), can=True)
        app.settings_path = Path(self.tmp.name) / 'settings.json'
        before = app.version
        for name, bad in (('list', 'wide'), ('alt', 'never'), ('clear', 20), ('clear', '30'), ('clear', True), ('on', 1),
                          ('size', 100)):
            self.assertFalse(app.set_overlay_opt(name, bad), (name, bad))
        self.assertEqual(app.version, before)
        self.assertTrue(app.set_overlay_list('open'))
        self.assertTrue(app.set_overlay_opt('alt', 'over'))
        self.assertTrue(app.set_overlay_opt('clear', 0))
        self.assertEqual((app.view()['overlay'], app.version > before),
                         ({'can': True, 'on': True, 'list': 'open', 'alt': 'over', 'clear': 0}, True))
        saved = json.loads(app.settings_path.read_text(encoding='utf-8'))
        self.assertEqual((saved['overlayList'], saved['overlayAlt'], saved['overlayClear']), ('open', 'over', 0))
        seen = app.version
        self.assertTrue(app.set_overlay_opt('alt', 'over'))                   # то же самое — ничего не меняется
        self.assertEqual(app.version, seen)
        # при запуске настройки читаются из файла; чего в нём нет или что в нём не из возможного — по умолчанию
        self.assertEqual(server.overlay_from(saved), {'on': True, 'list': 'open', 'alt': 'over', 'clear': 0})
        self.assertEqual(server.overlay_from({'overlay': False, 'overlayList': 'wide', 'overlayClear': '50'}),
                         {'on': False, 'list': 'fold', 'alt': 'any', 'clear': 30})
        # окно «Настройки»: те же настройки и папка игры
        self.assertEqual(app.settings_view()['overlay'], app.view()['overlay'])
        self.assertEqual(set(app.settings_view()['game']), {'dir', 'found', 'pick'})
        # клавиш у программы три: «Список» (F6) убрана
        app.keys = clip.FileKeys(Path(self.tmp.name) / 'key.txt', {'app': print})
        self.assertEqual({k: v['key'] for k, v in app.view()['keys'].items()}, {'wear': 'F2', 'close': 'F3', 'app': 'F7'})
        self.assertFalse(hasattr(app, 'hotkey_list'))

    def test_copy_remembers_where_the_cursor_was(self):
        """Копию делают, наведя курсор на предмет: программа запоминает, где он был, — на этой высоте (по центру окна
        игры) встаёт ответ поверх игры. Буфер без курсора (файл в проверках) — места нет: ответ встанет у курсора, когда
        появится."""
        class Source:
            def cursor(self):
                return (3100, 900)

        app = self.copy_app()
        self.assertIsNone(app.copy_cursor)
        app.clip_source = Source()
        self.assertTrue(app.take_copy(ITEM, ts=100.0))
        self.assertEqual(app.copy_cursor, (100.0, (3100, 900)))
        app.clip_source = clip.FileClipboard(Path(self.tmp.name) / 'clip.txt')
        self.assertTrue(app.take_copy(WINTER, ts=200.0))
        self.assertIsNone(app.copy_cursor)

    def test_close_key_tells_the_page_when_it_was_pressed(self):
        """«Закрыть» в игре: какое окно верхнее, знает только страница, — программа отдаёт время нажатия (shut)."""
        app = self.copy_app()
        self.assertIsNone(app.view()['shut'])
        self.assertTrue(app.hotkey_close())
        self.assertIsInstance(app.view()['shut'], float)

    def test_queued_keys_keep_the_press_time_and_place(self):
        """Шаг 2 разбора «F2 ждёт» (2026-12-10): клавиша и сторож буфера кладут копию командой в очередь — она может ждать
        замок, а курсор за это время уйти. Время и курсор — нажатия: у предмета встанет ответ, двойное нажатие считается
        по времени нажатий, «Закрыть» — тому окну, что было открыто в миг нажатия."""
        app = self.copy_app()
        job = app.commands.put('copy', lambda: app.hotkey_item(ITEM, now=100.0, cursor=(300, 900)))
        self.assertTrue(app.commands.idle(10))
        self.assertTrue(job['result'])
        self.assertEqual((app.copied['at'], app.copy_cursor), (100.0, (100.0, (300, 900))))
        self.assertTrue(app.bring_copy(WINTER, at=101.0, cursor=(10, 20)))         # копия из буфера (с ответом)
        self.assertEqual(app.copy_cursor, (101.0, (10, 20)))
        app.commands.put('close', lambda: app.hotkey_close(105.5))
        self.assertTrue(app.commands.idle(10))
        self.assertEqual(app.view()['shut'], 105.5)
        self.assertEqual(app._carriers, ())

    def test_put_on_key_wears_into_the_chosen_slot(self):
        """Клавиша в игре — то же, что «Надеть» в карточке: в слот, выбранный для копии (на странице — кольцо), иначе в тот,
        что программа выбрала сама. Нечего надевать — ничего."""
        app = self.copy_app()
        self.assertFalse(app.hotkey_wear())                                   # сравнения нет
        self.assertTrue(app.take_copy(ITEM, ts=100.0))
        self.assertEqual(app.view()['keys'], None)                            # клавиш нет: программа не слушает
        app.keys = clip.FileKeys(Path(self.tmp.name) / 'key.txt', {})
        self.assertEqual(app.view()['keys'], {'wear': {'key': 'F2', 'state': 'on'}, 'close': {'key': 'F3', 'state': 'on'}})
        # «Программа ↔ игра» страница видит, только когда программа её держит; «Сравнить» — та же клавиша, что «Надеть»:
        # страница узнаёт об этом по признаку copy у клавиши
        app.keys = clip.FileKeys(Path(self.tmp.name) / 'key.txt', {'app': print})
        self.assertEqual({k: v['key'] for k, v in app.view()['keys'].items()}, {'wear': 'F2', 'close': 'F3', 'app': 'F7'})
        self.assertNotIn('copy', app.view()['keys']['wear'])
        app.key_copies = True
        self.assertIs(app.view()['keys']['wear']['copy'], True)
        app.key_copies = False
        app.keys = None
        self.assertTrue(app.wear({'choose': 'slot:nowhere:'}))
        self.assertEqual(app.view()['copy']['pick'], 'slot:body:')            # выбранной строки нет — выбор программы
        self.assertTrue(app.hotkey_wear())
        self.assertEqual((app.run.worn['body/']['item']['name'], app.copied, app._status('body-any')),
                         ('Колючий спаситель', None, 2))
        self.assertTrue(app.take_copy(ITEM, ts=200.0))
        self.assertFalse(app.hotkey_wear())                                   # та же вещь уже надета
        app.copied = None
        self.assertFalse(app.wear({'choose': 'slot:body:'}))                  # выбирать не для чего
        # кольцо: строк две, выбор страницы важнее
        ring = ('Класс предмета: Кольца\nРедкость: Редкий\nВихрь горя\nЖелезное кольцо\n--------\nУровень предмета: 20\n'
                '--------\n{ Суффикс "углей" (Уровень: 8) — Стихийный, Огонь, Сопротивление }\n+8(6-10)% к сопротивлению огню\n')
        plan = json.loads(self.plan.read_text(encoding='utf-8'))
        plan['slots'] += [{'id': 'ring1', 'name': 'Кольцо 1', 'classes': ['Ring'], 'gear': 'Ring'},
                          {'id': 'ring2', 'name': 'Кольцо 2', 'classes': ['Ring'], 'gear': 'Ring'}]
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        self.assertTrue(app.take_copy(ring, ts=300.0))
        rows = [r['row'] for r in app.view()['copy']['rows']]
        self.assertEqual(rows, ['slot:ring1:', 'slot:ring2:'])
        self.assertTrue(app.wear({'choose': 'slot:ring2:'}))
        self.assertEqual(app.view()['copy']['pick'], 'slot:ring2:')
        self.assertTrue(app.hotkey_wear())
        self.assertEqual(sorted(app.run.worn), ['body/', 'ring2/'])          # (доспех — от прежнего запуска того же забега)

    @unittest.skipUnless(sys.platform == 'win32', 'буфер обмена Windows')
    def test_windows_clipboard_is_reachable(self):
        """Системные вызовы на месте. Сам буфер тут не читается: только счётчик его смен и чьё окно активно."""
        c = clip.WinClipboard(game_dir=Path(self.tmp.name))
        self.assertIsInstance(c.seq(), int)
        self.assertFalse(c.game_in_front())                  # активное окно — не программа из этой папки
        self.assertIsNone(c.text())                          # значит, буфер не открывается


ITEM = '''Класс предмета: Нательные доспехи
Редкость: Редкий
Колючий спаситель
Полные латы
--------
Уровень предмета: 47
--------
{ Префикс "Шипованный" (Уровень: 10) — Броня }
+36(28-56) к броне
{ Суффикс "грозовой тучи" (Уровень: 5) — Стихийный, Молния, Сопротивление }
+25(21-25)% к сопротивлению молнии
{ Суффикс "углей" (Уровень: 8) — Стихийный, Огонь, Сопротивление }
+6(6-10)% к сопротивлению огню
'''


WINTER = '''Класс предмета: Нательные доспехи
Редкость: Редкий
Зимний панцирь
Полные латы
--------
Уровень предмета: 47
--------
{ Суффикс "айсберга" (Уровень: 4) — Стихийный, Холод, Сопротивление }
+33(31-35)% к сопротивлению холоду
{ Суффикс "грозовой тучи" (Уровень: 6) — Стихийный, Молния, Сопротивление }
+20(16-20)% к сопротивлению молнии
{ Суффикс "вулкана" (Уровень: 4) — Стихийный, Огонь, Сопротивление }
+35(31-35)% к сопротивлению огню
'''

# синий доспех из той же базы: одно свойство (префикс брони), потом усиление — второе (огонь); царская сфера и
# возвышение сделают из него ITEM
MAGIC = '''Класс предмета: Нательные доспехи
Редкость: Волшебный
Шипованные Полные латы
--------
Уровень предмета: 47
--------
{ Префикс "Шипованный" (Уровень: 10) — Броня }
+36(28-56) к броне
'''

MAGIC2 = '''Класс предмета: Нательные доспехи
Редкость: Волшебный
Шипованные Полные латы углей
--------
Уровень предмета: 47
--------
{ Префикс "Шипованный" (Уровень: 10) — Броня }
+36(28-56) к броне
{ Суффикс "углей" (Уровень: 8) — Стихийный, Огонь, Сопротивление }
+6(6-10)% к сопротивлению огню
'''


WAYSTONE = '''Класс предмета: Путевые камни
Редкость: Редкий
Тайный гамбит
Путевой камень (Ур. 4)
--------
Доступно возрождений: 3 (augmented)
Редкость предметов: +16% (augmented)
Редкость монстров: +23% (augmented)
Шанс выпадения путевого камня: +35% (augmented)
--------
Уровень предмета: 69
--------
{ Префикс "Стойкий" (Уровень: 1) }
На 10(10-14)% больше здоровья монстров
{ Префикс "Пробивающий" (Уровень: 1) }
Урон монстров пробивает 8(6-8)% сопротивлений стихиям
--------
Можно использовать в Машине картоходца, чтобы войти на карту. Путевые камни одноразовые.
'''


HAND_PLAN = {
    'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Sceptre', 'Crossbow', 'Wand']}]},
              {'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': ['Sceptre', 'Focus']}]}],
    'steps': PLAN['steps'],
    'stages': [{'id': 'start', 'name': 'Старт', 'stats': ['spirit', 'es']}],
    'goals': [{'id': 'w-any', 'slot': 'weapon', 'title': 'любое', 'any': True},
              {'id': 'o-any', 'slot': 'offhand', 'title': 'любой', 'any': True}],
}


def hand_item(cls, rarity, name, base, *lines):
    return '\n'.join(['Класс предмета: %s' % cls, 'Редкость: %s' % rarity, name] + ([base] if base else []) +
                     ['--------'] + list(lines)) + '\n'


HAND_SCEPTRE = hand_item('Скипетры', 'Волшебный', 'Скипетр стоика', None, 'Дух: 100', '--------', 'Требуется: Уровень 6',
                         '--------', 'Уровень предмета: 20')
HAND_OTHER = hand_item('Скипетры', 'Волшебный', 'Гремящий скипетр', None, 'Дух: 100', '--------', 'Уровень предмета: 20')
HAND_FOCUS = hand_item('Фокусы', 'Обычный', 'Фокус из веток', None, 'Энергетический щит: 12', '--------', 'Уровень предмета: 5')
HAND_CROSSBOW = hand_item('Самострелы', 'Обычный', 'Самодельный самострел', None, 'Уровень предмета: 5')
HAND_BOW = hand_item('Луки', 'Обычный', 'Короткий лук', None, 'Уровень предмета: 5')
HAND_GLOVES = hand_item('Перчатки', 'Уникальный', 'Древохваты', 'Клёпаные рукавицы', 'Уровень предмета: 30', '--------',
                        '{ Уникальное свойство }', 'Кровь гиганта')
HAND_WAND = hand_item('Жезлы', 'Редкий', 'Проба', 'Промёрзший жезл', 'Уровень предмета: 81', '--------',
                      '{ Суффикс "Проба" (Уровень: 1) }', '+32(31-33) к интеллекту')


class HandsTest(unittest.TestCase):
    """Правило рук в программе целиком (hands.py): строки окна сравнения, выбор по умолчанию, «Надеть», клавиша в игре,
    «Снять» и память надетого — случай автора 01.12 (два скипетра) и двуручное против пары."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        self.log.write_text(LOG, encoding='utf-8')
        self.plan.write_text(json.dumps(HAND_PLAN, ensure_ascii=False), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def start(self):
        app = server.App(self.log, self.plan, self.runs)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        if not (app.catalog or {}).get('hands'):
            self.skipTest('каталог данных игры без правил рук')
        return app

    def worn(self, app, slot, text, ts):
        self.assertTrue(app.take_copy(text, ts=ts))
        self.assertTrue(app.wear({'row': 'slot:%s:' % slot}))

    def test_two_sceptres(self):
        app = self.start()
        self.assertEqual(app.plan['hands'], {'main': 'weapon', 'off': 'offhand'})
        self.worn(app, 'weapon', HAND_SCEPTRE, 10.0)
        self.worn(app, 'offhand', HAND_FOCUS, 20.0)
        self.assertTrue(app.take_copy(HAND_OTHER, ts=30.0))
        cp = app.view()['copy']
        rows = {r['slot']: r for r in cp['rows']}
        self.assertEqual((rows['weapon']['hand']['state'], rows['offhand']['hand']['state'], cp['pick']),
                         ('ok', 'no', 'slot:weapon:'))
        off = rows['offhand']
        self.assertEqual((off['hand']['why'], off['verdict'], off['keep'], off['wear']['state']),
                         ('Скипетры парой не носят', 'unknown', False, 'no'))
        self.assertEqual(off['wear']['lines'], ['Скипетры парой не носят · «Оружие»: Скипетр стоика'])
        self.assertIsNone(off.get('st'))
        # дух героя нигде не «двух скипетров»: у годной строки — скипетр вместо скипетра
        spirit = [ln for r in cp['rows'] if r.get('st') for ln in r['st']['lines'] if ln['id'] == 'spirit']
        self.assertTrue(all(ln['now'] == 100 and ln['new'] == 100 for ln in spirit), spirit)
        # «Надеть» во вторую руку — нет; выбрать её можно, но F2 её не наденет
        self.assertFalse(app.wear({'row': 'slot:offhand:'}))
        self.assertTrue(app.wear({'choose': 'slot:offhand:'}))
        self.assertFalse(app.hotkey_wear())
        self.assertEqual(sorted(app.run.worn), ['offhand/', 'weapon/'])
        # годная рука — «Надеть»: скипетр вместо скипетра, фокус остаётся
        self.assertTrue(app.wear({'choose': 'slot:weapon:'}) and app.hotkey_wear())
        self.assertEqual((app.run.worn['weapon/']['item']['name'], app.run.worn['offhand/']['item']['name']),
                         ('Гремящий скипетр', 'Фокус из веток'))

    def test_a_wand_beside_a_bow(self):
        """Герой с луком копирует жезл. Узла «Колдовская стрельба» нет — жезл только вместо лука; узел взят (лог), а план о нём
        молчит — и во вторую руку: числа героя там половиной, узел назван, «Надеть» кладёт жезл рядом с луком."""
        plan = {'steps': HAND_PLAN['steps'], 'stages': [{'id': 'start', 'name': 'Старт', 'stats': ['int']}],
                'goals': [{'id': 'w', 'slot': 'weapon', 'title': 'Луки (Bow)'}, {'id': 'o', 'slot': 'offhand', 'title': 'Колчаны (Quiver)'}]}
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        for taken, off in ((False, None), (True, (0, 16))):
            if taken:
                node = 'Successfully allocated passive skill id: passive_keystone_arcane_archery, name: Колдовская стрельба'
                self.log.write_text(LOG + ln('20:30:00', node), encoding='utf-8')
            app = self.start()
            self.worn(app, 'weapon', HAND_BOW, 10.0)
            self.assertTrue(app.take_copy(HAND_WAND, ts=20.0))
            rows = {r['slot']: r for r in app.view()['copy']['rows']}
            got = {s: next((x['now'], x['new']) for x in r['st']['lines'] if x['id'] == 'int') for s, r in rows.items()}
            self.assertEqual(got, dict({'weapon': (0, 32)}, **({'offhand': off} if off else {})))
            self.assertEqual(app.wear({'row': 'slot:offhand:'}), taken)
            self.assertEqual(sorted(app.run.worn), ['offhand/', 'weapon/'] if taken else ['weapon/'])
        self.assertEqual(rows['offhand']['st']['share'], {'id': 'arcane-archery', 'v': 0.5, 'name': 'Колдовская стрельба (Arcane Archery)'})

    def test_the_time_review_has_the_rules_of_its_hero(self):
        """«Разбор» считает героя с его собственными исключениями рук — узел из лога, свойство надетого предмета, — как «Игра»,
        и по ролям слотов того плана, по которому разбирает."""
        from unittest import mock
        node = 'Successfully allocated passive skill id: passive_keystone_arcane_archery, name: Колдовская стрельба'
        seen, derive = [], server.core.derive

        def spy(*args, **kw):
            seen.append(kw.get('hand_rules'))
            return derive(*args, **kw)
        for text, worn, want in ((LOG, (), set()), (LOG + ln('20:30:00', node), (HAND_GLOVES,), {'arcane-archery', 'giants-blood', 'giants-blood-needs'})):
            self.log.write_text(text, encoding='utf-8')
            self.plan.write_text(json.dumps(dict(HAND_PLAN, slots=[], goals=[]), ensure_ascii=False), encoding='utf-8')
            app = self.start()
            for i, copy in enumerate(worn):
                self.worn(app, 'gloves', copy, 10.0 + i)
            with mock.patch.object(server.core, 'derive', spy):
                self.assertIsNotNone(app.review_view()['hero'])
            rules = seen[-1]
            self.assertEqual((rules.active, rules.roles), (want, {'main': 'weapon', 'off': 'offhand'}))
            self.assertEqual((rules.valid('Bow', 'Wand'), rules.valid('Two Hand Sword', 'Two Hand Sword')), (bool(want), bool(want)))

    def test_the_sceptre_moves_to_the_other_hand(self):
        """План ждёт жезл в основной руке и скипетр во второй, а у героя скипетр ещё в основной: жезл меряют не против него — он остаётся на
        герое, — а против фокуса, что уходит из второй руки. «Надеть» перекладывает скипетр, а о нём самом окно говорит как о надетом."""
        lists, old = ({s: {g: [{'id': x} for x in ids if g == where] for g in ('order', 'sum', 'tie')} for s, where, ids in rows} for rows in (
            (('weapon', 'sum', ['mana']), ('offhand', 'order', ['spirit'])), (('weapon', 'sum', ['spirit']), ('offhand', 'sum', ['es', 'int']))))
        wand = HAND_WAND.replace('+32(31-33) к интеллекту', '+70(65-74) к максимуму маны')
        plan = {'steps': HAND_PLAN['steps'],
                'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Sceptre']}, {'from': 'clearfell', 'classes': ['Wand']}]},
                          {'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': ['Focus']}, {'from': 'clearfell', 'classes': ['Sceptre']}]}],
                'stages': [{'id': 'start', 'name': 'Старт', 'stats': old['weapon'], 'slotStats': old},
                           {'id': 'wand', 'name': 'Жезл', 'from': 'clearfell', 'stats': lists['weapon'], 'slotStats': lists}],
                'goals': [{'id': 'w', 'slot': 'weapon', 'title': 'Жезлы (Wand)', 'use': 'clearfell'}, {'id': 'f', 'slot': 'offhand', 'title': 'Фокусы (Focus)'},
                          {'id': 's', 'slot': 'offhand', 'title': 'Скипетры (Sceptre)', 'use': 'clearfell'}]}
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        for slot, text, at in (('weapon', HAND_SCEPTRE, 10.0), ('offhand', HAND_FOCUS, 20.0)):
            self.assertTrue(app.take_copy(text, ts=at))
            app.run.worn[slot + '/'] = {'at': at, 'item': app.copied}
        self.assertTrue(app.take_copy(wand, ts=30.0))
        row = app.view()['copy']['rows'][0]
        # мана вверх, а с фокусом уходит щит — восьмая часть живучести (аура скипетра остаётся с героем): решать игроку
        self.assertEqual((row['slot'], row['verdict'], row['hand']), ('weapon', 'same', {
            'state': 'ok', 'why': 'во вторую руку: Скипетр стоика', 'line': 'во вторую руку: Скипетр стоика', 'shift': 'offhand'}))
        self.assertEqual((row['answer']['kind'], str(row['answer']['why']), row['answer'].get('by')),
                         ('keep', 'ждёт выживаемость на другой вещи: мана 34 → 104, выживаемость \u221213%', None))
        got = {x['id']: x['new'] - x['now'] for x in row['st']['lines']}
        self.assertEqual((got.get('mana'), got.get('es'), 'spirit' in got), (70, -12, False))       # дух на месте, а фокус ушёл
        self.assertEqual([(x['name'], x.get('place')) for x in row['answer']['vs']], [('Фокус из веток', 'Вторая рука')])
        self.assertIn('во вторую руку: Скипетр стоика', row['wear']['lines'])
        self.assertTrue(app.wear({'row': row['row']}))
        self.assertEqual({k: e['item']['base'] for k, e in app.run.worn.items()}, {'weapon/': 'Промёрзший жезл', 'offhand/': 'Скипетр стоика'})
        self.assertEqual({g: app._status(g) for g in 'wsf'}, {'w': 2, 's': 2, 'f': 0})
        # тот же скипетр ещё раз: он во второй руке, а в основной сменил бы жезл — и там его дух не двоится
        self.assertTrue(app.take_copy(HAND_SCEPTRE, ts=40.0))
        rows = {r['slot']: r for r in app.view()['copy']['rows']}
        self.assertEqual((rows['offhand']['verdict'], rows['weapon']['hand'].get('gone')), ('worn', 'offhand'))
        self.assertEqual({x['id']: x['new'] - x['now'] for x in rows['weapon']['st']['lines']}, {'mana': -70})

    def wand_beside_an_empty_hand(self, **stages):
        """Скипетр в основной руке, вторая пуста, а план ждёт в ней его, в основной — жезл; скопирован жезл. Программа и строка его окна."""
        plan = {'steps': HAND_PLAN['steps'],
                'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Sceptre']}, {'from': 'clearfell', 'classes': ['Wand']}]},
                          {'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': ['Focus']}, {'from': 'clearfell', 'classes': ['Sceptre']}]}],
                'goals': [{'id': 'w', 'slot': 'weapon', 'title': 'Жезлы (Wand)', 'use': 'clearfell'},
                          {'id': 's', 'slot': 'offhand', 'title': 'Скипетры (Sceptre)', 'use': 'clearfell'}], **stages}
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        self.assertTrue(app.take_copy(HAND_SCEPTRE, ts=10.0))
        app.run.worn['weapon/'] = {'at': 10.0, 'item': app.copied}
        self.assertTrue(app.take_copy(HAND_WAND, ts=30.0))
        row = app.view()['copy']['rows'][0]
        self.assertEqual((row['slot'], row['hand']), ('weapon', {'state': 'ok', 'why': 'во вторую руку: Скипетр стоика',
                                                                 'line': 'во вторую руку: Скипетр стоика', 'shift': 'offhand'}))
        return app, row

    def test_the_sceptre_moves_to_an_empty_hand(self):
        """«Надеть» жезл кладёт скипетр во вторую руку и тогда, когда она пуста, а не теряет его."""
        one = {g: [{'id': x} for x in ids] for g, ids in (('order', ()), ('sum', ('mana', 'spirit')), ('tie', ()))}
        app, row = self.wand_beside_an_empty_hand(stages=[{'id': 'start', 'name': 'Старт', 'stats': one, 'slotStats': {'weapon': one, 'offhand': one}}])
        self.assertTrue(app.wear({'row': row['row']}))
        self.assertEqual({k: e['item']['base'] for k, e in app.run.worn.items()}, {'weapon/': 'Промёрзший жезл', 'offhand/': 'Скипетр стоика'})
        self.assertEqual({g: app._status(g) for g in 'ws'}, {'w': 2, 's': 2})

    def test_the_sceptre_moves_in_a_plan_without_stats(self):
        """Плану без показателей сравнивать нечем, но окно отвечает и ему."""
        self.assertEqual(self.wand_beside_an_empty_hand()[1]['verdict'], 'unknown')

    def test_a_broken_answer_about_one_item(self):
        """Ответ о скопированном предмете сорвался, в каком бы месте счёта это ни случилось: о предмете сказано, что он не посчитан, и
        почему — словами программы, «Надеть» нет, причина целиком — в журнале, раз на копию, а остальная «Игра» — та же, что без него.
        Следующая копия отвечает как обычно."""
        from unittest import mock
        app = self.start()
        self.worn(app, 'weapon', HAND_SCEPTRE, 10.0)
        self.worn(app, 'offhand', HAND_FOCUS, 20.0)
        still = lambda v: json.dumps({k: x for k, x in v.items() if k != 'copy'}, ensure_ascii=False, sort_keys=True, default=str)     # noqa: E731
        answer = lambda v: json.dumps({k: x for k, x in v['copy'].items() if k not in ('at', 'until', 'took')}, ensure_ascii=False, default=str)     # noqa: E731

        def breaks(real):
            def f(*args, **more):
                if any(x is app.copied for x in (*args, *more.values())):
                    raise KeyError('probe-17')
                return real(*args, **more)
            return f
        with mock.patch.object(time, 'time', return_value=1.0e9):
            rest = still(app.view())
            self.assertTrue(app.take_copy(HAND_OTHER, ts=30.0))
            usual = answer(app.view())
            for n, (owner, name) in enumerate(((server.handrow.Rows, 'own'), (herostats, 'compare'), (itemcopy, 'compare'), (server.itemstats, 'view'),
                                               (server.App, 'hand_fit'), (gamedata, 'item_icon'), (gamedata, 'item_words'))):
                said = io.StringIO()
                with self.subTest(name), mock.patch.object(owner, name, breaks(getattr(owner, name))), contextlib.redirect_stdout(said):
                    self.assertTrue(app.take_copy(HAND_OTHER, ts=40.0 + n))
                    v, _again = app.view(), app.view('en')
                    cp = v['copy']
                    self.assertEqual((cp['at'], str(cp['name']), cp['rows'], cp['pick']), (40.0 + n, 'Гремящий скипетр', [], None))
                    self.assertEqual({lang: server.i18n.to(cp['note'], lang) for lang in ('ru', 'en')}, {
                        'ru': 'не посчитано · ошибка программы — подробности в журнале программы',
                        'en': 'not calculated · program error — details in the program log'})
                    self.assertNotIn('probe-17', json.dumps(v, default=str))
                    self.assertEqual(still(v), rest)
                    self.assertFalse(app.wear({'row': 'slot:weapon:'}) or app.hotkey_wear())
                    self.assertEqual({k: x['item']['name'] for k, x in app.run.worn.items()}, {'weapon/': 'Скипетр стоика', 'offhand/': 'Фокус из веток'})
                told = [x for x in said.getvalue().splitlines() if 'probe-17' in x]
                self.assertEqual(len(told), 1, said.getvalue())
                self.assertRegex(told[0], r"^copied item: not counted: KeyError: 'probe-17' \(test_server\.py:\d+ f < \w+\.py:\d+ ")
                self.assertTrue(app.take_copy(HAND_OTHER, ts=60.0 + n))
                self.assertEqual(answer(app.view()), usual)

    def test_a_broken_answer_about_a_waystone(self):
        """То же о путевом камне: он держится до следующего камня, и «Игра» с ним. У ответа те же поля, что у обычного, — их читает
        страница; о предмете рядом ответ прежний, причина — в журнале, раз на камень."""
        from unittest import mock
        app = self.start()
        if not app.catalog.get('waystones'):
            self.skipTest('каталог данных игры без путевых камней')
        self.worn(app, 'weapon', HAND_SCEPTRE, 10.0)
        self.assertTrue(app.take_copy(HAND_OTHER, ts=30.0) and app.take_copy(WAYSTONE, ts=40.0))
        said = io.StringIO()
        with mock.patch.object(time, 'time', return_value=1.0e9):
            usual = app.view()
            with mock.patch.object(server.waystone, 'judge', side_effect=KeyError('probe-17')), contextlib.redirect_stdout(said):
                v, _again = app.view(), app.view('en')
            self.assertEqual(app.view()['way'], usual['way'])
        w = v.pop('way')
        self.assertEqual((w['at'], w['tier'], w['area'], w['verdict'], w['rows'], server.i18n.to(w['note'], 'ru')),
                         (40.0, 4, 68, 'unknown', [], 'не посчитано · ошибка программы — подробности в журнале программы'))
        self.assertEqual(sorted(w), sorted(usual.pop('way')))
        for x in (v, usual):
            x['copy'].pop('took', None)
        self.assertEqual(json.dumps(v, ensure_ascii=False, default=str), json.dumps(usual, ensure_ascii=False, default=str))
        self.assertEqual([x.partition(' (')[0] for x in said.getvalue().splitlines() if 'probe-17' in x], ["waystone: not counted: KeyError: 'probe-17'"])

    def test_what_is_not_the_item_s_fault(self):
        """Сбой есть и без скопированного предмета — о предмете ничего не сказано, сбой уходит дальше, как и без копии. Счёт урона пропал
        посреди ответа о нём — это не сбой предмета: состояние собирается заново, и ответ есть."""
        from unittest import mock
        app = self.start()
        said = io.StringIO()
        with mock.patch.object(server.App, '_damage_view', side_effect=KeyError('probe-17')), contextlib.redirect_stdout(said):
            for copy in (None, HAND_SCEPTRE):
                self.assertTrue(copy is None or app.take_copy(copy, ts=30.0))
                with self.assertRaises(KeyError):
                    app.view()
        self.assertNotIn('copied item', said.getvalue())
        real, lost = server.App._copy_rows, [server.pobcount.Gone('fell')]

        def falls(*args, **more):
            if lost:
                raise lost.pop()
            return real(*args, **more)
        with mock.patch.object(server.App, '_copy_rows', falls), mock.patch.object(server.App, '_count_gone') as again:
            self.assertEqual([r['slot'] for r in app.view()['copy']['rows']], ['weapon', 'offhand'])
        self.assertEqual((again.call_count, lost), (1, []))

    def test_two_handed_against_the_pair(self):
        app = self.start()
        self.worn(app, 'weapon', HAND_SCEPTRE, 10.0)
        self.worn(app, 'offhand', HAND_FOCUS, 20.0)
        self.assertTrue(app.take_copy(HAND_CROSSBOW, ts=30.0))
        row = app.view()['copy']['rows'][0]
        self.assertEqual((row['slot'], row['hand']['state'], row['hand']['gone']), ('weapon', 'swap', 'offhand'))
        self.assertIn('уйдёт: Фокус из веток', row['wear']['lines'])
        # меряется против пары: энергощит фокуса — в «было», после замены его нет
        es = next(ln for ln in row['st']['lines'] if ln['id'] == 'es')
        self.assertEqual((es['now'], es['new']), (12, 0))
        self.assertTrue(app.wear({'row': row['row']}))
        self.assertEqual(sorted(app.run.worn), ['weapon/'])
        # фокус при самостреле — «нельзя»: оружие ради второй руки не снимают
        self.assertTrue(app.take_copy(HAND_FOCUS, ts=40.0))
        row = app.view()['copy']['rows'][0]
        self.assertEqual((row['hand']['state'], row['hand']['why'], row['wear']['state']), ('no', 'оружие двуручное', 'no'))

    def test_craft_on_a_hand_that_cannot_hold(self):
        """Задание 16, поправка 4: фокус при самостреле — строка руки «нельзя»; «Верстак» — как окно: сравнения нет,
        «НЕ НУЖНО» и почему. Задание 23: «Оставить / Продать» меряет улучшение против улучшения (keep_word), а во второй
        руке при самостреле ничего не надето — мерить не с чем: окно говорит «НЕ НУЖНО» (правило рук строкой под словом),
        блок о крафте и «Верстак» — ни «Оставить», ни «Продать» (прежде, задание 16, дополнение 1, — прежней меркой)."""
        app = self.start()
        self.worn(app, 'weapon', HAND_CROSSBOW, 10.0)
        self.assertTrue(app.take_copy(HAND_FOCUS, ts=20.0))
        cp = app.view()['copy']
        row = cp['rows'][0]
        self.assertEqual(row['hand']['state'], 'no')
        self.assertEqual((cp['answer']['kind'], row['answer']['kind'], row['answer']['word']), ('nowear', 'no', 'no'))
        if not (app.catalog or {}).get('craft'):
            self.skipTest('каталог данных игры без части о крафте')
        self.assertIsNone(row['craftLine'])
        table = app.craft_view('ru')['table']
        self.assertEqual((table['verdict'], table['hand']['state'], str(table['hand']['why'])), ('unknown', 'no', 'оружие двуручное'))
        self.assertIsNone(table['answer'])

    def test_craft_measures_two_handed_against_the_pair(self):
        """Поправка 5: двуручное в основную — вторая рука уйдёт: крафт меряет против пары, как шапка окна (Desk.for_gone);
        вещь другой руки остаётся при надетом и при том, что встаёт в эту руку при ней, у двуручного — нет."""
        app = self.start()
        self.worn(app, 'weapon', HAND_SCEPTRE, 10.0)
        self.worn(app, 'offhand', HAND_FOCUS, 20.0)
        self.assertTrue(app.take_copy(HAND_CROSSBOW, ts=30.0))
        row = app.view()['copy']['rows'][0]
        self.assertEqual((row['hand']['state'], row['hand']['gone']), ('swap', 'offhand'))
        if not (app.catalog or {}).get('craft'):
            self.skipTest('каталог данных игры без части о крафте')
        desk = app.desk_for('ru')
        pair = desk.for_gone(['offhand/'])
        self.assertIs(desk.for_gone(['offhand/']), pair)
        self.assertIn(('offhand/',), desk._gone)         # строка окна посчитана против пары
        core, key, item = pair.core, 'weapon/', app.copied
        self.assertEqual(core.versus('weapon', key, item, core.worn_of(key)), row['verdict'])
        self.assertTrue(core.keeps_pair('weapon', key, core.worn_of(key)))
        self.assertFalse(core.keeps_pair('weapon', key, item))
        # итоги героя с самострелом: энергощита фокуса в паре нет, без пары — есть
        self.assertEqual((core.tot(key, item).get('es') or 0, desk.core.tot(key, item).get('es') or 0), (0, 12))

    def test_memory_never_holds_an_impossible_pair(self):
        app = self.start()
        sceptre = itemcopy.parse(HAND_SCEPTRE)
        other = itemcopy.parse(HAND_OTHER)
        for it in (sceptre, other):
            itemcopy.identify(app.catalog, it)
        # запись прежней сборки: два скипетра — более поздняя (её «Надеть» игра бы не приняла) не в счёт
        app.run.worn = {'weapon/': {'item': sceptre, 'at': 1}, 'offhand/': {'item': other, 'at': 2}}
        app._bump()
        self.assertEqual(app.view()['wornAt'], {'weapon': 'weapon/'})
        # «Снять» оружие, когда во второй руке скипетр: игра сама перекладывает его в основную — память тоже
        app.run.worn = {'weapon/': {'item': itemcopy.identify(app.catalog, itemcopy.parse(HAND_CROSSBOW.replace('Самострелы', 'Жезлы')
                                                                                         .replace('Самодельный самострел', 'Увядший жезл'))), 'at': 1},
                        'offhand/': {'item': other, 'at': 2}}
        self.assertTrue(app.wear({'forget': 'weapon/'}))
        self.assertEqual((sorted(app.run.worn), app.run.worn['weapon/']['item']['name']), (['weapon/'], 'Гремящий скипетр'))


def ring_item(name, *mods, rarity='Редкий', extra=()):
    """Кольцо копией игры: mods — пары (заголовок аффикса, строка)."""
    lines = ['Класс предмета: Кольца', 'Редкость: ' + rarity, name] + (['Железное кольцо'] if rarity in ('Редкий', 'Уникальный') else [])
    lines += ['--------', 'Уровень предмета: 20', '--------'] + list(extra)
    for head, line in mods:
        lines += ['{ %s }' % head, line]
    return '\n'.join(lines) + '\n'


FIRE = ('Суффикс "саламандры" (Уровень: 7) — Стихийный, Огонь, Сопротивление', '+20(11-25)% к сопротивлению огню')
COLD = ('Суффикс "пингвина" (Уровень: 7) — Стихийный, Холод, Сопротивление', '+20(11-25)% к сопротивлению холоду')
RING_A = ring_item('Кольцо А', FIRE, ('Префикс "Меткий" (Уровень: 1) — Атака', '+5(5-10) к меткости'))
RING_B = ring_item('Кольцо Б', COLD)
RING_GOOD = ring_item('Кольцо В', ('Суффикс "саламандры" (Уровень: 5) — Стихийный, Огонь, Сопротивление', '+30(26-30)% к сопротивлению огню'),
                      ('Суффикс "пингвина" (Уровень: 5) — Стихийный, Холод, Сопротивление', '+30(26-30)% к сопротивлению холоду'))
RING_BAD = ring_item('Кольцо Г', ('Суффикс "грома" (Уровень: 8) — Стихийный, Молния, Сопротивление', '+6(6-10)% к сопротивлению молнии'))
RING_MANA = ring_item('Кольцо Д', FIRE, ('Префикс "Перламутровый" (Уровень: 6) — Мана', '+50(40-59) к максимуму маны'),
                      ('Суффикс "удачи" (Уровень: 1)', '10(8-11)% повышение редкости найденных предметов'))


class CompareWordTest(unittest.TestCase):
    """Задание 23: окно сравнения отвечает одним словом. Найденный предмет — wear / keep / try / sell / uncounted (row.answer,
    cp.answer; мерка «оставить» — Desk.keep_word), надетый — слово ответа о крафте надетого; кнопки слота — слово вердикта;
    «не в счёт» — всё, что есть на предмете и на надетом, но не вошло в строки о герое. «Надеть» предмета, записанного в
    другом слоте того же вида, не стирает ни одной записи: слот занят — ничего не меняется; пуст — второй такой же
    предмет записывается («Надеть в Кольцо 2»)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log, self.plan, self.runs = root / 'Client.txt', root / 'plan.json', root / 'runs'
        self.log.write_text(LOG, encoding='utf-8')
        plan = dict(PLAN, slots=PLAN['slots'] + [{'id': 'ring1', 'name': 'Кольцо 1', 'classes': ['Ring'], 'gear': 'Ring'},
                                                 {'id': 'ring2', 'name': 'Кольцо 2', 'classes': ['Ring'], 'gear': 'Ring'}],
                    stages=[{'id': 'start', 'name': 'Старт', 'stats': ['res_fire', 'res_cold', 'res_lightning']}])
        self.plan.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def start(self):
        app = server.App(self.log, self.plan, self.runs)
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        if not (app.catalog or {}).get('stats'):
            self.skipTest('каталог данных игры без таблицы статов')
        return app

    def worn(self, app, slot, text, ts):
        self.assertTrue(app.take_copy(text, ts=ts))
        self.assertTrue(app.wear({'row': 'slot:%s:' % slot}))

    def rings(self):
        app = self.start()
        self.worn(app, 'ring1', RING_A, 10.0)
        self.worn(app, 'ring2', RING_B, 20.0)
        return app

    def copy(self, app, text, ts):
        self.assertTrue(app.take_copy(text, ts=ts))
        cp = app.view()['copy']
        return cp, {r['slot']: r for r in cp['rows']}

    RING_MIX = ring_item('Кольцо Е', ('Суффикс "саламандры" (Уровень: 1) — Стихийный, Огонь, Сопротивление', '+35(31-35)% к сопротивлению огню'),
                         ('Суффикс "грома" (Уровень: 1) — Стихийный, Молния, Сопротивление', '+35(31-35)% к сопротивлению молнии'))

    def test_a_mixed_exchange_names_what_decided(self):
        """Против кольца 2 живучесть вверх, а мана, какую ищет план, вниз (урона героя программа не посчитала — мана в счёт идёт):
        сама причина и говорит, что помешало, — «лучше на 10%, но мана a → b», строка обведена (dec). Против кольца 1 —
        только живучесть: число и есть причина. У слова окна — «решает» строки по умолчанию."""
        doc = json.loads(self.plan.read_text(encoding='utf-8'))
        doc['stages'][0]['stats'].append('mana')
        self.plan.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        app = self.rings()
        self.worn(app, 'ring2', ring_item('Кольцо Ю', ('Префикс "Перламутровый" (Уровень: 1) — Мана', '+8(5-9) к максимуму маны')), 25.0)
        cp, rows = self.copy(app, self.RING_MIX, 30.0)
        two, one = rows['ring2']['answer'], rows['ring1']['answer']
        self.assertEqual((cp['answer']['kind'], str(one['why'])), ('wear', 'лучше на 7%'))
        self.assertRegex(str(two['why']), r'^лучше на 10%, но мана \d+ → \d+( · .+)?$')
        self.assertEqual((two.get('by'), two['dec']), (None, 'mana'))
        self.assertEqual((one.get('by'), one.get('dec')), (None, None))
        self.assertEqual(cp['answer'].get('by'), rows[cp['pick'].split(':')[1]]['answer'].get('by') if ':' in str(cp.get('pick')) else cp['answer'].get('by'))
        cp, rows = self.copy(app, RING_GOOD, 40.0)
        self.assertEqual([(rows[s]['verdict'], rows[s]['answer'].get('dec')) for s in ('ring1', 'ring2')],
                         [('better', None), ('worse', 'mana')])

    def test_the_kind_of_the_base_is_only_a_row(self):
        """Род базы план хочет («AR → ES»), хаос на новом шлеме красный, а решает итог героя: род базы — только строка."""
        def helmet(name, base, prop, chaos):
            return '\n'.join(['Класс предмета: Шлемы', 'Редкость: Редкий', name, base, '--------', prop, '--------', 'Уровень предмета: 30', '--------',
                              '{ Суффикс "потерянных" (Уровень: 5) — Хаос, Сопротивление }', '+%d(8-23)%% к сопротивлению хаосу' % chaos]) + '\n'
        doc = json.loads(self.plan.read_text(encoding='utf-8'))
        doc['slots'] = [s for s in doc['slots'] if s['id'] != 'helmet'] + [{'id': 'helmet', 'name': 'Шлем', 'classes': ['Helmet'], 'gear': 'Helmet int_armour'}]
        doc['stages'][0]['slotStats'] = {'helmet': {'order': [], 'sum': ['res_chaos'], 'tie': []}}
        self.plan.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        app = self.start()
        self.worn(app, 'helmet', helmet('Шлем А', 'Ржавый большой шлем', 'Броня: 29', 15), 10.0)
        _cp, rows = self.copy(app, helmet('Шлем Б', 'Венок из ветвей', 'Энергетический щит: 19', 14), 20.0)
        st, ans = rows['helmet']['st'], rows['helmet']['answer']
        base = next(ln for ln in st['lines'] if ln['cls'] == 'kind')
        self.assertEqual((st['verdict'], st['by']['id'], base['now'], base['nowName'], base['newName']),
                         ('better', herostats.SURVIVAL, 'str_armour', 'AR', 'ES'))
        self.assertFalse(base.get('decides'))
        self.assertEqual((ans['kind'], ans.get('dec')), ('wear', None))

    def test_a_unique_goal_against_the_hero(self):
        """Цель слота — уникальный предмет. Надет он, найден редкий: с ним живучесть заметно больше — «НАДЕТЬ», немного больше — цель держит
        место. Надет сильный редкий, найден уникальный: «НЕ СЧИТАЮ», и окно говорит, что это цель плана и что решило. Слабый редкий он
        сменит, как прежде."""
        def vest(es, name='Доспех А', base='Плащ подпольщика', rarity='Редкий'):
            return '\n'.join(['Класс предмета: Нательные доспехи', 'Редкость: ' + rarity, name, base, '--------', 'Энергетический щит: %d' % es,
                              '--------', 'Уровень предмета: 30']) + '\n'
        self.log.write_text(LOG + ''.join(ln('20:20:%02d' % n, ': Проба (Волшебница) достигает %d уровня' % n) for n in range(2, 41)), encoding='utf-8')
        doc = json.loads(self.plan.read_text(encoding='utf-8'))
        doc['slots'] = [s for s in doc['slots'] if s['id'] != 'body'] + [{'id': 'body', 'name': 'Доспех', 'classes': ['Body Armour']}]
        doc['goals'] = doc['goals'] + [{'id': 'b-any', 'slot': 'body', 'title': 'любой', 'any': True},
                                       {'id': 'b-ship', 'slot': 'body', 'title': 'Затонувшее судно (The Sunken Vessel)'}]
        doc['stages'][0]['slotStats'] = {'body': {'order': [], 'sum': ['es', 'evasion', 'life'], 'tie': []}}
        self.plan.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        ship = vest(100, 'Затонувшее судно', 'Рыцарский доспех', 'Уникальный')
        app, ts = self.start(), 10.0
        self.assertEqual(app.view()['hero']['level'], 40)
        for worn, new, want in ((ship, vest(400), ('wear', 'better', herostats.SURVIVAL)), (ship, vest(103), ('sell', 'worse', 'base')),
                                (vest(400), ship, ('uncounted', 'worse', herostats.SURVIVAL)), (vest(60), ship, ('wear', 'better', 'base'))):
            with self.subTest(worn=worn[40:80], new=new[40:80]):
                self.worn(app, 'body', worn, ts)
                cp, rows = self.copy(app, new, ts + 1)
                row, ts = rows['body'], ts + 10
                self.assertEqual((cp['answer']['kind'], row['verdict'], row['st']['by']['id']), want)
                self.assertEqual((row['base']['wish'], row['base']['delta']), (True, 1 if new is ship else -1))
                why, by = str(cp['answer']['why']), cp['answer'].get('by')
                if want[0] == 'uncounted':
                    self.assertEqual(why, 'цель плана · без уникальных свойств — хуже на 33%')
                    self.assertRegex(str(by), r'^решает выживаемость героя: \d+ → \d+$')
                    self.assertEqual(row['answer']['dec'], herostats.SURVIVAL)
                else:
                    self.assertNotIn('цель плана', why)

    def test_the_mixed_exchange_number_does_not_touch_the_word(self):
        """Число смешанного обмена (herostats.MIXED) — у прежнего счёта строк: флаконы, обереги, монеты, «Крафт» о надетом. Слово о находке
        даёт итог героя, и с любым числом оно то же."""
        from unittest import mock
        app, got = self.rings(), []
        for ts, number in ((30.0, herostats.MIXED), (31.0, 100)):
            with mock.patch.object(herostats, 'MIXED', number):
                with app.cond:
                    app._bump()
                _cp, rows = self.copy(app, self.RING_MIX, ts)
                got.append([(rows[s]['verdict'], str(rows[s]['answer']['why'])) for s in ('ring1', 'ring2')])
        self.assertEqual(got[0], got[1])
        self.assertEqual([v for v, _why in got[0]], ['better', 'better'])

    def test_a_white_ring_tries_the_blue_orbs(self):
        """Задание 24, часть А: белое кольцо — верного пути нет, а синие сферы могут положить сопротивление. Задание 25: в
        кампании падает одна ступень сфер, она и дорогая — шанс ниже порога автора (20%) «ПРОДАТЬ» с шансом в причине;
        от порога — «ПОПРОБОВАТЬ N%»: одна следующая сфера, подпись «если выпадет» и строки шанса."""
        import craftdesk
        # герою 16 уровня впору все свойства кольца 20-го (0,8 × уровень свойства): вещь из его зоны, а не из тайника
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(ln('20:40:00', ': Проба (Чародейка) достигает 16 уровня'))
        app = self.rings()
        if not (app.catalog or {}).get('craft'):
            self.skipTest('каталог без части о крафте')
        self.assertEqual(app.view()['hero']['level'], 16)
        white = 'Класс предмета: Кольца\nРедкость: Обычный\nЖелезное кольцо\n--------\nУровень предмета: 20\n'
        cp, rows = self.copy(app, white, 30.0)
        self.assertEqual(cp['answer']['kind'], 'sell', cp['answer'])
        self.assertRegex(str(rows['ring2']['answer']['why']), r'^хуже на \d+% · шанс синими сферами \d+%$')
        saved = craftdesk.DEAR_FLOOR
        craftdesk.DEAR_FLOOR = 0.05
        try:
            craftdesk._CHEAP.clear()
            cp, rows = self.copy(app, white, 40.0)
        finally:
            craftdesk.DEAR_FLOOR = saved
            craftdesk._CHEAP.clear()
        a = cp['answer']
        self.assertEqual(a['kind'], 'try', a)
        self.assertRegex(str(a['oddsText']), r'\d')
        r = rows[next(s for s in ('ring1', 'ring2') if rows[s]['answer']['kind'] == 'try')]['answer']
        self.assertEqual(str(r['step']['ifText']), 'если выпадет')
        self.assertTrue(r['step']['lines'])
        self.assertEqual([str(t['tool']) for t in r['step']['tools']], ['Сфера превращения (Orb of Transmutation)'])

    def test_the_window_word_and_the_wear_go_to_one_row(self):
        """П4 (ошибка живой 117, нашла сессия вида): у предмета на два слота слово окна, его тело, «Надеть» и клавиша в
        игре — одна строка. Пока игрок слот не выбрал, строка по умолчанию (cp.pick) — та, что дала слово окна; клавиша
        надевает в неё. Игрок выбрал слот сам — слово, шанс и причина окна от выбранной строки, выбор не перебивается.
        Слово строк подменено (Desk.hold_word): путь окна — настоящий."""
        from unittest import mock
        import craftdesk
        TRY = 'сейчас хуже надетого · костью может стать лучше'
        names = lambda app: {k.split('/')[0]: v['item']['name'] for k, v in app.run.worn.items()}     # noqa: E731
        for try_slot, other in (('ring1', 'ring2'), ('ring2', 'ring1')):
            def hold_word(desk, slot, key, item, try_slot=try_slot, **_kw):
                got = {'keep': False, 'weak': None, 'steps': [], 'room': None}
                if slot == try_slot:
                    return {'kind': 'try', 'why': TRY, 'p': 0.21, 'cheap': None, 'white': False, 'slot': slot,
                            'key': key, 'by': None, 'dear': {'p': 0.21}, 'got': got}
                return {'kind': 'sell', 'why': 'хуже надетого', 'p': None, 'cheap': None, 'white': False,
                        'slot': slot, 'key': key, 'by': None, 'got': got}
            step = lambda desk, item, h: {'tools': [], 'out': None, 'lines': []}       # noqa: E731
            want, mine = 'slot:%s:' % try_slot, 'slot:%s:' % other
            with mock.patch.object(craftdesk.Desk, 'hold_word', hold_word), mock.patch.object(craftdesk.Desk, 'hold_step', step):
                app = self.rings()
                if not (app.catalog or {}).get('craft'):
                    self.skipTest('каталог без части о крафте')
                cp, rows = self.copy(app, RING_BAD, 30.0)
                self.assertEqual((cp['answer']['kind'], cp['answer']['row'], cp['pick']), ('try', want, want), try_slot)
                self.assertEqual(str(cp['answer']['oddsText']), '21%')
                self.assertTrue(app.hotkey_wear())
                self.assertEqual(names(app)[try_slot], 'Кольцо Г', try_slot)
                self.assertNotEqual(names(app)[other], 'Кольцо Г', try_slot)
                # выбор игрока: слово окна — его строки («продать», её причина), строка по умолчанию — его
                app = self.rings()
                cp, rows = self.copy(app, RING_BAD, 40.0)
                self.assertTrue(app.wear({'choose': mine}))
                cp = app.view()['copy']
                self.assertEqual((cp['answer']['kind'], str(cp['answer']['why']), cp['pick']),
                                 ('sell', 'хуже надетого', mine), try_slot)
                self.assertTrue(app.wear({'choose': want}))
                cp = app.view()['copy']
                self.assertEqual((cp['answer']['kind'], cp['answer']['row'], cp['pick']), ('try', want, want), try_slot)

    def test_the_bench_repeats_the_window_word(self):
        """Задание 31, поправка ведущей к договору данных: у «Верстака» найденного предмета слово, шанс, причина и «решает»
        — ответа окна, шаги и прочее — строки окна; t.wear — проверка
        надевания той же строки (row.wear). Слово строк подменено (Desk.hold_word): путь окна — настоящий."""
        from unittest import mock
        import craftdesk
        app = self.rings()
        if not (app.catalog or {}).get('craft'):
            self.skipTest('каталог без части о крафте')

        def hold_word(desk, slot, key, item, **_kw):
            return {'kind': 'sell', 'why': 'хуже надетого', 'p': None, 'cheap': None, 'white': False,
                    'slot': slot, 'key': key, 'by': None, 'got': {'keep': False, 'weak': None, 'steps': [], 'room': None}}
        with mock.patch.object(craftdesk.Desk, 'hold_word', hold_word):
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            with app.cond:
                v = app.view('ru', bosses=False)
                t = app.craft_view('ru', v)['table']
        cp = v['copy']
        row = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.assertEqual((cp['answer']['kind'], str(cp['answer']['why'])), ('sell', 'хуже надетого'))
        self.assertEqual(str(row['answer']['why']), 'хуже надетого')
        self.assertEqual((t['found']['kind'], str(t['found']['why'])), ('sell', 'хуже надетого'))
        self.assertEqual(t['slot'], row['slot'])
        self.assertEqual(t.get('wear'), row.get('wear'))

    def test_wear_goes_where_the_word_says_better(self):
        """П4, «НАДЕТЬ»: слово — от строки, где предмет лучше и надеть можно; строка по умолчанию — она, туда и клавиша
        в игре, даже когда по сравнению программа сперва выбрала бы другую (там «надеть пока нельзя»: строка подменена)."""
        from unittest import mock
        app = self.rings()
        cp, rows = self.copy(app, RING_GOOD, 30.0)
        first = cp['pick']
        self.assertEqual(cp['answer']['kind'], 'wear')
        other = next(r['row'] for r in cp['rows'] if r['row'] != first and r['slot'] in ('ring1', 'ring2'))
        real = server.App._answer_rows

        def rows_keep(app_, cp_, *a, **k):
            real(app_, cp_, *a, **k)
            for r in cp_['rows']:
                if r['row'] == first:
                    r['answer'] = dict(r.get('answer') or {}, kind='keep', why='надеть пока нельзя')
        with mock.patch.object(server.App, '_answer_rows', rows_keep):
            app = self.rings()
            cp, rows = self.copy(app, RING_GOOD, 40.0)
            self.assertEqual((cp['answer']['kind'], cp['answer']['row'], cp['pick']), ('wear', other, other))
            self.assertTrue(app.hotkey_wear())
        spot = other.split(':')[1]
        self.assertEqual({k.split('/')[0]: v['item']['name'] for k, v in app.run.worn.items()}[spot], 'Кольцо В')

    def test_a_new_copy_goes_out_in_two_steps(self):
        """Задание 36: новая копия — сначала лёгкий шаг (view_light: прежнее состояние окна, копия шапкой — pending, at,
        until, имя, база, редкость, картинка, строки-кандидаты без счёта {row, slot, slotName}, pick нет; новый камень —
        way.pending с именем и at), потом полный ответ (pending нет, есть answer и took). Прочие вызовы view() — всегда
        полные: клавиша «Надеть» сразу после копии досчитывает ответ и надевает."""
        app = self.rings()
        with app.cond:
            app.view_json('ru')
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            light = json.loads(app.view_light('ru'))
            full = app.view('ru')
        cp = light['copy']
        self.assertEqual(sorted(cp), ['at', 'base', 'icon', 'name', 'pending', 'rarity', 'rows', 'until'])
        self.assertEqual((cp['pending'], cp['at'], cp['name']), (True, 30.0, 'Кольцо Г'))
        self.assertEqual([(r['row'], r['slot']) for r in cp['rows']], [(r['row'], r['slot']) for r in full['copy']['rows']])
        self.assertTrue(all(sorted(r) == ['row', 'slot', 'slotName'] for r in cp['rows']))
        self.assertNotIn('pending', full['copy'])
        self.assertIsInstance(full['copy']['took'], int)
        self.assertIn('answer', full['copy'])
        with app.cond:
            self.assertTrue(app.hotkey_wear())
        if (app.catalog or {}).get('waystones'):
            with app.cond:
                app.view_json('ru')
                self.assertTrue(app.take_copy(WAYSTONE, ts=40.0))
                w = json.loads(app.view_light('ru'))['way']
            self.assertEqual((w['pending'], w['at']), (True, 40.0))
            self.assertTrue(w['name'])

    def test_the_play_stream_tells_the_clock_at_sending(self):
        """Часы программы — в миг отправки (App.stamp: поле sent). Лёгкий шаг новой копии несёт голову прошлого
        полного прохода — его now отстаёт на всю тишину до копии; страница сверяла часы по now, и карточка камня жила
        свои 15 с и ещё эту тишину (слова автора 2026-12-06: «подсказка о сложности путевого камня не закрывается по
        истечении таймера, даже если поиск босса не начинался»). Каждое состояние окну «Игры» — с sent в миг отправки:
        у лёгкого шага не раньше копии; поток «Крафта» часов не несёт (страница «Крафта» по ним ничего не отмеряет)."""
        import http.client
        import threading
        self.assertEqual(server.App.stamp('{"a": 1}', 5.0), '{"a": 1, "sent": 5.0}')
        self.assertEqual(server.App.stamp('{}', 5.0), '{"sent": 5.0}')
        app = self.rings()
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app, 0))
        port = httpd.server_address[1]
        httpd.RequestHandlerClass = server.make_handler(app, port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        conns = []

        def stream(path):
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
            c.request('GET', path)
            conns.append(c)
            return c.getresponse()

        def data(r):
            while True:
                line = r.fp.readline().decode('utf-8')
                if not line:
                    raise AssertionError('поток закрыт')
                if line.startswith('data: '):
                    return json.loads(line[len('data: '):])
        try:
            page = stream('/api/events?lang=ru')
            first = data(page)
            self.assertGreaterEqual(first['sent'], first['now'])
            time.sleep(1.0)                 # тишина: состояние не меняется
            with app.cond:
                self.assertTrue(app.take_copy(RING_BAD))
                at = app.copied['at']
            light, full = data(page), data(page)
            self.assertTrue(light['copy']['pending'])
            self.assertEqual(light['now'], first['now'])        # голова прошлого прохода — так задумано (задание 36)
            self.assertGreaterEqual(light['sent'], at)          # а часы — в миг отправки, после копии
            self.assertGreaterEqual(light['sent'] - light['now'], 1.0)
            self.assertNotIn('pending', full['copy'])
            self.assertGreaterEqual(full['sent'], full['now'])
            if (app.catalog or {}).get('craft'):
                self.assertNotIn('sent', data(stream('/api/events?what=craft&lang=ru')))
        finally:
            for c in conns:
                c.close()
            httpd.shutdown()
            httpd.server_close()

    def test_a_copy_waiting_for_the_lock_stops_the_old_answer(self):
        """К1(36) по настоящему пути (замер ведущей 05.12, lead167_stale): копию несёт ДРУГОЙ поток (сторож буфера —
        App.bring_copy; клавиша — то же с hotkey_item) — он упирается в замок, пока поток окна считает ответ о прежней
        копии. Поток копии отмечается до ожидания замка: ответ о прежней копии после этого не уходит ни одному окну («Игра»
        — две страницы, «Крафт»), тяжёлый счёт не начинается, пока копия ждёт замок; лёгкий шаг новой копии уходит сразу,
        как её приняли (окна ждут на условии, а не захватывают замок по кругу)."""
        import http.client
        import threading
        from unittest import mock
        app = self.rings()
        craft = bool((app.catalog or {}).get('craft'))
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app, 0))
        port = httpd.server_address[1]
        httpd.RequestHandlerClass = server.make_handler(app, port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        events, conns, slow = {}, [], {'on': False}
        real_full, real_text = server.App.view_json, server.App._craft_text

        def full(app_, lang):
            out = real_full(app_, lang)
            if slow['on']:
                time.sleep(0.8)         # счёт ответа держит замок: поток окна зовёт view_json под ним
            return out

        def text(app_, lang, v=None):
            out = real_text(app_, lang, v)
            if slow['on']:
                time.sleep(0.8)         # «Верстак» считается под замком (craft_json)
            return out

        def watch(name, path):
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=60)
            c.request('GET', path)
            conns.append(c)
            r = c.getresponse()
            events[name] = []

            def read():
                while True:
                    try:
                        line = r.fp.readline().decode('utf-8')
                    except (OSError, ValueError):
                        return
                    if not line:
                        return
                    if line.startswith('data: '):
                        events[name].append((time.monotonic(), json.loads(line[len('data: '):])))
            threading.Thread(target=read, daemon=True).start()

        def copy_of(name, d):
            # (at, pending) копии в событии: у «Игры» — copy, у «Крафта» — table
            x = (d.get('table') if name == 'craft' else d.get('copy')) or {}
            return x.get('at'), bool(x.get('pending'))

        def until(pred, timeout=30.0):
            t0 = time.monotonic()
            while not pred():
                if time.monotonic() - t0 > timeout:
                    raise AssertionError('не дождался: %s' % {n: [copy_of(n, d) for _t, d in e] for n, e in events.items()})
                time.sleep(0.01)
        try:
            with mock.patch.object(server.App, 'view_json', full), mock.patch.object(server.App, '_craft_text', text):
                names = ['play', 'play2'] + (['craft'] if craft else [])
                watch('play', '/api/events?lang=ru')
                watch('play2', '/api/events?lang=ru')
                if craft:
                    watch('craft', '/api/events?what=craft&lang=ru')
                until(lambda: all(events.get(n) for n in names))
                for key in (False, True):           # сторож буфера, потом клавиша
                    with app.cond:
                        self.assertTrue(app.take_copy(RING_GOOD))
                        at1 = app.copied['at']
                    slow['on'] = True
                    # все окна получили лёгкий шаг первой копии — тяжёлый счёт о ней идёт (держит замок)
                    until(lambda: all(any(copy_of(n, d) == (at1, True) for _t, d in events[n]) for n in names))
                    time.sleep(0.3)
                    t_in = time.monotonic()
                    got = []
                    th = threading.Thread(target=lambda: got.append(app.bring_copy(RING_BAD, key=key)))
                    th.start()
                    th.join(timeout=30)
                    t_taken = time.monotonic()
                    self.assertEqual(got, [True], key)
                    slow['on'] = False
                    with app.cond:
                        at2 = app.copied['at']
                    until(lambda: all(any(copy_of(n, d) == (at2, False) for _t, d in events[n]) for n in names))
                    for n in names:
                        after = [(t, copy_of(n, d)) for t, d in events[n] if t >= t_in]
                        # ответа о первой копии после прихода второй нет ни у одного окна
                        self.assertFalse([x for x in after if x[1][0] == at1], (n, key, after))
                        # первое после прихода — лёгкий шаг второй, сразу как её приняли; потом её ответ
                        self.assertEqual([x[1] for x in after][:2], [(at2, True), (at2, False)], (n, key, after))
                        self.assertLess(after[0][0] - t_taken, 0.25, (n, key))
                    self.assertEqual(app._carriers, ())
        finally:
            for c in conns:
                c.close()
            httpd.shutdown()
            httpd.server_close()

    def test_the_bench_says_counting_right_after_wear(self):
        """Их слова 14.12: после F2 «Надеть» «Верстак» менялся без знака счёта — «нет индикации, что считается». Поток
        «Крафта» после «Надеть» сначала шлёт лёгкий шаг (pending, «надет») — тот же блок «СЧИТАЮ», что у новой копии, —
        потом ответ о надетом."""
        import http.client
        import threading
        app = self.rings()
        if not (app.catalog or {}).get('craft'):
            self.skipTest('каталог без данных крафта')
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app, 0))
        port = httpd.server_address[1]
        httpd.RequestHandlerClass = server.make_handler(app, port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        events = []
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=60)
        try:
            c.request('GET', '/api/events?what=craft&lang=ru')
            r = c.getresponse()

            def read():
                while True:
                    try:
                        line = r.fp.readline().decode('utf-8')
                    except (OSError, ValueError):
                        return
                    if not line:
                        return
                    if line.startswith('data: '):
                        t = json.loads(line[len('data: '):]).get('table') or {}
                        events.append((t.get('at'), bool(t.get('pending')), bool(t.get('worn'))))
            threading.Thread(target=read, daemon=True).start()

            def until(pred):
                t0 = time.monotonic()
                while not pred():
                    if time.monotonic() - t0 > 30:
                        raise AssertionError(events)
                    time.sleep(0.01)
            until(lambda: events)
            now = time.time()
            self.assertTrue(app.bring_copy(RING_GOOD, key=True, at=now))
            until(lambda: (now, False, False) in events)
            n = len(events)
            self.assertTrue(app.bring_copy(RING_GOOD, key=True, at=now + 2))
            self.assertIsNotNone(app.wore)
            until(lambda: (now, False, True) in events[n:])
            self.assertEqual(events[n:][:2], [(now, True, True), (now, False, True)])
        finally:
            c.close()
            httpd.shutdown()
            httpd.server_close()

    def test_every_window_gets_its_loading_before_the_answer(self):
        """Задание 36: у каждого окна свой порядок «загрузка → его ответ» (поток событий /api/events): две страницы «Игры»
        и «Крафт» получают сначала лёгкий шаг (pending), потом ответ; счёт ответа о новой копии не начат, пока лёгкий шаг
        не ушёл всем окнам. Окно, что зависло (лёгкий шаг ему не уходит), держит счёт только до отсрочки LIGHT_WAIT."""
        import http.client
        import threading
        from unittest import mock
        app = self.rings()
        craft = bool((app.catalog or {}).get('craft'))
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app, 0))
        port = httpd.server_address[1]
        httpd.RequestHandlerClass = server.make_handler(app, port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        log, conns = [], []
        real_full, real_light = server.App.view_json, server.App.view_light

        def full(app_, lang):
            log.append(('full', time.monotonic()))
            return real_full(app_, lang)

        def light(app_, lang):
            out = real_light(app_, lang)
            log.append(('light', time.monotonic()))
            return out

        def stream(path):
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
            c.request('GET', path)
            conns.append(c)
            return c.getresponse()

        def data(r):
            while True:
                line = r.fp.readline().decode('utf-8')
                if not line:
                    raise AssertionError('поток закрыт')
                if line.startswith('data: '):
                    return json.loads(line[len('data: '):])
        try:
            with mock.patch.object(server.App, 'view_json', full), mock.patch.object(server.App, 'view_light', light), \
                    mock.patch.object(server, 'LIGHT_WAIT', 3.0):
                pages = [stream('/api/events?lang=ru'), stream('/api/events?lang=ru')]
                for r in pages:
                    data(r)
                desk = stream('/api/events?what=craft&lang=ru') if craft else None
                if desk is not None:
                    data(desk)
                with app.cond:
                    del log[:]
                    self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
                firsts = [data(r) for r in pages]
                seconds = [data(r) for r in pages]
                self.assertTrue(all(f['copy']['pending'] and f['copy']['at'] == 30.0 for f in firsts))
                self.assertTrue(all('pending' not in s['copy'] and s['copy']['at'] == 30.0 and s['copy'].get('answer')
                                    for s in seconds))
                kinds = [k for k, _t in log]
                self.assertEqual(kinds[:2], ['light', 'light'], kinds)
                if desk is not None:
                    t1, t2 = data(desk)['table'], data(desk)['table']
                    self.assertEqual((t1.get('pending'), t1.get('at'), t1.get('name')), (True, 30.0, 'Кольцо Г'))
                    self.assertNotIn('pending', t2)
            # К1(36): вторая копия, пришедшая, пока поток считал ответ о первой, — ответ о первой не отправляется:
            # сразу лёгкий шаг второй, потом её ответ (здесь ключ сменился под замком того же потока; настоящий путь —
            # копия из другого потока — test_a_copy_waiting_for_the_lock_stops_the_old_answer)
            with app.cond:
                done = []

                def full_then_copy(app_, lang):
                    out = real_full(app_, lang)
                    if not done:
                        done.append(True)
                        app_.take_copy(RING_BAD, ts=45.0)
                    return out
            with mock.patch.object(server.App, 'view_json', full_then_copy), mock.patch.object(server, 'LIGHT_WAIT', 3.0):
                with app.cond:
                    self.assertTrue(app.take_copy(RING_GOOD, ts=44.0))
                got = []
                while len(got) < 3:
                    d = data(pages[0])['copy']
                    got.append((d.get('at'), bool(d.get('pending'))))
                    if got[-1] == (45.0, False):
                        break
                self.assertEqual(got, [(44.0, True), (45.0, True), (45.0, False)])
            # зависшее окно: лёгкий шаг ему не уходит — счёт ответа ждёт только отсрочку
            with mock.patch.object(server.App, 'view_json', full), mock.patch.object(server, 'LIGHT_WAIT', 0.3):
                with app.cond:
                    app._streams[object()] = (False, ('зависло',))
                    del log[:]
                    t0 = time.monotonic()
                    self.assertTrue(app.take_copy(RING_GOOD, ts=50.0))
                first, second = data(pages[0]), data(pages[0])
                self.assertTrue(first['copy']['pending'])
                self.assertEqual((second['copy']['at'], 'pending' in second['copy']), (50.0, False))
                started = [t for k, t in log if k == 'full']
                self.assertGreaterEqual(started[0] - t0, 0.25)
                self.assertLess(started[0] - t0, 3.0)
        finally:
            for c in conns:
                c.close()
            httpd.shutdown()

    def test_the_reason_is_of_the_row_that_gave_the_word(self):
        """У двух колец причина и шанс окна — строки, что дала слово: у «попробовать» — выбранной программой, у «продать» — той, где предмет
        ближе всего к надетому; общих фраз о двух местах нет. Слово строк подменено (Desk.hold_word): путь окна — настоящий."""
        from unittest import mock
        import craftdesk
        app = self.rings()
        if not (app.catalog or {}).get('craft'):
            self.skipTest('каталог без части о крафте')
        BLUE = 'сейчас хуже на 4% · синими сферами и сущностью может стать лучше'
        BONE = 'сейчас хуже на 7% · сущностью и костью может стать лучше'
        SIDE = 'хуже на 4% · суффикс занят — сопротивление огню здесь не появится'
        plan = {}

        def hold_word(desk, slot, key, item, **_kw):
            p, why = plan[slot]
            out = {'kind': 'try' if p else 'sell', 'got': {'keep': False, 'weak': None, 'steps': [], 'room': None}, 'why': why,
                   'p': p, 'cheap': None, 'white': False, 'slot': slot, 'key': key, 'by': None}
            if why == BONE:
                out['dear'] = {'p': p}
            return out

        step = lambda desk, item, h: {'tools': [], 'out': None, 'lines': []}       # noqa: E731
        ts = 50.0
        for ring1, ring2, kind in (((0.30, BLUE), (0.20, BLUE), 'try'), ((0.30, BLUE), (0.40, BONE), 'try'), ((None, SIDE), (0.40, BONE), 'try'),
                                   ((None, SIDE), (None, 'хуже на 9%'), 'sell')):
            plan.update(ring1=ring1, ring2=ring2)
            ts += 10
            with mock.patch.object(craftdesk.Desk, 'hold_word', hold_word), mock.patch.object(craftdesk.Desk, 'hold_step', step):
                cp, rows = self.copy(app, RING_BAD, ts)
            a = cp['answer']
            self.assertEqual([rows[s]['answer']['kind'] for s in ('ring1', 'ring2')], ['try' if x[0] else 'sell' for x in (ring1, ring2)])
            chosen = next(r for r in cp['rows'] if r['row'] == (a['row'] or cp['pick']))
            self.assertEqual((a['kind'], str(a['why'])), (kind, plan[chosen['slot']][1]))
            if kind == 'try':
                self.assertEqual(str(a['oddsText']), str(chosen['answer']['oddsText']))

    def test_found_ring_gets_one_word(self):
        app = self.rings()
        cp, rows = self.copy(app, RING_GOOD, 30.0)
        self.assertEqual((cp['answer']['mode'], cp['answer']['kind']), ('found', 'wear'))
        self.assertRegex(str(cp['answer']['why']), r'^лучше на \d+%$')
        self.assertEqual([(rows[s]['answer']['kind'], rows[s]['answer']['word']) for s in ('ring1', 'ring2')],
                         [('wear', 'better'), ('wear', 'better')])
        # «вместо» — надетое строки; строки о герое — строки сравнения
        self.assertEqual([x['name'] for x in rows['ring1']['answer']['vs']], ['Кольцо А'])
        cp, rows = self.copy(app, RING_BAD, 40.0)
        self.assertEqual([rows[s]['verdict'] for s in ('ring1', 'ring2')], ['same', 'same'])
        # почти такое же, как надетое, ничего не ждёт — «НЕ НУЖНО», у каждого слота своё число; окно говорит о строке, что выбрана
        for s in ('ring1', 'ring2'):
            self.assertEqual((rows[s]['answer']['kind'], str(rows[s]['answer']['why'])),
                             ('sell', 'почти так же: \u22122%'))
        pick = next(r for r in cp['rows'] if r['row'] == cp['pick'])
        self.assertEqual((cp['answer']['kind'], str(cp['answer']['why'])), ('sell', str(pick['answer']['why'])))
        if (app.catalog or {}).get('craft'):
            # тот же ответ — у блока о крафте карточки слота (одна мера)
            self.assertEqual([str(rows[s]['craftLine']['answer']) for s in ('ring1', 'ring2')], ['Не нужно'] * 2)
        # кольцо 1 пусто, а кольцо 99-го уровня надеть пока нельзя — «ПОЗЖЕ», причина — «с 99 уровня героя: слот пуст»
        self.assertTrue(app.wear({'forget': 'ring1/'}))
        high = RING_GOOD.replace('--------\nУровень предмета: 20', '--------\nТребуется: Уровень 99\n--------\nУровень предмета: 20')
        cp, rows = self.copy(app, high, 50.0)
        self.assertEqual((rows['ring1']['wear']['state'], rows['ring1']['answer']['kind'], rows['ring1']['answer']['word'],
                          str(rows['ring1']['answer']['why']), cp['answer']['kind']),
                         ('no', 'keep', 'empty', 'с 99 уровня героя: слот пуст', 'keep'))

    def test_everything_on_the_item_is_named(self):
        """«не в счёт»: стат модели — с разницей со знаком (мана), строка, которой модель не читает, — текстом игры без
        пределов броска; только на надетом — «уйдёт: …»; равное на обоих (огонь) — ни там, ни там."""
        app = self.rings()
        cp, rows = self.copy(app, RING_MANA, 30.0)
        a = rows['ring1']['answer']
        offs = [(o['kind'], str(o['text']), o.get('diff')) for o in a['offs']]
        self.assertIn(('stat', 'не в счёт: мана', 50), offs)
        self.assertIn(('text', 'не в счёт: 10% повышение редкости найденных предметов', None), offs)
        self.assertIn(('gone', 'уйдёт: +5 к меткости', None), offs)
        # огонь — стат билда: строкой о герое (или равным — в same), в «не в счёт» его нет
        self.assertIn('res_fire', [ln.get('id') for ln in rows['ring1']['st']['lines']] + list(a['same']))
        self.assertNotIn('res_fire', [o.get('id') for o in a['offs']])
        # у второго кольца (холод) огонь — в строках о героe, не в «не в счёт»
        self.assertIn('res_fire', [ln['id'] for ln in rows['ring2']['st']['lines']])
        self.assertNotIn('уйдёт: +5 к меткости', [str(o['text']) for o in rows['ring2']['answer']['offs']])

    def test_a_worn_ring_is_never_moved_by_wear(self):
        app = self.rings()
        cp, rows = self.copy(app, RING_A, 30.0)
        self.assertEqual((cp['answer']['mode'], cp['answer']['row'], cp['answer']['into']), ('worn', 'slot:ring1:', None))
        self.assertTrue(rows['ring2']['answer']['twin'])
        # кольцо 2 занято другим кольцом: «Надеть» ничего не меняет ни запросом, ни клавишей
        self.assertFalse(app.wear({'row': 'slot:ring2:'}))
        self.assertFalse(app.hotkey_wear())
        self.assertEqual({k: v['item']['name'] for k, v in app.run.worn.items()}, {'ring1/': 'Кольцо А', 'ring2/': 'Кольцо Б'})
        # кольцо 2 пусто: «Надеть в Кольцо 2» записывает второе такое же кольцо и ничего не снимает
        self.assertTrue(app.wear({'forget': 'ring2/'}))
        cp, rows = self.copy(app, RING_A, 40.0)
        self.assertEqual((cp['answer']['into'], cp['answer']['intoName'], cp['answer']['intoKind']), ('slot:ring2:', 'Кольцо 2', 'twin'))
        self.assertFalse(rows['ring2']['answer']['twin'])
        self.assertFalse(app.hotkey_wear())              # клавиша — в строку по умолчанию, а это надетое кольцо
        self.assertTrue(app.wear({'row': 'slot:ring2:'}))
        self.assertEqual({k: v['item']['name'] for k, v in app.run.worn.items()}, {'ring1/': 'Кольцо А', 'ring2/': 'Кольцо А'})

    def test_unique_and_corrupted_words(self):
        app = self.rings()
        cp, _ = self.copy(app, ring_item('Петля', ('Уникальное свойство', '+6(6-10)% к сопротивлению молнии'), rarity='Уникальный'), 30.0)
        self.assertEqual((cp['answer']['kind'], str(cp['answer']['why'])),
                         ('sell', 'почти так же: \u22122%'))      # все его строки посчитаны
        bad = RING_BAD.replace('Уровень предмета: 20\n--------\n', 'Уровень предмета: 20\n--------\nОсквернено\n--------\n')
        cp, rows = self.copy(app, bad, 40.0)
        self.assertEqual((rows['ring1']['answer']['kind'], str(rows['ring1']['answer']['why'])),
                         ('sell', 'почти так же: \u22122% · осквернён — изменить нельзя'))
        self.assertEqual(str(cp['answer']['why']), str(rows[cp['pick'].split(':')[1]]['answer']['why']))
        worse = ring_item('Кольцо З', ('Суффикс "мастерства" (Уровень: 1)', '+5(5-8) к меткости'), extra=['Осквернено', '--------'])
        cp, rows = self.copy(app, worse, 50.0)
        self.assertEqual(rows['ring1']['answer']['kind'], 'sell')
        self.assertRegex(str(rows['ring1']['answer']['why']), r'^хуже на \d+% · осквернён — изменить нельзя$')
        self.assertEqual(str(cp['answer']['why']), str(rows[cp['pick'].split(':')[1]]['answer']['why']))


class PathHookServerTest(unittest.TestCase):
    """Задание 34, шаг 2 (крючок пути), сервер: пока путь считается — копия «СЧИТАЮ», слова нет ни в каком виде (ответ
    окна, слово строк, блок о крафте, «Верстак»); счёт — потоком пути вне общего замка; новая копия прекращает прежний счёт
    и не ждёт его; упавший счёт — слово без ступени, строка в журнал, поток живёт. Условия ступени (Desk.path_rung) и модуль
    пути (craftpath.chance) — заглушки: их проверяют test_craftdesk.PathHookTest и тесты модуля."""

    RISE = 'полным крафтом может стать лучше на 5% и больше'          # слово пути — вторая половина причины, первую говорит окно (Desk.hold_word)
    PATH1 = PATH2 = 'сейчас почти так же: \u22122% · ' + RISE
    RING_BAD2 = ring_item('Кольцо Ж', ('Суффикс "грома" (Уровень: 8) — Стихийный, Молния, Сопротивление',
                                       '+7(6-10)% к сопротивлению молнии'))
    # заготовки окна сравнения (герой с двумя кольцами) — без его тестов
    setUp, tearDown = CompareWordTest.setUp, CompareWordTest.tearDown
    start, worn, rings = CompareWordTest.start, CompareWordTest.worn, CompareWordTest.rings

    def stub(self, rounds=20, work=2000, fails=0):
        """Заглушки: path_rung ставит задание (Desk.path_due), пока путь не готов, и даёт «попробовать» полным крафтом,
        когда готов; chance зовёт tick между «путями» и считает в интерпретаторе (work — труд на путь), потом кладёт
        готовый ответ; fails — сколько первых счётов падает."""
        import craftdesk
        st = {'ready': set(), 'calls': [], 'stopped': 0, 'fails': fails}

        def rung(desk, slot, key, item, h):
            sig = craftdesk.craftcore.sig(item)
            fail = desk.fail_of(slot, key, sig)
            if fail in desk.path_failed:
                return None
            if (slot, key, sig) not in st['ready']:
                desk.path_due[(slot, key, sig)] = {'slot': slot, 'key': key, 'item': item, 'bar': None, 'fail': fail}
                return dict(h, wait=True)
            first = {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'lvl': 0, 'cheap': True}
            return dict(h, kind='try', p=0.3, dear=None, white=False, why=self.RISE,
                        path={'p': 0.3, 'cheap': True, 'luck': 1.0, 'first': first})

        def chance(core, slot, key, item, bar, tick=None):
            st['calls'].append(slot)
            for _ in range(rounds):
                if tick is not None and tick():
                    st['stopped'] += 1
                    return None
                sum(i * i for i in range(work))
            if st['fails'] > 0:
                st['fails'] -= 1
                raise ValueError('boom')
            st['ready'].add((slot, key, craftdesk.craftcore.sig(item)))
            st.setdefault('order', []).append((slot, craftdesk.craftcore.sig(item)))
            return {'p': 0.3}
        return st, rung, chance

    def until(self, pred, timeout=30.0):
        t0 = time.monotonic()
        while not pred():
            self.assertLess(time.monotonic() - t0, timeout)
            time.sleep(0.01)

    @staticmethod
    def look(app):
        with app.cond:
            v = app.view('ru', bosses=False)
            t = app.craft_view('ru', v)['table']
        return v['copy'], t

    def crafted(self):
        app = self.rings()
        if not (app.catalog or {}).get('craft'):
            self.skipTest('каталог без части о крафте')
        return app

    def test_the_copy_counts_without_a_word(self):
        """Пока путь считается, копия «СЧИТАЮ» (cp.pending): ни ответа окна, ни слова строк, ни блока о крафте; «Верстак» —
        t.pending. Готово — слово целиком: «сейчас хуже надетого · полным крафтом…»; took — со временем пути."""
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, rung, chance = self.stub()
        with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', chance):
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            cp, t = self.look(app)
            self.assertTrue(cp['pending'])
            self.assertIsNone(cp['answer'])
            self.assertTrue(cp['rows'])
            self.assertTrue(all(r['answer'] is None and r['craftLine'] is None for r in cp['rows']))
            self.assertTrue(t['pending'])
            self.until(lambda: not self.look(app)[0].get('pending'))
            cp, t = self.look(app)
        self.assertEqual(len(st['ready']), 2)
        self.assertEqual((cp['answer']['kind'], str(cp['answer']['why'])), ('try', self.PATH2))
        self.assertTrue(all(r['answer']['kind'] == 'try' and r['answer']['path'] for r in cp['rows']))
        self.assertFalse(t.get('pending'))
        self.assertGreaterEqual(cp['took'], 0)

    def early(self, st, words):
        """Заглушки пути, чьё слово известно раньше числа: счёт с over кладёт слово (кроме мест не из words — там слово скажет только
        полный счёт), без over — ответ. go — разрешение считать числа."""
        import craftdesk
        go, first = threading.Event(), {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'lvl': 0, 'cheap': True}

        def rung(desk, slot, key, item, h):
            sig = craftdesk.craftcore.sig(item)
            tried = dict(h, kind='try', dear=None, white=False, why=self.RISE)
            if (slot, 'число') in st:
                p = 0.3 if slot == 'ring1' else 0.4
                return dict(tried, p=p, path={'p': p, 'cheap': True, 'luck': 1.0, 'first': first})
            told = (slot, 'слово') in st
            desk.path_due[(slot, key, sig)] = {'slot': slot, 'key': key, 'item': item, 'bar': None, 'over': None if told else 0.0,
                                               'fail': desk.fail_of(slot, key, sig)}
            return dict(tried, p=None, wait=True, path={'p': None, 'cheap': True, 'luck': 1.0, 'first': first}) if told else dict(h, wait=True)

        def chance(core, slot, key, item, bar, tick=None, over=None):
            if over is None or slot not in words:
                while not go.is_set():
                    if tick():
                        return None
                    time.sleep(0.005)
                st.append((slot, 'число'))
            else:
                st.append((slot, 'слово'))
            return {'p': None if st[-1][1] == 'слово' else 0.3}
        return rung, chance, go

    def test_the_word_comes_first_and_the_number_after_it(self):
        """Слово известно раньше числа: сначала слова обоих колец, потом числа; окно и строка говорят «ПОПРОБОВАТЬ» со знаком счёта, а число
        встаёт на его место — слово, причина и строка те же. «Верстак» ждёт целого ответа."""
        from unittest import mock
        import craftdesk
        import craftpath
        app, st = self.crafted(), []
        rung, chance, go = self.early(st, ('ring1', 'ring2'))
        with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', chance):
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            self.assertTrue(self.look(app)[0]['pending'])
            self.until(lambda: not self.look(app)[0].get('pending'))
            cp, t = self.look(app)
            a = cp['answer']
            self.assertEqual(sorted(st), [('ring1', 'слово'), ('ring2', 'слово')])
            self.assertEqual((a['kind'], str(a['why']), a['counting'], a['odds'], a['oddsText']), ('try', self.PATH2, True, None, None))
            self.assertTrue(all(r['answer']['kind'] == 'try' and r['answer']['counting'] and r['answer']['step']['tools'] for r in cp['rows']))
            self.assertTrue(t['pending'])
            go.set()
            self.until(lambda: not (self.look(app)[0].get('answer') or {}).get('counting') and len(st) == 4)
            done, t = self.look(app)
        b = done['answer']
        self.assertEqual((b['kind'], b['why'], b['row'], b.get('counting'), str(b['oddsText'])), (a['kind'], a['why'], a['row'], None, '30%' if 'ring1' in a['row'] else '40%'))
        self.assertFalse(t.get('pending'))

    def test_a_failed_number_leaves_the_word(self):
        """Счёт числа упал уже после слова: окно остаётся при «ПОПРОБОВАТЬ» — без знака счёта и числа, слово на «ПРОДАТЬ» не меняется;
        счёт второй раз не ставится. Рядом вещь «на потом» — неизвестное число не мешает ответу."""
        from unittest import mock
        import craftdesk
        import craftpath
        app, said, asked = self.crafted(), set(), []

        def chance(core, slot, key, item, bar, tick=None, over=None):
            asked.append((slot, over is None))
            if over is None:
                raise ValueError('проба')
            said.add(slot)
            return {'p': None}

        def early(core, slot, *_a):
            first = {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'lvl': 0, 'cheap': True}
            return {'p': None, 'cheap': True, 'luck': 3.0, 'first': first} if slot in said else None
        with mock.patch.object(craftdesk.Desk, 'path_gate', lambda d, slot, key, item: d.worn[key]['item']), \
                mock.patch.object(craftpath, 'known', lambda *_a: None), mock.patch.object(craftpath, 'early', early), \
                mock.patch.object(craftdesk.Desk, 'white_path', lambda *_a: None), mock.patch.object(craftpath, 'chance', chance):
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            self.look(app)
            self.until(lambda: not self.look(app)[0].get('pending') and len(app._path_failed) == 2)
            for _ in range(3):
                cp, t = self.look(app)
        a = cp['answer']
        self.assertEqual((a['kind'], str(a['why']), a.get('counting'), a['odds'], a['oddsText']), ('try', self.PATH2, None, None, None))
        self.assertTrue(all(r['answer']['kind'] == 'try' and not r['answer'].get('counting') and r['answer']['step']['tools'] for r in cp['rows']))
        self.assertFalse(t.get('pending'))
        # у каждого кольца: слово, потом число (белая база его места здесь не проще)
        self.assertEqual(sorted(asked), [(s, x) for s in ('ring1', 'ring2') for x in (False, True)])
        later = {'row': 'b', 'answer': {'kind': 'keep', 'why': 'x', 'by': 'y', 'ripe': 85}}
        got = [app._answer_window({'rows': [dict(cp['rows'][0], row='a', answer=dict(cp['rows'][0]['answer'], odds=p)), later], 'pick': 'b'}, None, None, item={})['kind']
               for p in (None, 0.01, 0.5)]
        self.assertEqual(got, ['try', 'keep', 'try'])

    def test_the_window_waits_while_one_place_has_no_word(self):
        """У одного кольца слово уже есть, у другого его скажет только полный счёт — окно ждёт обоих: «СЧИТАЮ»."""
        from unittest import mock
        import craftdesk
        import craftpath
        app, st = self.crafted(), []
        rung, chance, go = self.early(st, ('ring1',))
        with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', chance):
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            self.look(app)
            self.until(lambda: st)
            cp = self.look(app)[0]
            self.assertEqual((st, cp['pending'], cp['answer']), ([('ring1', 'слово')], True, None))
            go.set()
            self.until(lambda: not self.look(app)[0].get('pending') and not self.look(app)[0]['answer'].get('counting'))
        self.assertEqual(sorted(st), [('ring1', 'слово'), ('ring1', 'число'), ('ring2', 'число')])

    def test_a_new_copy_stops_the_count_and_does_not_wait(self):
        """Новая копия во время счёта пути: лёгкий шаг — сразу (замок свободен: поток пути берёт его только в tick), прежний
        счёт прекращается на ближайшем tick, его ответ в память не идёт."""
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, rung, chance = self.stub(rounds=4000)
        with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', chance):
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            with app.cond:
                app.view_json('ru')
            self.until(lambda: st['calls'])
            times = []
            for n, text in enumerate((RING_MANA, RING_GOOD, RING_MANA)):
                t0 = time.perf_counter()
                with app.cond:
                    self.assertTrue(app.take_copy(text, ts=40.0 + n))
                    self.assertIsNotNone(app.view_light('ru'))
                times.append(time.perf_counter() - t0)
            self.until(lambda: st['stopped'] >= 1)
        # заминки занятой машины — не ошибка: хватит одного мгновенного шага из трёх; ждал бы шаг счёта — медленны были бы все
        self.assertLess(min(times), 0.05, times)
        self.assertEqual(st['ready'], set())          # прекращённый счёт ответа не кладёт

    def found(self, app, text):
        """Найденный предмет из текста копии — как его разбирает программа (itemcopy.parse, identify)."""
        item = itemcopy.parse(text)
        itemcopy.identify(app.catalog, item)
        return item

    def test_a_job_without_a_copy_publishes_nothing(self):
        """Задание пути без копии (место для прогрева): считается тем же потоком, ответ — в памяти модуля, окнам ничего не
        публикуется (версия состояния та же)."""
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, rung, chance = self.stub()
        item = self.found(app, self.RING_BAD2)
        with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', chance):
            with app.cond:
                d = app.desk_for('ru')
                key = d.keys['ring1']
                v0 = app.version
                app.path_prefetch('ru', 'ring1', key, item, d.worn[key]['item'])
            self.until(lambda: st['ready'])
            self.until(lambda: app._path_running is None)
        self.assertEqual(st['ready'], {('ring1', key, craftdesk.craftcore.sig(item))})
        self.assertEqual(app.version, v0)

    def test_a_job_without_a_copy_yields_to_a_copy(self):
        """Задание без копии уступает заданию с копией: прекращается на ближайшем tick, копия считается первой, потом
        задание без копии встаёт в очередь заново и досчитывается."""
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, rung, chance = self.stub()
        item = self.found(app, self.RING_BAD2)
        slow = craftdesk.craftcore.sig(item)

        def first_long(core, slot, key, it, bar, tick=None):
            # первый счёт задания без копии идёт, пока tick его не прекратит
            if craftdesk.craftcore.sig(it) == slow and not st.get('yielded'):
                while not (tick is not None and tick()):
                    sum(i * i for i in range(2000))
                st['stopped'] += 1
                st['yielded'] = True
                return None
            return chance(core, slot, key, it, bar, tick)
        with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', first_long):
            with app.cond:
                d = app.desk_for('ru')
                key = d.keys['ring1']
                app.path_prefetch('ru', 'ring1', key, item, d.worn[key]['item'])
            self.until(lambda: app._path_running is not None)
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            self.assertTrue(self.look(app)[0]['pending'])
            self.until(lambda: not self.look(app)[0].get('pending'))
            self.until(lambda: len(st['ready']) == 3)
        bg = craftdesk.craftcore.sig(item)
        self.assertGreaterEqual(st['stopped'], 1)
        self.assertEqual(st['order'][-1], ('ring1', bg))         # без копии — последним
        self.assertNotIn(bg, [s for _sl, s in st['order'][:-1]])

    def test_a_failed_count_leaves_no_wait_and_the_worker_lives(self):
        """Счёт упал: отметка «пути нет» — слово без ступени (не «СЧИТАЮ»), строка в журнал программы (слот и класс
        ошибки, без текста предмета); поток пути жив — следующая копия считается."""
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, rung, chance = self.stub(fails=2)
        said = []
        with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', chance), \
                mock.patch.object(server.i18n, 'say', lambda msg, **k: said.append(str(msg))):
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            self.assertTrue(self.look(app)[0]['pending'])
            self.until(lambda: not self.look(app)[0].get('pending'))
            cp, _t = self.look(app)
            self.assertEqual((cp['answer']['kind'], str(cp['answer']['why'])),
                             ('sell', 'почти так же: \u22122%'))
            self.assertTrue(any('path: not counted' in s and 'ValueError' in s for s in said), said)
            self.assertFalse(any('Кольцо' in s for s in said), said)
            self.assertTrue(app.take_copy(self.RING_BAD2, ts=40.0))
            self.assertTrue(self.look(app)[0]['pending'])
            self.until(lambda: not self.look(app)[0].get('pending'))
            cp, _t = self.look(app)
        self.assertEqual((cp['answer']['kind'], str(cp['answer']['why'])), ('try', self.PATH2))

    @staticmethod
    def gated(st):
        """Заглушка счёта пути, что идёт, пока тест не откроет ворота (gate), зовя tick между «путями»; открыты — ответ
        готов (st['ready'], как у stub)."""
        import threading

        import craftdesk
        gate = threading.Event()

        def chance(core, slot, key, item, bar, tick=None):
            st['calls'].append(slot)
            while True:
                if tick is not None and tick():
                    st['stopped'] += 1
                    return None
                if gate.is_set():
                    break
                time.sleep(0.002)
            st['ready'].add((slot, key, craftdesk.craftcore.sig(item)))
            return {'p': 0.3}
        return gate, chance

    def logged(self, app, text):
        """Строка лога игры — как её читает программа (poll_log и толчок окнам)."""
        with open(self.log, 'a', encoding='utf-8') as f:
            f.write(text)
        with app.cond:
            self.assertTrue(app.poll_log())
            app._bump()

    def test_a_log_line_that_keeps_the_signature_does_not_stop_the_count(self):
        """Живость счёта — по подписи памяти (Desk.memo_sig, от неё же память модуля пути): строка лога, что подписи не
        меняет (зона того же уровня), счёт не прерывает и не повторяет, «СЧИТАЮ» не остаётся — слово приходит целиком."""
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, rung, _chance = self.stub()
        gate, chance = self.gated(st)
        with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', chance):
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            self.assertTrue(self.look(app)[0]['pending'])
            self.until(lambda: st['calls'])
            with app.cond:
                v0, s0 = app.state_version, app.desk_for('ru').memo_sig()
            self.logged(app, area('20:30:00', 2, 'G1_2', 'Клирфелл'))
            cp, _t = self.look(app)
            with app.cond:
                self.assertGreater(app.state_version, v0)
                self.assertEqual(app.desk_for('ru').memo_sig(), s0)
            self.assertTrue(cp['pending'])
            gate.set()
            self.until(lambda: not self.look(app)[0].get('pending'))
            cp, _t = self.look(app)
        self.assertEqual(st['stopped'], 0)
        self.assertEqual(sorted(st['calls']), ['ring1', 'ring2'])        # каждое кольцо — один счёт
        self.assertEqual((cp['answer']['kind'], str(cp['answer']['why'])), ('try', self.PATH2))

    def test_a_log_line_that_changes_the_signature_counts_again(self):
        """Строка лога, что подпись меняет (новый уровень героя), прерывает счёт (ответ в память не идёт); окно нового
        состояния ставит его заново — слово приходит, «СЧИТАЮ» не остаётся."""
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, rung, _chance = self.stub()
        gate, chance = self.gated(st)
        with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', chance):
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            self.assertTrue(self.look(app)[0]['pending'])
            self.until(lambda: st['calls'])
            with app.cond:
                s0 = app.desk_for('ru').memo_sig()
            self.logged(app, ln('20:31:00', ': Proba (Колдунья) достигает 3 уровня'))
            cp, _t = self.look(app)
            with app.cond:
                self.assertNotEqual(app.desk_for('ru').memo_sig(), s0)
            self.assertTrue(cp['pending'])
            self.until(lambda: st['stopped'] >= 1)
            self.assertEqual(st['ready'], set())                    # прерванный счёт ответа не кладёт
            gate.set()
            self.until(lambda: not self.look(app)[0].get('pending'))
            cp, _t = self.look(app)
        self.assertGreaterEqual(len(st['calls']), 3)                 # прерванное кольцо — заново
        self.assertEqual((cp['answer']['kind'], str(cp['answer']['why'])), ('try', self.PATH2))



class WarmTest(unittest.TestCase):
    """Задание 47: прогрев строк «под крафт» — новой подписью памяти (view), заданием потоку пути без копии, по слотам;
    готов слот — толчок только «Крафту» (craft_version), окна «Игры» не пересчитываются; копия считается первой; новая
    подпись посреди прогрева — прежний счёт прекращается, строка считается заново; сбой — строки нет, строка в журнал.
    Надетым некуда расти — заглушка room_of; слово без пути белого — «продать»; модуль пути — заглушки known / chance."""

    SELL = {'kind': 'sell', 'why': None, 'p': None, 'cheap': None, 'white': False, 'by': None,
            'got': {'keep': False, 'weak': None, 'steps': [], 'room': None}}
    FIRST = {'act': 'transmute', 'tool': ['Orb of Transmutation'], 'lvl': 0, 'cheap': True}
    RISE, PATH1, PATH2 = PathHookServerTest.RISE, PathHookServerTest.PATH1, PathHookServerTest.PATH2
    setUp, tearDown = CompareWordTest.setUp, CompareWordTest.tearDown
    start, worn, rings = CompareWordTest.start, CompareWordTest.worn, CompareWordTest.rings
    crafted, until, logged = PathHookServerTest.crafted, PathHookServerTest.until, PathHookServerTest.logged

    def stubs(self, block=None, fails=()):
        """Заглушки: block(slot) — первый счёт слота идёт, пока tick его не прекратит (или тест не отпустит его:
        st['release']); fails — у каких слотов первый счёт падает; условиям 2–3 пути любой предмет отвечает «да» (path_gate) —
        у копии есть счёт. -> (st, список заплаток)."""
        import threading
        from unittest import mock
        import craftdesk
        import craftpath
        st = {'ready': {}, 'calls': [], 'stopped': 0, 'fails': set(fails), 'held': set(), 'release': threading.Event()}

        def known(core, slot, key, item, bar):
            got = st['ready'].get((slot, key, craftdesk.craftcore.sig(item)))
            return dict(got) if got else None

        def chance(core, slot, key, item, bar, tick=None, over=None):
            sig = craftdesk.craftcore.sig(item)
            st['calls'].append((slot, sig))
            if block is not None and block(slot) and slot not in st['held']:
                st['held'].add(slot)
                while not st['release'].is_set():
                    if tick is not None and tick():
                        st['stopped'] += 1
                        return None
                    time.sleep(0.002)
            if tick is not None and tick():
                st['stopped'] += 1
                return None
            if slot in st['fails']:
                st['fails'].discard(slot)
                raise ValueError('boom')
            st['ready'][(slot, key, sig)] = {'p': 0.25, 'cheap': True, 'luck': 2.0, 'first': self.FIRST}
            return {'p': 0.25}
        sell = self.SELL
        return st, [mock.patch.object(craftpath, 'known', known, create=True),
                    mock.patch.object(craftpath, 'chance', chance),
                    mock.patch.object(craftdesk.Desk, 'room_of', lambda self_, s, k, it: (0, (0, 0))),
                    mock.patch.object(craftdesk.Desk, 'path_gate',
                                      lambda self_, s, k, it: (self_.worn.get(k) or {}).get('item')),
                    mock.patch.object(craftdesk.Desk, 'plain_word',
                                      lambda self_, slot, key, item, light=False: dict(sell, slot=slot, key=key))]

    @staticmethod
    def started(patches):
        for p in patches:
            p.start()

    def idle(self, app):
        self.until(lambda: app._path_running is None and not app._path_jobs)

    @staticmethod
    def craft_row(app, slot):
        with app.cond:
            v = app.view('ru', bosses=False)
            out = app.craft_view('ru', v)
        return next(r for g in out['slots'].values() for r in g if r['slot'] == slot)

    def test_the_warm_up_counts_the_line_and_pushes_only_the_craft_page(self):
        """Новая подпись памяти — прогрев: слоты, чьей белой базе ступень пути возможна (кольцо 1 — «лучше надетого
        сейчас не найти», кольцо 2 — с шансом), считаются в фоне по одному разу; готов слот — {base, icon, odds, p, first,
        firstIcons, later — серая строка задания 48} и толчок «Крафту» (craft_version), версия «Игры» та же; слот без
        надетого (оружие) — без строки."""
        app = self.crafted()
        self.worn(app, 'ring1', ring_item('Кольцо Ё', ('Префикс "Крепкий" (Уровень: 1) — Здоровье', '+90(85-99) к максимуму здоровья'), *[(head, '+45(41-45)% к сопротивлению ' + what) for head, what in (
            (FIRE[0], 'огню'), (COLD[0], 'холоду'), ('Суффикс "грома" (Уровень: 1) — Стихийный, Молния, Сопротивление', 'молнии'))]), 25.0)
        st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        with app.cond:
            v0, c0 = app.version, app.craft_version
            app.warm = True
            app.view('ru', bosses=False)
        self.until(lambda: app.craft_version >= c0 + 2)
        self.idle(app)
        self.assertEqual(sorted(s for s, _sig in st['calls']), ['ring1', 'ring2'])
        self.assertEqual((app.version, app.craft_version), (v0, c0 + 2))
        for slot in ('ring1', 'ring2'):
            craft = self.craft_row(app, slot)['find']['craft']
            self.assertEqual(sorted(craft), ['base', 'first', 'firstIcons', 'icon', 'later', 'odds', 'p'])
            self.assertEqual(craft['p'], 0.25)
        self.assertEqual(self.craft_row(app, 'ring1')['find']['state'], 'nothing')
        self.assertNotIn('craft', self.craft_row(app, 'weapon')['find'] or {})
        warm = list(st['calls'])
        with app.cond:
            sig = app.desk_for('ru').memo_sig()
            self.assertEqual(list(app._warm), [(sig, 'ru')])
            app.view('ru', bosses=False)                       # та же подпись — второго прогрева нет
        self.idle(app)
        for c in warm:
            self.assertEqual(st['calls'].count(c), 1)          # (предмет на «Верстаке» считается своим заданием)

    def test_the_white_base_of_every_place_is_counted_beforehand(self):
        """Прогрев считает и белую базу каждого места, где что-то надето, — синими сферами и всем крафтом: с ней окно сравнивает синюю и жёлтую
        находку, и ответ окна этого счёта уже не ждёт."""
        import threading
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        _st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        asked, real = set(), craftdesk.Desk.white_word

        def white_word(desk, slot, key, sure=False):
            if threading.current_thread() is app._path_thread:
                asked.add(slot)
            return real(desk, slot, key, sure)
        with mock.patch.object(craftdesk.Desk, 'white_word', white_word):
            with app.cond:
                app.warm = True
                app.view('ru', bosses=False)
                worn = {slot for slot, key in app.desk_for('ru').keys.items() if (app.desk_for('ru').worn.get(key) or {}).get('item')}
            self.until(lambda: asked >= worn)
            self.idle(app)
        self.assertTrue(worn)
        with app.cond:
            d = app.desk_for('ru')
            for slot in worn:
                self.assertIsNotNone(craftpath.known(*d.white_ask(slot, d.keys[slot])), slot)

    def test_the_question_about_the_white_base_ends_early(self):
        """Сначала — больше ли её шанс порога; меньше — числа не считают, больше — считают: окно назовёт его в причине."""
        from unittest import mock
        import craftpath
        app = self.crafted()
        _st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        self.words(lambda slot: 0.01)
        over, asked, more = [], [], {'ring1'}

        def chance(core, slot, key, item, bar, tick=None, over=None):
            asked.append((slot, over))
            return {'p': None}
        told = lambda *a: any(s == a[1] for s, _x in asked)         # noqa: E731
        with mock.patch.object(craftpath, 'chance', chance), mock.patch.object(craftpath, 'known', lambda *_a: None), \
                mock.patch.object(craftpath, 'low', lambda *a: told(*a) and a[1] not in more), \
                mock.patch.object(craftpath, 'early', lambda *a: {'p': None} if told(*a) and a[1] in more else None):
            with app.cond:
                app.view('ru', bosses=False)
                desk = app.desk_for('ru')
                over = desk.enough(0.2)
            app._warm_white({'at': None, 'lang': 'ru', 'fail': (app._path_sig('ru'), None, None, None), 'state': app.state_version}, desk, True, craftpath)
        self.assertEqual(sorted(asked, key=str), sorted([('ring1', over), ('ring1', None), ('ring2', over)], key=str))

    def words(self, word):
        """Слово без пути — word(слот) -> шанс «попробовать» или None («продать»)."""
        from unittest import mock
        import craftdesk

        def plain(self_, slot, key, item, light=False):
            p = word(slot)
            return dict(self.SELL, slot=slot, key=key, **({'kind': 'try', 'p': p, 'white': True} if p else {}))
        p = mock.patch.object(craftdesk.Desk, 'plain_word', plain)
        p.start()
        self.addCleanup(p.stop)

    def test_the_words_come_first_and_in_one_push(self):
        """Сначала — слова окна о белых базах всех слотов, одним толчком: строка, которой счёт пути не нужен (кольцо 2),
        готова, пока путь соседней ещё считается. Сборщик мусора на это время выключен, как у счёта пути, и потом включён."""
        import gc
        app = self.crafted()
        st, patches = self.stubs(block=lambda slot: True)
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        on = []
        self.words(lambda slot: on.append(gc.isenabled()) or (0.64 if slot == 'ring2' else None))
        with app.cond:
            c0 = app.craft_version
            app.warm = True
            app.view('ru', bosses=False)
        self.until(lambda: st['calls'])
        self.assertEqual((app.craft_version, [s for s, _sig in st['calls']]), (c0 + 1, ['ring1']))
        # кольцо 1 — первым: страница «Крафт» ставит в очередь и счёт «Верстака», прогрев ему уступает, а второй его счёт
        # заглушка уже не держит — на занятой машине он кончился бы раньше, чем тест взглянет
        self.assertTrue(self.craft_row(app, 'ring1')['find']['craft']['pending'])
        self.assertEqual(self.craft_row(app, 'ring2')['find']['craft']['p'], 0.64)
        st['release'].set()
        self.until(lambda: 'p' in self.craft_row(app, 'ring1')['find']['craft'])
        self.idle(app)
        self.assertEqual(self.craft_row(app, 'ring1')['find']['craft']['p'], 0.25)
        self.assertEqual((set(on[:2]), gc.isenabled()), ({False}, True))

    def test_all_the_words_are_one_push(self):
        """Слова двух слотов — один толчок «Крафту»: список растёт один раз, а не по строке."""
        app = self.crafted()
        _st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        self.words({'ring1': 0.4, 'ring2': 0.64}.get)
        with app.cond:
            c0 = app.craft_version
            app.warm = True
            app.view('ru', bosses=False)
        self.until(lambda: app.craft_version > c0)
        self.idle(app)
        self.assertEqual(app.craft_version, c0 + 1)
        self.assertEqual([self.craft_row(app, s)['find']['craft']['p'] for s in ('ring1', 'ring2')], [0.4, 0.64])

    def test_the_words_keep_the_memory_bound(self):
        """Памяти Desk счёта, что растут со словами слотов (паспорта предметов, итоги героя), — в пределах счёта пути
        (craftpath.trim): слов стало больше, а пик памяти — прежний."""
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        had = []

        def plain(self_, slot, key, item, light=False):
            for name in craftpath.DESK_MEMO:
                if isinstance(getattr(self_, name, None), dict):
                    getattr(self_, name).update((('проба', slot, n), n) for n in range(40))
            had.append(min(len(self_._htot), len(self_._pp)))
            return dict(self.SELL, slot=slot, key=key)
        with mock.patch.object(craftdesk.Desk, 'plain_word', plain), mock.patch.object(craftpath, 'HTOT_MAX', 50):
            with app.cond:
                app.warm = True
                app.view('ru', bosses=False)
            self.until(lambda: len(st['calls']) >= 2)
            self.idle(app)
        self.assertGreater(max(had), 50)
        for name in ('_pp', '_bare', '_htot', '_six'):
            self.assertLessEqual(len(getattr(app._path_desk[2], name)), 50, name)

    def test_the_warm_up_waits_for_the_page_and_takes_its_search(self):
        """Страница «Крафт» считает «Нужды» и «Слоты» — прогрев ждёт её и берёт готовый «Поиск»: в потоке пути он не
        считается ни разу."""
        import threading
        from unittest import mock
        import craftdesk
        app = self.crafted()
        st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        who, real, needs = [], craftdesk.Desk._find, craftdesk.Desk.needs

        def find(self_, slot, row):
            who.append(threading.current_thread().name)
            return real(self_, slot, row)

        def slow(self_):
            time.sleep(0.5)                         # страница считает долго: прогрев успел бы начать сам
            return needs(self_)
        with mock.patch.object(craftdesk.Desk, '_find', find), mock.patch.object(craftdesk.Desk, 'needs', slow):
            app.warm = True             # новый уровень — новая подпись: «Поиска» этого состояния ещё ни у кого нет
            self.logged(app, ln('20:31:00', ': Proba (Колдунья) достигает 3 уровня'))
            app.craft_json('ru')
            self.until(lambda: len(st['calls']) >= 2)
            self.idle(app)
        self.assertTrue(who)
        self.assertNotIn('path', who)
        self.assertEqual(app._craft_counts, 0)
        self.assertEqual([self.craft_row(app, s)['find']['craft']['p'] for s in ('ring1', 'ring2')], [0.25, 0.25])

    def tidied(self, app, st):
        """Заглушка уборки прогрева (craftpath.debt, tidy): долг есть всегда; tidy пишет, сколько толчков «Крафту» и счётов
        пути уже было, под замком ли она и прошла ли тишина после копии (PATH_QUIET)."""
        from unittest import mock
        import craftpath
        runs, c0 = [], app.craft_version

        def tidy():
            runs.append({'pushes': app.craft_version - c0, 'paths': len(st['calls']), 'locked': app.cond._is_owned(),
                         'quiet': time.monotonic() - app._copy_mono >= server.PATH_QUIET})
        for p in (mock.patch.object(craftpath, 'debt', lambda: True), mock.patch.object(craftpath, 'tidy', tidy)):
            p.start()
            self.addCleanup(p.stop)
        return runs

    def test_the_warm_up_tidies_up_after_the_words_and_after_the_paths(self):
        """Долг уборки мусора прогрев отдаёт сам: слова уже у страницы, пути ещё не начаты — первая уборка, все пути
        посчитаны — вторая; обе — под замком (ответ окна не прервут). Иначе её ждал бы приём следующего уровня героя."""
        app = self.crafted()
        st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        self.words(lambda slot: 0.64 if slot == 'ring2' else None)
        runs = self.tidied(app, st)
        with app.cond:
            app.warm = True
            app.view('ru', bosses=False)
        self.until(lambda: len(runs) == 2)
        self.idle(app)
        # путей два: строке нужен один, у кольца 2 — только белая база для сравнения с находками (_warm_white): толчка у неё нет
        self.assertEqual([(x['pushes'], x['paths'], x['locked']) for x in runs], [(1, 0, True), (2, 2, True)])
        self.assertEqual(self.craft_row(app, 'ring1')['find']['craft']['p'], 0.25)

    def test_the_tidying_waits_until_nobody_asks(self):
        """Прогрев ждёт тишины, чтобы убрать, а игрок копирует вещь: поток — копии, уборка — после неё, когда PATH_QUIET
        секунд никто ничего не просил."""
        from unittest import mock
        app = self.crafted()
        st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        self.words(lambda slot: 0.64 if slot == 'ring2' else None)
        runs, waits, tidy = self.tidied(app, st), [], app._warm_tidy
        with mock.patch.object(app, '_warm_tidy', lambda *a: waits.append(1) or tidy(*a)):
            with mock.patch.object(server, 'WARM_CALM', 1e9):
                with app.cond:
                    app.warm = True
                    app.view('ru', bosses=False)
                self.until(lambda: waits)
                self.assertEqual(st['calls'], [])
                self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
                with app.cond:
                    app.view_json('ru')
                self.until(lambda: st['calls'] and len(waits) > 1)      # копия посчитана, прогрев снова ждёт
                self.assertEqual(runs, [])
            with mock.patch.object(server, 'WARM_CALM', 0.0):
                self.until(lambda: runs)
                self.idle(app)
        self.assertEqual({(x['locked'], x['quiet']) for x in runs}, {(True, True)})

    def test_the_old_state_gives_its_memory_back_before_new_words(self):
        """Герой взял уровень: памяти прежних Desk — счёта и окон — прогрев отпускает до первого нового слова, частями. Между
        частями общий замок свободен, а поток — у копии, что пришла: сначала её путь, остальное — после него."""
        import threading
        from unittest import mock
        import craftpath
        app = self.crafted()
        st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        with app.cond:
            app.warm = True
            app.view('ru', bosses=False)
            app.desk_for('ru')
        self.until(lambda: len(st['calls']) == 2)
        self.idle(app)
        old = [app._path_desk[2], app._desks['ru'][1]]
        both = [(d._pp, d.core._tot) for d in old]
        for m in both[0] + both[1]:
            m.update((n, n) for n in range(500))

        def mem():
            return [len(pp) + len(tot) for pp, tot in both]
        full, at_word, at_path, free = mem(), [], [], []
        held, go, tick, chance = threading.Event(), threading.Event(), app._warm_tick, craftpath.chance

        def first(job):
            if not held.is_set():               # первая пауза отпускания: здесь приходит копия
                held.set()
                free.append(go.wait(20))
            tick(job)

        def path(*a, **kw):
            at_path.append(sum(mem()))
            return chance(*a, **kw)
        self.words(lambda slot: at_word.append(mem()) if threading.current_thread().name == 'path' else None)
        with mock.patch.object(app, '_warm_tick', first), mock.patch.object(craftpath, 'DRAIN', 0.0), \
                mock.patch.object(server, 'REST', 0.0), mock.patch.object(craftpath, 'chance', path):
            self.logged(app, ln('20:31:00', ': Proba (Колдунья) достигает 3 уровня'))
            with app.cond:
                app.view('ru', bosses=False)
            self.until(held.is_set)
            self.assertTrue(0 < sum(mem()) < sum(full))
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            with app.cond:
                app.view_json('ru')
            go.set()
            self.until(lambda: at_word)
            self.idle(app)
        self.assertEqual((free, app._spent, mem()), ([True], [], [0, 0]))
        self.assertGreater(at_path[0], 0)                       # путь копии посчитан, пока прежняя память ещё есть
        self.assertEqual(at_word[0], [0, 0])                    # а слова ждали, пока она уйдёт

    def test_a_place_leaves_nothing_for_the_next_one(self):
        """Прогрев идёт по местам, и каждое спрашивает о своих предметах: память счёта уходит за каждым, а не копится до конца — она и решала, сколько
        программа займёт за вечер. А нет больше заданий — уходит и то, что оставили пути вещей, когда этого больше HOLD записей."""
        from unittest import mock
        app = self.crafted()
        _st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        seen, slot = [], app._warm_slot
        kept = lambda d: len(d._pp) + len(d.core._tot)          # noqa: E731

        def place(job, desk, *a):
            seen.append(kept(desk))
            got = slot(job, desk, *a)
            for m in (desk._pp, desk.core._tot):
                m.update((n, n) for n in range(500))
            return got
        with mock.patch.object(app, '_warm_slot', place):
            with app.cond:
                app.warm = True
                app.view('ru', bosses=False)
            self.until(lambda: len(seen) > 3)
            self.idle(app)
        self.assertEqual(set(seen), {0})
        desk = app._path_desk[2]
        with mock.patch.object(server, 'HOLD', 450):
            for many, left in ((400, 400), (500, 0)):
                desk._pp.update((n, n) for n in range(many))
                with app._path_cv:
                    app._full = True                # разбудить
                    app._path_cv.notify()
                self.until(lambda: not app._full and kept(desk) == left)
                time.sleep(0.05)
                self.assertEqual(kept(desk), left)

    def test_a_desk_that_is_not_needed_goes_at_once(self):
        """Desk, который уже не нужен, уходит сразу — памяти и он сам с ядрами и копиями: друг друга они держали бы до уборки по всей памяти, а её
        ждать часами. Не нужны: Desk прежнего состояния, и когда герой тот же (строка лога, прогрева нет); Desk страницы «Крафт», которого она не
        досчитала — посреди счёта состояние сменилось; Desk, собранный ради подписи памяти (_path_sig)."""
        import gc
        import weakref
        from unittest import mock
        import craftdesk
        app = self.crafted()
        _st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        born, pages, init, needs = [], [], craftdesk.Desk.__init__, craftdesk.Desk.needs

        def birth(self_, *a, **kw):
            born.append(weakref.ref(self_))
            init(self_, *a, **kw)

        def late(self_):
            got = needs(self_)
            if not pages:
                pages.append(1)
                with app.cond:
                    app._bump()
            return got

        def extra():
            """Сколько живо сверх нынешних — окон и счёта пути."""
            with app.cond:
                now = [x[1] for x in app._desks.values()] + ([app._path_desk[2]] if app._path_desk else [])
                return sum(1 for r in born if r() is not None and not any(r() is d for d in now))
        if gc.isenabled():
            gc.disable()
            self.addCleanup(gc.enable)
        with mock.patch.object(craftdesk.Desk, '__init__', birth):
            with app.cond:
                app.warm = True
                app.view('ru', bosses=False)
                app.desk_for('ru')
            self.idle(app)
            self.until(lambda: not extra())
            with app.cond:
                app._bump()
                app.view('ru', bosses=False)
                app.desk_for('ru')
            self.until(lambda: not extra())
            with mock.patch.object(craftdesk.Desk, 'needs', late):
                app.craft_json('ru')
            self.until(lambda: not extra())
            with app.cond:
                n = len(born)
                app._bump()
                app.view('ru', bosses=False)                # окна не спрашивали, а подпись прогреву нужна
                self.assertEqual(len(born), n + 1)
            self.until(lambda: not extra())
        self.assertGreater(len(born), 4)
        self.assertEqual(app._spent, [])

    def test_the_excess_of_the_window_goes_between_the_jobs(self):
        """Память ответов окна больше предела (gctune.LIMIT): нажатие её не убирает — это дело потока пути, перед его заданием. Частями: между
        ними общий замок свободен."""
        from unittest import mock
        import gctune
        app = self.crafted()
        _st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        with app.cond:
            app.warm = True
            app.view('ru', bosses=False)
            app.desk_for('ru')
        self.idle(app)
        with mock.patch.object(gctune, 'LIMIT', 2000), mock.patch.object(gctune, 'PART', 0.0), mock.patch.object(server, 'PATH_QUIET', 0.05):
            with app.cond:
                pp = app._desks['ru'][1]._pp
                pp.update((n, n) for n in range(2500))
                was = gctune.size(app)
                self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
                self.assertTrue(app._full)
                self.assertEqual(gctune.size(app), was)             # под нажатием — ничего
            self.until(lambda: not app._full)
            self.assertLessEqual(gctune.size(app), 2000)
            free = []

            def go_on():
                other = threading.Thread(target=lambda: free.append(app.cond.acquire(timeout=1) and not app.cond.release()))
                other.start()
                other.join()
            with app.cond:
                pp.update((n, n) for n in range(2500))
            self.assertTrue(gctune.shed(app, pause=app._between(go_on)))
        self.assertGreater(len(free), 5)
        self.assertEqual(set(free), {True})

    def test_a_waiting_job_does_not_stop_the_cleaning(self):
        """Вопросы подряд пауз не оставляют: Desk прошлых состояний поток пути отпускает и тогда, когда задание уже ждёт, — не дольше REST секунд за
        раз, остальное — перед следующим. Иначе их очередь переполнялась, и старшие ждали уборки по всей памяти."""
        from unittest import mock
        import craftpath
        app = self.crafted()
        with app.cond:
            app.view('ru', bosses=False)
            old = app.desk_for('ru')
            app._bump()
            app.view('ru', bosses=False)
            self.assertIsNot(app.desk_for('ru'), old)
        self.assertTrue(any(d is old for d in app._spent))
        tot = old.core._tot
        tot.update((n, n) for n in range(5000))
        many, job = len(tot), object()
        app._path_jobs[job] = {}
        with mock.patch.object(craftpath, 'DRAIN', 0.0):
            with mock.patch.object(server, 'REST', 0.0):
                app._path_rest()
            self.assertTrue(0 < len(tot) < many)
            with mock.patch.object(server, 'REST', 30.0):
                app._path_rest()
        self.assertEqual((app._spent, len(tot), list(app._path_jobs)), ([], 0, [job]))

    def test_a_drawn_state_leaves_nothing_behind(self):
        """Состояние «Игры» собрано и отдано — от самого счёта не остаётся ничего. Функции core.derive зовут друг друга, а счёт окна и строки рук
        (handrow.Rows) держали друг друга: до 01.01.2027 каждая перерисовка оставляла до полной уборки по мегабайту."""
        import gc
        import handrow
        import weakref
        from unittest import mock
        app, made = self.crafted(), []

        class Rows(handrow.Rows):
            def __init__(self_, *a, **kw):
                super().__init__(*a, **kw)
                made.append(weakref.ref(self_))
        gc.collect()
        on = gc.isenabled()
        gc.disable()
        try:
            with mock.patch.object(handrow, 'Rows', Rows):
                for n in range(3):
                    with app.cond:
                        app._bump(copy=bool(n))
                        app.view('ru', bosses=False)
            app._local_nodes({}, 'en')              # названия узлов языка страницы: её обход звал сам себя
            inner = {o.__qualname__ for o in gc.get_objects() if isinstance(o, types.FunctionType)
                     and o.__qualname__.startswith(('derive.<locals>.', 'App._local_nodes.<locals>.'))}
            rows = [r() is not None for r in made]
        finally:
            if on:
                gc.enable()
        self.assertEqual(inner, set())
        self.assertEqual(rows, [False, False, True])            # строки рук — у нынешнего состояния

    def test_a_long_word_gives_the_thread_to_a_copy(self):
        """Копия посреди долгого слова прогрева: поток пути он отдаёт сразу, слово потом считает заново; прерванное — не
        строка и не сбой."""
        import threading
        from unittest import mock
        import craftdesk
        app = self.crafted()
        st, patches = self.stubs()
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        tries, said = [], []

        def word(slot):
            if slot == 'ring2' and threading.current_thread().name == 'path':
                tries.append(len(st['calls']))
                while len(tries) == 1:
                    craftdesk._TICK.call()          # как перед каждым новым сравнением (Desk.odds)
                    time.sleep(0.002)
            return 0.64 if slot == 'ring2' else None
        self.words(word)
        with mock.patch.object(server.i18n, 'say', lambda msg, **k: said.append(str(msg))):
            with app.cond:
                app.warm = True
                app.view('ru', bosses=False)
            self.until(lambda: tries)
            self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
            with app.cond:
                app.view_json('ru')
            self.until(lambda: len(tries) == 2)
            self.idle(app)
        self.assertEqual(tries[0], 0)
        self.assertGreater(tries[1], 0)             # копия посчитана раньше, чем слово началось заново
        self.assertEqual(self.craft_row(app, 'ring2')['find']['craft']['p'], 0.64)
        self.assertFalse([x for x in said if 'path:' in x], said)

    def test_a_line_that_stood_keeps_its_place(self):
        """Герой взял уровень: строка, которой до слова не видно (craft_ahead), стоит на месте со знаком счёта, пока слово не
        готово; до первого счёта её не было вовсе. Не стало её в новом состоянии — уходит."""
        import threading
        from unittest import mock
        import craftdesk
        app = self.crafted()
        st, patches = self.stubs()
        patches.append(mock.patch.object(craftdesk.Desk, 'craft_ahead', lambda self_, slot: False))
        patches.append(mock.patch.object(craftdesk.Desk, 'path_gate', lambda *_a: None))
        self.started(patches)
        # path_gate подменён дважды (первый раз — в stubs): снятое вперёд, а не назад, оставило бы первую подмену следующим тестам
        self.addCleanup(lambda: [p.stop() for p in reversed(patches)])
        go, odds = threading.Event(), {'ring1': 0.4, 'ring2': 0.64}

        def word(slot):
            while threading.current_thread().name == 'path' and not go.is_set():
                craftdesk._TICK.call()
                time.sleep(0.002)
            return odds.get(slot)
        self.words(word)
        shown = lambda: {s: self.craft_row(app, s)['find'].get('craft') for s in ('ring1', 'ring2')}     # noqa: E731
        with app.cond:
            app.warm = True
            app.view('ru', bosses=False)
        self.assertEqual(shown(), {'ring1': None, 'ring2': None})
        go.set()
        self.until(lambda: all((x or {}).get('p') for x in shown().values()))
        self.idle(app)
        go.clear()
        del odds['ring1']
        self.logged(app, ln('20:31:00', ': Proba (Колдунья) достигает 3 уровня'))
        self.assertEqual([x['pending'] for x in shown().values()], [True, True])
        go.set()
        self.until(lambda: shown()['ring1'] is None)
        self.idle(app)
        self.assertEqual(shown()['ring2']['p'], 0.64)

    def test_the_line_shows_the_count_sign_until_the_warm_up_is_ready(self):
        """Пока прогрев слота не готов — знак счёта {base, icon, pending} (и серая строка задания 48 — later: от счёта
        она не зависит): «Крафт» под замком только читает."""
        app = self.crafted()
        st, patches = self.stubs(block=lambda slot: slot == 'ring2')
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        with app.cond:
            app.warm = True
            app.view('ru', bosses=False)
        self.until(lambda: st['calls'])
        craft = self.craft_row(app, 'ring2')['find']['craft']
        self.assertEqual((sorted(craft), craft['pending']), (['base', 'icon', 'later', 'pending'], True))
        st['release'].set()
        self.until(lambda: 'p' in self.craft_row(app, 'ring2')['find']['craft'])
        # К3(122): кольцо на «Верстаке» после «надеть» — craft_view ставит его задание, прогрев уступает ему один раз
        self.assertLessEqual(st['stopped'], 1)

    def test_a_copy_goes_first_and_the_warm_up_resumes(self):
        """Копия во время прогрева: прогрев уступает (tick), задание с копией считается первым, потом прогрев досчитывает
        слот; посчитанные слоты снова не считаются."""
        app = self.crafted()
        st, patches = self.stubs(block=lambda slot: slot == 'ring2')
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        with app.cond:
            app.warm = True
            app.view('ru', bosses=False)
        self.until(lambda: any(s == 'ring2' for s, _sig in st['calls']))
        white = next(sig for s, sig in st['calls'] if s == 'ring2')
        self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
        with app.cond:
            app.view_json('ru')
        self.until(lambda: st['calls'].count(('ring2', white)) == 2)
        self.idle(app)
        first_copy = next(i for i, (_s, sig) in enumerate(st['calls']) if sig != white)
        self.assertEqual(st['stopped'], 1)
        self.assertLess(first_copy, len(st['calls']) - 1)          # копия — раньше, чем прогрев досчитал
        self.assertEqual(st['calls'][-1], ('ring2', white))
        self.assertEqual(self.craft_row(app, 'ring2')['find']['craft']['p'], 0.25)

    def test_a_new_signature_counts_the_line_again(self):
        """Новая подпись памяти посреди прогрева (новый уровень героя): прежний счёт прекращается, его прогрев не
        возвращается в очередь; прогрев новой подписи считает строку заново."""
        app = self.crafted()
        st, patches = self.stubs(block=lambda slot: slot == 'ring2')
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        with app.cond:
            app.warm = True
            app.view('ru', bosses=False)
            s0 = app._path_sig('ru')
        self.until(lambda: any(s == 'ring2' for s, _sig in st['calls']))
        self.logged(app, ln('20:31:00', ': Proba (Колдунья) достигает 3 уровня'))
        with app.cond:
            app.view('ru', bosses=False)
            s1 = app._path_sig('ru')
        self.assertNotEqual(s0, s1)
        self.until(lambda: st['stopped'] == 1)
        self.until(lambda: (app._warm.get((s1, 'ru')) or {}).get('ring2'))
        self.idle(app)
        self.assertEqual(list(app._warm), [(s1, 'ru')])
        ring2 = [c for c in st['calls'] if c[0] == 'ring2']
        self.assertEqual(ring2, [ring2[0]] * 2)

    def test_a_state_that_comes_back_is_counted_to_the_end(self):
        """Состояние сменилось и вернулось, а прежнее задание прогрева другого не заметило: оно считает путь второго кольца
        или, всё посчитав, убирает за собой. Память строк заведена заново — задание встаёт в очередь снова, и посчитаны все
        строки: знак счёта ни у одной не остаётся."""
        from unittest import mock
        import craftpath

        def gone_and_back(app):
            """Кольцо сняли и надели: подпись памяти сменилась и вернулась."""
            with app.cond:
                was, sig = app.run.worn, app._path_sig('ru')
                for worn in ({k: x for k, x in was.items() if not k.startswith('ring1')}, was):
                    app.run.worn = worn
                    app._bump()
                    app.view('ru', bosses=False)
                    self.assertEqual(app._path_sig('ru') == sig, worn is was)

        def counted(app):
            return ['p' in (self.craft_row(app, s)['find'].get('craft') or {}) for s in ('ring1', 'ring2')]
        for where in ('path', 'tidy'):
            with self.subTest(where):
                app = self.crafted()
                st, patches = self.stubs(block=lambda slot, where=where: where == 'path' and slot == 'ring2')
                runs = []

                def tidy(app=app, runs=runs, st=st):
                    runs.append(len(st['calls']))
                    if len(runs) == 2:              # пути посчитаны: дальше задание только выйдет
                        gone_and_back(app)
                if where == 'tidy':
                    patches += [mock.patch.object(craftpath, 'debt', lambda runs=runs: len(runs) < 2),
                                mock.patch.object(craftpath, 'tidy', tidy)]
                self.started(patches)
                try:
                    with app.cond:
                        app.warm = True
                        app.view('ru', bosses=False)
                    if where == 'path':
                        self.until(lambda: [s for s, _sig in st['calls']] == ['ring1', 'ring2'])
                        gone_and_back(app)
                        st['release'].set()
                    else:
                        self.until(lambda: len(runs) == 2)
                    self.idle(app)
                    self.assertEqual(counted(app), [True, True])
                finally:
                    st['release'].set()
                    for p in patches:
                        p.stop()

    def test_a_failed_count_has_no_line_and_a_log_line(self):
        """Сбой счёта слота: строки нет, строка в журнал (слот и класс ошибки, без текста предмета); поток жив."""
        from unittest import mock
        app = self.crafted()
        st, patches = self.stubs(fails=('ring2',))
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        said = []
        with mock.patch.object(server.i18n, 'say', lambda msg, **k: said.append(str(msg))):
            with app.cond:
                c0 = app.craft_version
                app.warm = True
                app.view('ru', bosses=False)
            self.until(lambda: app.craft_version >= c0 + 2)
            self.idle(app)
        self.assertNotIn('craft', self.craft_row(app, 'ring2')['find'])
        self.assertEqual(self.craft_row(app, 'ring1')['find']['craft']['p'], 0.25)       # поток жив: кольцо 1 досчитано
        self.assertTrue(any('path: not counted (ring2, ValueError)' in s for s in said), said)
        self.assertFalse(any('Кольцо' in s for s in said), said)

    def desk_alone(self, fails=0):
        """К1(121): предмет на «Верстаке», минута копии истекла (копии нет) — «Верстак» ставит счёт пути заданием с
        отметкой стола. -> (app, st, c0, v0, заплатки)."""
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, rung, chance = PathHookServerTest.stub(self, fails=fails)
        gate, slow = PathHookServerTest.gated(st)

        def flaky(core, slot, key, item, bar, tick=None):
            # сбой — первыми счётами после ворот (fails): ответа в памяти нет
            out = slow(core, slot, key, item, bar, tick)
            if out is not None and st['fails'] > 0:
                st['fails'] -= 1
                st['ready'].discard((slot, key, craftdesk.craftcore.sig(item)))
                raise ValueError('boom')
            return out
        patches = [mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', flaky)]
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        self.addCleanup(gate.set)
        self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
        with app.cond:
            self.assertTrue(app.expire_copy(now=app.copy_until + 1))
            app._bump(copy=True)
            self.assertIsNone(app.copied)
            self.assertIsNotNone(app.desk)
            v0, c0 = app.version, app.craft_version
            t = app.craft_view('ru', app.view('ru', bosses=False))['table']
        self.assertTrue(t['pending'])
        self.until(lambda: st['calls'])
        with app.cond:
            queued = list(app._path_jobs.values())
            running = app._path_running
        self.assertTrue(all(j['at'] is None and j.get('table') is app.desk for j in queued))
        self.assertTrue(running is None or running[2] is None)      # ключ: (подпись, язык, копия, …) — копии нет
        return app, st, gate, c0, v0

    def test_a_desk_item_without_a_copy_pushes_the_craft_page(self):
        """К1(121): «Верстак» без живой копии — по готовности счёта толчок «Крафту» (craft_version), окна «Игры» ничего
        не получают (версия та же); после толчка — слово на «Верстаке»."""
        app, st, gate, c0, v0 = self.desk_alone()
        gate.set()
        self.until(lambda: app.craft_version > c0)
        self.idle(app)                  # два кольца — два задания «Верстака»: толчок от каждого
        with app.cond:
            t = app.craft_view('ru', app.view('ru', bosses=False))['table']
        self.assertFalse(t.get('pending'))
        self.assertEqual(app.version, v0)
        self.assertEqual(st['stopped'], 0)

    def test_the_desk_goes_before_the_warm_up(self):
        """К3(122): задание «Верстака» без живой копии считается раньше прогрева — прогрев уступает ему (tick) и
        досчитывает слот потом; очередь: с копией → «Верстака» → прогрев."""
        from unittest import mock
        app = self.crafted()
        st, patches = self.stubs(block=lambda slot: slot == 'ring2')
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        with app.cond:
            app.warm = True
            app.view('ru', bosses=False)
        self.until(lambda: any(s == 'ring2' for s, _sig in st['calls']))
        white = next(sig for s, sig in st['calls'] if s == 'ring2')
        self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
        with app.cond:
            self.assertTrue(app.expire_copy(now=app.copy_until + 1))
            app._bump(copy=True)
            t = app.craft_view('ru', app.view('ru', bosses=False))['table']
        self.assertTrue(t['pending'])
        self.until(lambda: st['calls'].count(('ring2', white)) == 2)
        self.idle(app)
        bad = [i for i, (_s, sig) in enumerate(st['calls']) if sig != white]
        again = [i for i, c in enumerate(st['calls']) if c == ('ring2', white)][1]
        self.assertTrue(bad)
        self.assertLess(max(bad), again)                    # «Верстак» — раньше, чем прогрев досчитал слот
        self.assertEqual(st['stopped'], 1)
        ranks = [server.App._path_rank(j) for j in ({'at': 1.0}, {'at': None, 'table': {}}, {'at': None, 'warm': True})]
        self.assertEqual(ranks, [0, 1, 2])

    def test_the_desk_job_is_queued_before_the_page_counts(self):
        """К3(122): «Верстак» без живой копии — задание пути ставится по новому состоянию сразу (_table_first), до счёта
        «Нужд» и «Слотов» страницы: без craft_view в очереди уже задание с отметкой стола."""
        app = self.crafted()
        st, patches = self.stubs(block=lambda slot: True)
        self.started(patches)
        self.addCleanup(lambda: [p.stop() for p in patches])
        self.addCleanup(st['release'].set)
        self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
        with app.cond:
            self.assertTrue(app.expire_copy(now=app.copy_until + 1))
            app._bump(copy=True)
            v = app.view('ru', bosses=False)
            desk = server.craftdesk.Desk(*app._desk_args['ru'], lang='ru', **dict(app._desk_kw['ru'], grow={}))
            app._table_first('ru', v, desk)
            jobs = list(app._path_jobs.values()) + ([{'at': None, 'table': app.desk}] if app._path_running else [])
        self.assertTrue(jobs)
        self.assertTrue(all(j['at'] is None and j.get('table') is app.desk for j in jobs))

    def test_the_item_on_the_desk_is_told_before_the_rest_of_the_page(self):
        """Сменилось состояние — «Крафт» получает предмет на столе раньше, чем посчитаны «Нужды» и «Поиск» всех мест: тот же, что в полном ответе;
        остальное до него — прошлого счёта. Прошлого счёта нет, стол пуст или слово ждёт потока пути — раннего шага нет."""
        from unittest import mock
        app, order, real = self.crafted(), [], server.craftdesk.Desk.slots

        def slots(desk, *a, **k):
            if 'поиск' not in order:
                order.append('поиск')
            return real(desk, *a, **k)

        def ask(wait=False):
            order.clear()
            with app.cond:
                app._bump()                         # перемена не копии: новое состояние
            with mock.patch.object(server.App, '_path_due_of', lambda *_a: [{'slot': 'ring', 'key': 'ring1/'}] if wait else []), \
                    mock.patch.object(server.App, '_path_want', lambda *_a, **_k: None):
                return json.loads(app.craft_json('ru', lambda text: order.append(json.loads(text))))
        with mock.patch.object(server.craftdesk.Desk, 'slots', slots):
            ask()
            self.assertEqual(order, ['поиск'])      # стол пуст
            self.assertTrue(app.take_copy(RING_GOOD, ts=30.0))
            app._last_craft.clear()
            before = ask()
            self.assertEqual(order, ['поиск'])      # прошлого счёта на этом языке нет
            full = ask()
            self.assertEqual((len(order), order[1]), (2, 'поиск'))
            first = order[0]
            ask(wait=True)
            self.assertEqual(order[0], 'поиск')
            with mock.patch.object(server.App, '_table_first', lambda a, *_a: a.take_copy(RING_BAD, ts=31.0) if a.desk['at'] < 31.0 else None):
                ask()                               # пока считали, пришла новая копия
            self.assertEqual(order[0], 'поиск')
            app.craft_json('ru', lambda text: self.fail('состояние то же — ответ готов'))
        for page in (first, full):
            (page['table'] or {}).pop('risk', None)
        self.assertEqual({k: first[k] for k in ('table', 'mods', 'statFill')}, {k: full[k] for k in ('table', 'mods', 'statFill')})
        self.assertEqual((first['table'].get('pending'), first['needs'], first['slots']), (None, before['needs'], before['slots']))

    def test_a_failed_desk_count_pushes_a_word_without_the_step(self):
        """К1(121): сбой счёта «Верстака» без живой копии — толчок «Крафту», слово без ступени (не «СЧИТАЮ»)."""
        from unittest import mock
        said = []
        with mock.patch.object(server.i18n, 'say', lambda msg, **k: said.append(str(msg))):
            app, st, gate, c0, v0 = self.desk_alone(fails=1)
            gate.set()
            self.until(lambda: app.craft_version > c0)
            self.idle(app)
        with app.cond:
            t = app.craft_view('ru', app.view('ru', bosses=False))['table']
        self.assertFalse(t.get('pending'))
        self.assertEqual(app.version, v0)
        self.assertTrue(any('path: not counted' in s for s in said), said)

    def test_a_craft_push_sends_nothing_to_the_play_window(self):
        """Толчок «Крафту» (craft_version) во время счёта копии: окну «Игры» — ничего (ни ответа, ни строки потока), поток
        «Крафта» получает данные."""
        import http.client
        import threading
        from unittest import mock
        import craftdesk
        import craftpath
        app = self.crafted()
        st, rung, _chance = PathHookServerTest.stub(self)
        gate, chance = PathHookServerTest.gated(st)
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app, 0))
        port = httpd.server_address[1]
        httpd.RequestHandlerClass = server.make_handler(app, port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        lines, conns = {}, []

        def watch(name, path):
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=60)
            c.request('GET', path)
            conns.append(c)
            r = c.getresponse()
            lines[name] = []

            def read():
                while True:
                    try:
                        line = r.fp.readline().decode('utf-8')
                    except (OSError, ValueError):
                        return
                    if not line:
                        return
                    if line.strip():
                        lines[name].append((time.monotonic(), line))
            threading.Thread(target=read, daemon=True).start()

        def datas(name):
            return [x for x in lines[name] if x[1].startswith('data: ')]
        try:
            with mock.patch.object(craftdesk.Desk, 'path_rung', rung), mock.patch.object(craftpath, 'chance', chance):
                watch('play', '/api/events?lang=ru')
                watch('craft', '/api/events?what=craft&lang=ru')
                self.until(lambda: datas('play') and datas('craft'))
                self.assertTrue(app.take_copy(RING_BAD, ts=30.0))
                self.until(lambda: st['calls'])
                # окно получает лёгкий шаг («СЧИТАЮ»), за ним полный ответ (у его копии есть stats): на занятой машине тот
                # приходит и через секунду после первого, строки считать — только после него
                self.until(lambda: any(c.get('pending') and 'stats' in c
                                       for c in ((json.loads(x[1][6:]).get('copy') or {}) for x in datas('play'))))
                time.sleep(0.5)
                n_play, n_craft = len(lines['play']), len(datas('craft'))
                for _ in range(5):
                    app._craft_bump()
                    time.sleep(0.05)
                self.until(lambda: len(datas('craft')) > n_craft)
                time.sleep(0.5)
                self.assertEqual(lines['play'][n_play:], [])          # окну «Игры» — ничего
                gate.set()
                self.until(lambda: not (json.loads(datas('play')[-1][1][6:]).get('copy') or {}).get('pending'))
        finally:
            gate.set()
            for c in conns:
                c.close()
            httpd.shutdown()
            httpd.server_close()


class StartTest(unittest.TestCase):
    """Запуск программы: порт занят (server.prepare), а приём соединений ещё не начат (server.serve)."""

    def test_pages_opened_before_the_server_answers_wait_for_it(self):
        """Окно программы и пять окон поверх игры открывают страницы разом, ещё до первого приёма. В обычной очереди ждали пять
        соединений, шестое Windows отклоняла — окно оставалось без страницы."""
        import socket
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            (root / 'Client.txt').write_text('', encoding='utf-8')
            where = {'log': 'Client.txt', 'config': 'config.ini', 'settings': 'settings.json',
                     **{k: k for k in ('plans', 'runs', 'archive', 'filters', 'catalog', 'knowledge')}}
            with contextlib.redirect_stdout(io.StringIO()):
                app, httpd, _url, _args = server.prepare(
                    ['--port', '0', '--no-clip', '--offline', *(x for k, v in where.items() for x in ('--' + k, str(root / v)))])
            port, waiting = httpd.server_address[1], []
            httpd.RequestHandlerClass = server.make_handler(app, port)
            try:
                for n in range(12):
                    try:
                        waiting.append(socket.create_connection(('127.0.0.1', port), timeout=30))
                    except ConnectionRefusedError:
                        self.fail('соединение %d из 12 отклонено' % (n + 1))
                threading.Thread(target=httpd.serve_forever, daemon=True).start()
                try:
                    for s in waiting:
                        s.sendall(b'GET /stream.js HTTP/1.0\r\nHost: 127.0.0.1:%d\r\n\r\n' % port)
                    self.assertEqual({s.recv(12) for s in waiting}, {b'HTTP/1.0 200'})
                finally:
                    httpd.shutdown()
            finally:
                for s in waiting:
                    s.close()
                httpd.server_close()

    def test_a_busy_port_is_said_and_a_freed_one_is_taken_at_once(self):
        """Порт занят другой программой — запуск говорит об этом и кончается. Прежде Windows пускала второй сервер на тот же
        порт, а отвечал первый: вторая программа работала, но её страниц никто не видел."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            def start(name, port):
                root = Path(tmp) / name
                root.mkdir()
                (root / 'Client.txt').write_text('', encoding='utf-8')
                where = {'log': 'Client.txt', 'config': 'config.ini', 'settings': 'settings.json',
                         **{k: k for k in ('plans', 'runs', 'archive', 'filters', 'catalog', 'knowledge')}}
                said = io.StringIO()
                with contextlib.redirect_stdout(said):
                    got = server.prepare(['--port', str(port), '--no-clip', '--offline',
                                          *(x for k, v in where.items() for x in ('--' + k, str(root / v)))])
                return got, said.getvalue()

            (_app, first, _url, _args), _said = start('first', 0)
            port = first.server_address[1]
            try:
                got, said = start('second', port)
                if got:
                    got[1].server_close()
                self.assertIsNone(got)
                self.assertIn(str(port), said)
            finally:
                first.server_close()
            got, said = start('third', port)
            self.assertIsNotNone(got, said)
            got[1].server_close()


class OneStreamTest(unittest.TestCase):
    """Поток событий — один на все окна (разбор 2026-12-10): у движка окна к одному адресу не больше 6 соединений,
    и шесть окон со своими потоками заняли их все — страница перестала получать ответы. Страницы открывают поток
    только через общий (stream() -> SharedWorker /stream.js); свой EventSource — лишь запасной путь помощника."""

    def test_pages_open_the_stream_only_through_the_shared_one(self):
        static = Path(server.__file__).resolve().parent / 'static'
        page = (static / 'index.html').read_text(encoding='utf-8')
        self.assertEqual(page.count('new EventSource('), 1)
        self.assertIn("new SharedWorker('/stream.js'", page)
        self.assertEqual(page.count("stream(langUrl('/api/events"), 2)
        for name in ('admin.html', 'pick.html'):
            self.assertNotIn('EventSource', (static / name).read_text(encoding='utf-8'))
        worker = (static / 'stream.js').read_text(encoding='utf-8')
        self.assertIn("u.pathname === '/api/events'", worker)
        self.assertIn('new EventSource(url)', worker)


if __name__ == '__main__':
    unittest.main()
