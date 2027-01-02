# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Окно программы (desktop.py) без самого окна: журналы прежних запусков не стираются, в начале каждой строки — день и время;
порты; первый запуск новой версии — окно забывает картинки и ролики прежней; закрытие окна, когда в «Редакторе» несохранённые
правки, — страница и Windows Forms подставные.

    python -X utf8 -m unittest planner.test_desktop
"""
import contextlib
import io
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import appsettings  # noqa: E402
import desktop  # noqa: E402

STAMP = r'\d\d-\d\d \d\d:\d\d:\d\d  '


class FullDisk(io.StringIO):
    """Файл журнала на диске, где кончилось место."""
    full = True

    def write(self, text):
        if self.full:
            raise OSError(28, 'No space left on device')
        return super().write(text)

    def flush(self):
        if self.full:
            raise OSError(28, 'No space left on device')


def run_once(data, *lines):
    """Один «запуск программы»: журнал открыт, в него написали строки, программа закрыта."""
    log = desktop.open_log(data)
    for line in lines:
        print(line, file=log)
    log.flush()
    log.file.close()


class LogTest(unittest.TestCase):
    def test_earlier_logs_are_kept(self):
        """Новый запуск не стирает журнал прежнего: тот становится program.1.log, более ранние сдвигаются; хранится
        LOGS_KEPT прежних, самый старый уходит."""
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            for n in range(1, desktop.LOGS_KEPT + 3):
                run_once(data, 'run %d' % n)
            last = desktop.LOGS_KEPT + 2
            self.assertIn('run %d' % last, (data / 'program.log').read_text(encoding='utf-8'))
            for back in range(1, desktop.LOGS_KEPT + 1):
                text = (data / ('program.%d.log' % back)).read_text(encoding='utf-8')
                self.assertIn('run %d' % (last - back), text)
            names = sorted(p.name for p in data.iterdir())
            self.assertEqual(len(names), desktop.LOGS_KEPT + 1, names)

    def test_first_start_in_an_empty_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            run_once(data, 'first')
            self.assertEqual([p.name for p in data.iterdir()], ['program.log'])

    def test_every_line_starts_with_day_and_time(self):
        """Время — в начале каждой строки, и одно на строку, даже когда строку пишут кусками (print пишет текст и
        перевод строки отдельно, отчёт об ошибке — много строк одним куском). Пустая строка остаётся пустой."""
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            log = desktop.open_log(data)
            print('one', file=log)
            log.write('two ')
            log.write('halves\n')
            log.write('Traceback:\n  File "x.py", line 1\nValueError: мимо\n')
            log.write('\n')
            log.write('')
            print('после пустой', file=log)
            log.flush()
            log.file.close()
            lines = (data / 'program.log').read_text(encoding='utf-8').split('\n')
            self.assertEqual(lines.pop(), '')
            want = ['one', 'two halves', 'Traceback:', '  File "x.py", line 1', 'ValueError: мимо', None, 'после пустой']
            self.assertEqual(len(lines), len(want), lines)
            for line, text in zip(lines, want):
                if text is None:
                    self.assertEqual(line, '')
                else:
                    self.assertTrue(re.fullmatch(STAMP + re.escape(text), line), line)

    def test_log_takes_what_the_server_does_with_a_stream(self):
        """Сервер при старте просит у потока вывода кодировку UTF-8 (reconfigure) и готов к тому, что такого умения
        нет; print(..., flush=True) и номер файла журналу нужны."""
        with tempfile.TemporaryDirectory() as tmp:
            log = desktop.open_log(Path(tmp))
            self.assertFalse(hasattr(log, 'reconfigure'))
            self.assertEqual(log.encoding.lower().replace('-', ''), 'utf8')
            print('строка', file=log, flush=True)
            self.assertIsInstance(log.fileno(), int)
            self.assertFalse(log.isatty())
            log.file.close()

    def test_a_disk_without_room_for_the_log(self):
        """Журнал не пишется — программа работает дальше, а появилось место — пишет снова."""
        disk = FullDisk()
        log = desktop.Stamped(disk)
        print('строка', file=log, flush=True)
        traceback.print_stack(file=log)
        disk.full = False
        print('после', file=log, flush=True)
        self.assertTrue(re.fullmatch(STAMP + 'после\n', disk.getvalue()), disk.getvalue())



class PlanCheckTest(unittest.TestCase):
    def test_the_selftest_needs_a_plan(self):
        """Самопроверка сборки: программа прочла план (из комплекта или свой из шаблона кампании) — иначе сборка стоит:
        первый запуск игрока не должен начинаться с «Файл плана не найден»."""
        class App:
            def __init__(self, lib, error=None):
                self.lib, self.plan_error, self.plan_path = lib, error, 'plans/x/plan.json'

            def library(self):
                if self.lib is None:
                    raise OSError('no folder')
                return self.lib
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(desktop.plan_check(App([{'id': 'x'}])), '')
            self.assertEqual(desktop.plan_check(App([])), 'empty plan library')
            self.assertEqual(desktop.plan_check(App([{'id': 'x'}], 'Файл плана не найден: x')),
                             'plan not loaded: Файл плана не найден: x')
            self.assertEqual(desktop.plan_check(App(None)), 'plan library: no folder')
        self.assertIn('SELFTEST plan: plans/x/plan.json (plans in library: 1)', said.getvalue())


class PortTest(unittest.TestCase):
    """К5 (сборка 122): самопроверка сборки берёт порт вне портов установленной программы (PORTS: 4727…4736), обычный
    запуск — первый свободный из них. Обычный запуск проверяется заглушкой сокета: порты программы тест не занимает."""

    def test_the_selftest_takes_a_port_outside_the_program_ports(self):
        for _ in range(5):
            port = desktop.free_port(selftest=True)
            self.assertGreater(port, 0)
            self.assertNotIn(port, desktop.PORTS)

    def test_a_normal_start_takes_the_first_free_program_port(self):
        tried = []

        class Sock:
            def __init__(self, *a):
                self.port = None

            def bind(self, addr):
                tried.append(addr[1])
                if addr[1] == desktop.PORTS[0]:
                    raise OSError('busy')       # первый порт занят (установленная программа)
                self.port = addr[1]

            def getsockname(self):
                return ('127.0.0.1', self.port)

            def close(self):
                pass
        real = desktop.socket.socket
        desktop.socket.socket = Sock
        try:
            self.assertEqual(desktop.free_port(), desktop.PORTS[1])
            tried_normal = list(tried)
            del tried[:]
            desktop.free_port(selftest=True)
        finally:
            desktop.socket.socket = real
        self.assertEqual(tried_normal, [desktop.PORTS[0], desktop.PORTS[1]])
        self.assertTrue(tried and all(p == 0 for p in tried))     # самопроверка просит у системы любой порт


EDITOR, PLAY = 'http://127.0.0.1:4727/admin#gems', 'http://127.0.0.1:4727/'


class CacheTest(unittest.TestCase):
    """Первый запуск новой версии: окно забывает картинки и ролики прежней, остальное в его папке цело."""

    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix='runbook-cache-'))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.home = self.data / 'webview' / 'EBWebView' / 'Default'
        self.cache, self.gone = self.home / 'Cache', self.home / 'Cache.old'
        for name in ('Cache/Cache_Data/f_000001', 'Cache/No_Vary_Search/journal', 'Code Cache/js/index', 'Local Storage/leveldb/000003.log'):
            self.fill(name)
        appsettings.update(self.data / 'settings.json', window={'w': 1000, 'h': 700})

    def fill(self, name):
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('было', encoding='utf-8')
        return path

    def drop(self, version, **k):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            got = desktop.drop_cache(self.data, version, **k)
        end = time.monotonic() + 60
        while got and self.gone.exists() and time.monotonic() < end:        # стирает отдельный поток
            time.sleep(0.01)
        return got, said.getvalue()

    def noted(self):
        return appsettings.load(self.data / 'settings.json').get(desktop.CACHE_OF)

    def test_a_new_version_forgets_the_pictures_of_the_old_one(self):
        got, said = self.drop('1.0.1.5')                                    # прежняя версия записи ещё не делала
        self.assertEqual((got, self.cache.exists(), self.gone.exists(), self.noted()), (True, False, False, '1.0.1.5'))
        self.assertIn('an earlier version', said)
        self.assertEqual((self.home / 'Local Storage/leveldb/000003.log').read_text(encoding='utf-8'), 'было')
        self.assertTrue((self.home / 'Code Cache/js/index').is_file())
        self.assertEqual(appsettings.load(self.data / 'settings.json')['window'], {'w': 1000, 'h': 700})
        self.fill('Cache/Cache_Data/f_000001')
        self.assertEqual(self.drop('1.0.1.5'), (True, ''))                  # та же версия: кэш цел
        self.assertTrue((self.cache / 'Cache_Data/f_000001').is_file())
        got, said = self.drop('1.0.1.6')
        self.assertEqual((got, self.cache.exists(), self.noted()), (True, False, '1.0.1.6'))
        self.assertIn('1.0.1.5', said)

    def test_the_first_start_has_nothing_to_forget(self):
        empty = self.data / 'new'
        self.assertTrue(desktop.drop_cache(empty, '1.0.1.5'))
        self.assertEqual(appsettings.load(empty / 'settings.json'), {desktop.CACHE_OF: '1.0.1.5'})
        self.assertFalse((empty / 'webview').exists())

    @unittest.skipUnless(sys.platform == 'win32', 'открытый файл держит папку только в Windows')
    def test_a_busy_folder_waits_for_the_next_start(self):
        with open(self.cache / 'Cache_Data/f_000001', 'rb'):                # движок прежнего окна ещё не вышел
            got, said = self.drop('1.0.1.5', pause=0)
        self.assertEqual((got, self.noted()), (False, None))
        self.assertIn('busy', said)
        self.assertEqual(sorted(p.name for p in self.cache.rglob('*') if p.is_file()), ['f_000001', 'journal'])
        self.assertTrue(self.drop('1.0.1.5')[0])
        self.assertEqual((self.cache.exists(), self.noted()), (False, '1.0.1.5'))

    def test_leftovers_of_an_interrupted_start_go_away(self):
        self.fill('Cache.old/Cache_Data/f_000009')
        self.assertTrue(self.drop('1.0.1.5')[0])                            # новой версии остаток не мешает
        self.assertEqual((self.cache.exists(), self.gone.exists()), (False, False))
        self.fill('Cache/Cache_Data/f_000001')
        self.fill('Cache.old/Cache_Data/f_000009')
        self.assertTrue(self.drop('1.0.1.5')[0])                            # и без новой версии его дотирают, а кэш цел
        self.assertEqual((self.cache.exists(), self.gone.exists()), (True, False))

    def test_the_second_program_leaves_the_folder_alone(self):
        with mock.patch.object(desktop, 'first_instance', lambda data: False), mock.patch.object(desktop, 'bring_front', lambda: None), \
                mock.patch.object(desktop, 'drop_cache') as drop:
            self.assertEqual(desktop.main(['--data', str(self.data)]), 0)
        drop.assert_not_called()


class Handlers(list):
    """Событие Windows Forms: обработчики добавляют через +=."""

    def __iadd__(self, handler):
        self.append(handler)
        return self


class Win:
    """Окно pywebview. Страница отзывается (here), а на вопрос отвечает словами says по очереди, последнее повторяет; вместо
    слова может стоять функция."""

    def __init__(self, url=EDITOR, *says):
        self.native = types.SimpleNamespace(browser=types.SimpleNamespace(url=url), FormClosing=Handlers(),
                                            Handle=types.SimpleNamespace(ToInt32=lambda: 7))
        self.says, self.calls, self.closed, self.here = list(says), [], 0, lambda: 'here'

    @property
    def asked(self):
        return sum('closeGuard' in code for code in self.calls)

    @property
    def questions(self):
        """Сколько вопросов задано: у каждого свой номер, сколько раз о нём ни спрашивай."""
        return len({code for code in self.calls if 'closeGuard' in code})

    def evaluate_js(self, code):
        self.calls.append(code)
        if 'closeGuard' not in code:
            return self.here()
        said = self.says.pop(0) if len(self.says) > 1 else self.says[0]
        return said() if callable(said) else said

    def close(self, why='UserClosing'):
        """Окно закрывают, как это делает Windows Forms: ни один обработчик не отменил — окна нет. True — закрылось."""
        args = types.SimpleNamespace(CloseReason=why, Cancel=False)
        for handler in self.native.FormClosing:
            handler(self.native, args)
        self.closed += not args.Cancel
        return not args.Cancel

    def destroy(self):
        self.close()


class Queue:
    """Замок, у которого видно, что в очередь к нему встали."""

    def __init__(self, lock):
        self.lock, self.waited = lock, threading.Event()

    def __enter__(self):
        self.waited.set()
        return self.lock.__enter__()

    def __exit__(self, *e):
        return self.lock.__exit__(*e)

    def release(self):
        self.lock.release()


class Clock:
    """Часы, которые идут, только когда ждут."""

    def __init__(self):
        self.now = 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class CloseGuardTest(unittest.TestCase):
    """23.12.2026: крестик окна закрывал «Редактор» с несохранёнными правками молча — вопрос браузера о них звучит только при
    уходе со страницы, а окно закрывают мимо неё. То же делало обновление. Теперь окно сперва спрашивает страницу."""

    def setUp(self):
        self.lifted = []
        patch = mock.patch.object(desktop, 'lift', self.lifted.append)
        patch.start()
        self.addCleanup(patch.stop)

    def guard(self, *says, url=EDITOR):
        win = Win(url, *says)
        guard = desktop.CloseGuard(win)
        guard.attach()
        return win, guard

    def settled(self, win, guard, asked=1):
        """Ждать, пока окно спросит страницу (asked раз) и решит, что делать."""
        end = time.monotonic() + 60
        while time.monotonic() < end:
            if win.asked >= asked and not guard.lock.locked() and (win.closed or not guard.sure):
                return
            time.sleep(0.01)
        self.fail('окно так и не решило: спрошено %d, закрыто %d' % (win.asked, win.closed))

    def test_the_run_page_is_closed_at_once(self):
        """С «Игры» (и пока программа не открыла страницу) терять нечего: окно закрывается сразу, страницу не спрашивают."""
        for url in (PLAY, None):
            win, _ = self.guard('stay', url=url)
            self.assertTrue(win.close())
            self.assertEqual(win.asked, 0)

    def test_the_editor_without_edits_is_closed(self):
        win, guard = self.guard('go')
        self.assertFalse(win.close())           # поток окна ответа не ждёт: закрытие отменено, окно закроет решение
        self.settled(win, guard)
        self.assertEqual((win.closed, win.asked, self.lifted), (1, 1, []))

    def test_unsaved_edits_wait_for_the_answer(self):
        """Вопрос на экране — окно ждёт и показывает его один раз; решили уйти — закрывается."""
        win, guard = self.guard('wait', 'wait', 'wait', 'go')
        self.assertFalse(win.close())
        self.settled(win, guard, 4)
        self.assertEqual((win.closed, win.asked, win.questions, self.lifted), (1, 4, 1, [7]))

    def test_staying_keeps_the_window_and_asks_again(self):
        win, guard = self.guard('wait', 'stay', 'wait', 'stay')
        for asked in (2, 4):
            self.assertFalse(win.close())
            self.settled(win, guard, asked)
            self.assertEqual((win.closed, win.asked, win.questions), (0, asked, asked // 2))

    def test_one_question_for_several_clicks(self):
        """Крестик ещё раз, пока вопрос на экране: второго вопроса нет, окно с ним выходит вперёд."""
        hold = threading.Event()
        win, guard = self.guard('wait', lambda: hold.wait(60) and 'stay')
        self.assertFalse(win.close())
        end = time.monotonic() + 60
        while win.asked < 2 and time.monotonic() < end:
            time.sleep(0.01)
        self.assertFalse(win.close())
        while len(self.lifted) < 2 and time.monotonic() < end:
            time.sleep(0.01)
        hold.set()
        self.settled(win, guard, 2)
        self.assertEqual((win.closed, win.asked, self.lifted), (0, 2, [7, 7]))

    def test_a_hung_page_does_not_hold_the_window(self):
        """Страница не отзывается — зависла: окно закрывается, как раньше, а вопрос до неё не доходит."""
        hold = threading.Event()
        self.addCleanup(hold.set)
        with mock.patch.multiple(desktop.CloseGuard, WAIT=0.05, SILENT=(0.1, 0.5)):
            win, guard = self.guard('stay')
            win.here = lambda: hold.wait(60)
            self.assertFalse(win.close())
            end = time.monotonic() + 60
            while not win.closed and time.monotonic() < end:
                time.sleep(0.01)
            self.assertEqual((win.closed, len(win.calls), win.asked), (1, 2, 0))

    def test_how_long_a_page_may_be_silent(self):
        """Молчит 6 секунд — зависла. Вопрос уже на экране — 30: правки там точно есть. Страница только открывается («не ответила»
        приходит сразу) — её ждут; компьютер спал — это не молчание."""
        hung, opening = (None, 3), (None, 0)
        for says, answer in (([('here', 0), hung, ('wait', 0), ('stay', 0)], False), ([('here', 0), hung, hung], None),
                             ([hung, ('here', 0), hung, ('go', 0)], True), ([hung, hung], None),
                             ([opening] * 38 + [('here', 0), ('go', 0)], True), ([opening] * 41, None),
                             ([('here', 0), ('wait', 0)] + ([hung] * 9 + [('wait', 0)]) * 2 + [('stay', 0)], False),
                             ([('here', 0), ('wait', 0)] + [hung] * 10, None),
                             ([('here', 0), ('wait', 0), (None, 8 * 3600), ('wait', 0), ('stay', 0)], False)):
            guard, clock, left = self.guard('stay')[1], Clock(), list(says)

            def page(code):
                said, seconds = left.pop(0)
                clock.now += seconds
                return said
            with mock.patch.object(guard, 'page', page), mock.patch.object(desktop, 'time', clock):
                self.assertIs(guard.ask(), answer, says)
            self.assertLessEqual(len(left), 1, says)

    def test_a_page_that_failed_does_not_hold_the_window(self):
        def broken():
            raise RuntimeError('страница сменилась')
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.multiple(desktop.CloseGuard, WAIT=0.05, SILENT=(0.1, 0.5)):
            win, guard = self.guard(broken)
            self.assertFalse(win.close())
            self.settled(win, guard, 2)
        self.assertEqual((win.closed, win.asked), (1, 2))

    def test_a_failed_guard_does_not_hold_the_window(self):
        """Сломалось само ожидание ответа или вопрос о том, какая страница в окне, — окно закрывается, как раньше."""
        with contextlib.redirect_stderr(io.StringIO()):
            win, guard = self.guard('stay')
            with mock.patch.object(guard, 'ask', side_effect=RuntimeError('окна нет')):
                self.assertFalse(win.close())
                end = time.monotonic() + 60
                while not win.closed and time.monotonic() < end:
                    time.sleep(0.01)
            self.assertEqual((win.closed, guard.sure, guard.lock.locked()), (1, True, False))
            win, guard = self.guard('stay')
            with mock.patch.object(guard, 'editor', side_effect=RuntimeError('окна нет')):
                self.assertTrue(win.close())

    def test_windows_going_down_is_not_held(self):
        """Выключение Windows и установщик, который просит освободить файлы: окно закрывается без вопроса."""
        win, _ = self.guard('stay')
        self.assertTrue(win.close('WindowsShutDown'))
        self.assertEqual(win.asked, 0)

    def test_a_decision_to_close_is_final(self):
        """Обновление уже закрывает программу, а страница в тот же миг ответила крестику «остаться»: решение в силе."""
        win, guard = self.guard(lambda: setattr(guard, 'sure', True) or 'stay')
        self.assertFalse(win.close())
        end = time.monotonic() + 60
        while (not win.asked or guard.lock.locked()) and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual((guard.sure, win.closed), (True, 0))      # закроет окно обновление
        self.assertTrue(win.close())

    def test_an_update_waits_for_the_answer_too(self):
        """Перед установкой обновления: «Остаться» — нельзя; решили — страница уходит в «Игру», и можно. Окно вперёд не выходит —
        под ним может быть игра."""
        def played():
            win.native.browser.url = PLAY
            return 'wait'
        for says, free in (((played,), True), (('wait', 'wait', played), True), (('wait', 'stay'), False)):
            win, guard = self.guard(*says)
            self.assertIs(guard.free(), free)
            self.assertEqual((win.closed, win.questions, self.lifted), (0, 1, []))
            self.assertIn('closeGuard(1, 1)', win.calls[-1])
        win, guard = self.guard('stay', url=PLAY)
        self.assertIs(guard.free(), True)                           # с «Игры» — как раньше, страницу не спрашивают
        self.assertEqual(win.calls, [])

    def test_a_silent_page_puts_the_update_off(self):
        """Открыто окно «Сохранить как» («Скачать файл плана»), и страница не отвечает; или окна уже нет: Windows выключается.
        Терять ли что — неизвестно: установщик не запускается, и вопрос до страницы потом не доходит."""
        hold = threading.Event()
        self.addCleanup(hold.set)
        with mock.patch.multiple(desktop.CloseGuard, WAIT=0.05, SILENT=(0.1, 0.5)):
            for here in (lambda: hold.wait(60), lambda: None):
                win, guard = self.guard('go')
                win.here = here
                self.assertIs(guard.free(), False)
                self.assertEqual((win.asked, win.closed), (0, 0))
        win, guard = self.guard('go')
        guard.sure = True                                           # крестику уже ответили «закрывать»
        self.assertIs(guard.free(), False)
        self.assertEqual(win.calls, [])

    def test_one_answer_for_the_cross_and_the_update(self):
        """Вопрос крестика на экране, а обновление скачалось: «Остаться» — и ему тоже, второй раз не спрашивают."""
        hold, got = threading.Event(), []
        win, guard = self.guard('wait', lambda: hold.wait(60) and 'stay', 'go')
        self.assertFalse(win.close())
        end = time.monotonic() + 60
        while win.asked < 2 and time.monotonic() < end:
            time.sleep(0.01)
        t = threading.Thread(target=lambda: got.append(guard.free()), daemon=True)
        with mock.patch.object(guard, 'lock', Queue(guard.lock)) as lock:
            t.start()
            self.assertTrue(lock.waited.wait(60))
            hold.set()
            t.join(60)
        self.assertEqual((got, win.closed, win.questions), ([False], 0, 1))


class ProgramTest(unittest.TestCase):
    """Программа целиком, с подставными pywebview и сервером: окно слушает своё закрытие, обновление спрашивает, можно ли закрыть
    программу, а закрывая её, не спрашивает второй раз."""

    def drop_cache(self, data, version):
        """Кэш окна: спрошен до создания окна; отказ программу не останавливает."""
        self.order.append(version)
        raise OSError('диск не отвечает')

    def run_program(self, *more):
        """Запустить desktop.main; ответ — (окно, с чем заведено обновление)."""
        win, made = Win(None, 'stay'), {}
        win.events = types.SimpleNamespace(closing=Handlers(), before_show=Handlers(), closed=Handlers())
        win.load_url = lambda url: setattr(win.native.browser, 'url', url)
        view = types.ModuleType('webview')
        self.order = []
        view.settings, view.create_window = {}, lambda *a, **k: (self.order.append('window'), win)[1]

        def start(boot, **k):
            for handler in win.events.before_show:
                handler()
            boot()
        view.start = start

        class Updater:
            def __init__(self, *a, **k):
                made.update(k)
                self.also = []

            def start(self):
                pass
        app = types.SimpleNamespace(base_catalog={}, _bump=None, plancat_check=None, cond=threading.Condition())
        fakes = [mock.patch.dict(sys.modules, {'webview': view, 'overlay': None, 'server': types.SimpleNamespace(
                     prepare=lambda args: (setattr(self, 'args', args), (app, None, EDITOR))[1], serve=lambda *a: None)}),
                 mock.patch.object(sys, 'frozen', True, create=True), mock.patch.object(desktop.update, 'Updater', Updater),
                 mock.patch.object(desktop.update, 'hold_app_mutex', lambda: None), mock.patch.object(desktop, 'webview2', lambda: '1'),
                 mock.patch.object(desktop, 'first_instance', lambda data: True), mock.patch.object(desktop, 'seed_plans', lambda *a, **k: []),
                 mock.patch.object(desktop, 'drop_cache', self.drop_cache),
                 mock.patch.object(desktop, 'free_port', lambda *a: 1), mock.patch.object(desktop.i18n, 'CONSOLE', ['ru'])]
        out, err = sys.stdout, sys.stderr
        with tempfile.TemporaryDirectory() as tmp:
            for f in fakes:
                f.start()
            try:
                desktop.main(['--data', tmp] + list(more))
            finally:
                log = sys.stdout
                sys.stdout, sys.stderr = out, err
                for f in reversed(fakes):
                    f.stop()
                log.flush()
                log.file.close()
        return win, made

    def test_the_window_asks_before_it_closes(self):
        win, made = self.run_program()
        self.assertEqual(win.native.browser.url, EDITOR)
        self.assertEqual(self.args[self.args.index('--count') + 1], str(desktop.BUNDLE / 'pob'))        # счёт урона — из папки программы
        self.assertFalse(win.close())                       # редактор: окно ждёт решения страницы
        guard = made['free'].__self__
        self.assertIsInstance(guard, desktop.CloseGuard)
        self.assertIs(guard.win, win)
        end = time.monotonic() + 60
        while (not win.asked or guard.lock.locked()) and time.monotonic() < end:
            time.sleep(0.01)
        with mock.patch.object(desktop.threading, 'Timer', lambda *a: types.SimpleNamespace(start=lambda: None)):
            made['quit']()                                  # обновление: о правках уже спросили — окно закрывается сразу
        self.assertEqual(win.closed, 1)
        self.assertEqual(self.order, [desktop.program_version(), 'window'])

    def test_the_selftest_closes_without_questions(self):
        with mock.patch.object(desktop, 'about_check', lambda url: ''), mock.patch.object(desktop, 'plan_check', lambda app: ''), \
                mock.patch.object(desktop.time, 'sleep', lambda s: None):
            win, made = self.run_program('--selftest')
        self.assertEqual((win.closed, made), (1, {}))


if __name__ == '__main__':
    unittest.main()
