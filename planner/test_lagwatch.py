# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Сторож отзывчивости (lagwatch.py, шаг 2 разбора «F2 ждёт», 2026-12-10): остановка интерпретатора — строка с местами
потоков (ждущие потоки в неё не попадают), долгая полная сборка мусора — с памятью программы, строка здоровья за период,
строк одного рода — не больше одной в quiet секунд.

Запуск: python -m unittest planner.test_lagwatch
"""
import gc
import os
import re
import sys
import threading
import time
import unittest
import weakref
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lagwatch  # noqa: E402


class LagwatchTest(unittest.TestCase):

    def dog(self, **kw):
        lines = []
        dog = lagwatch.Watchdog(say=lines.append, memory=lambda: 512, **kw)
        self.addCleanup(dog.stop)
        return dog, lines

    def threads(self):
        """Два потока: один ждёт событие (его в строке нет), другой занят в своей функции (он в строке). Возврат — когда
        оба на своих местах (на занятой машине поток встаёт не сразу): ждущий стоит в ожидании события, занятый — в своём
        цикле. В цикле нет вызова функции на Python: с `while not stop.is_set()` в миг снимка верхним кадром потока
        бывал is_set (строка «busy-one threading.py:601 is_set»), а не busy_here."""
        stop = threading.Event()
        go = [True]

        def waiting_here():
            stop.wait(60)

        def busy_here():
            while go[0]:
                sum(range(2000))
        out = [threading.Thread(target=waiting_here, name='idle-one'), threading.Thread(target=busy_here, name='busy-one')]
        for th in out:
            th.start()

        def end():
            go[0] = False
            stop.set()
            for th in out:
                th.join(5)
        self.addCleanup(end)
        idle, busy = out
        last, deadline = None, time.monotonic() + 30
        while True:
            frames = sys._current_frames()
            top, mine = frames.get(idle.ident), frames.get(busy.ident)
            at = (id(top), top.f_lasti) if top is not None and top.f_code is threading.Condition.wait.__code__ else None
            if at is not None and at == last and mine is not None and mine.f_code is busy_here.__code__:
                return out          # ждущий за паузу не сдвинулся — стоит в ожидании; занятый — в своём цикле
            if time.monotonic() > deadline:
                self.fail('потоки теста не встали на свои места за 30 с')
            last = at
            time.sleep(0.02)

    def test_a_stall_names_where_working_threads_were(self):
        self.threads()
        dog, lines = self.dog()
        dog.tick(now=100.0)
        dog.tick(now=100.1)                     # шаг в срок — тишина
        self.assertEqual(lines, [])
        dog.tick(now=101.0)                     # сторож ждал интерпретатор 0,8 с сверх шага
        self.assertEqual(len(lines), 1, lines)
        line = lines[0]
        self.assertTrue(line.startswith('stall: the interpreter was busy 0.80 s; ran: '), line)
        self.assertIn('; still: ', line)
        self.assertNotIn('_bootstrap', line)                   # кадры запуска потока не пишутся
        self.assertRegex(line, r'busy-one test_lagwatch\.py:\d+ busy_here')     # занятый поток — своим местом сверху
        self.assertNotIn('idle-one', line)
        self.assertNotIn('waiting_here', line)
        self.assertEqual(dog.stats['stall'][0], 1)

    def test_lines_of_one_kind_are_quiet_for_a_while(self):
        dog, lines = self.dog(quiet=5.0)
        dog.tick(now=0.0)
        dog.tick(now=1.0)                       # остановка — строка
        dog.tick(now=2.0)                       # ещё одна через секунду — в счёт, без строки
        dog.tick(now=8.0)                       # после тишины — строка и сколько пропущено
        self.assertEqual(len(lines), 2, lines)
        self.assertIn('(+1 more since the last line)', lines[1])
        self.assertEqual(dog.stats['stall'][0], 3)

    def test_a_long_full_collection_is_noted_with_the_memory(self):
        dog, lines = self.dog(gc_note=0.0, gc_quiet=0.0)
        gc.callbacks.append(dog._gc)
        dog.tick(now=0.0)
        gc.collect()
        dog.tick(now=0.1)
        self.assertTrue(any(x.startswith('gc: full collection ') and x.endswith(', memory 512 MB') for x in lines), lines)
        self.assertGreaterEqual(dog.gc_all[0], 1)
        self.assertGreaterEqual(dog.stats['gc'][0], 1)

    def test_new_objects_are_walked_once_and_put_aside(self):
        """31.12.2026, «Закрыть» ждала несколько секунд: память программы 1,4 ГБ, полные сборки по 1,1–2,3 с, и каждая заново шла по тем же
        миллионам объектов. Набралась порция новых — сторож обходит её один раз и откладывает; своя сборка в счёт строк не идёт."""
        self.addCleanup(gc.unfreeze)
        gc.unfreeze()
        dog, lines = self.dog()
        dog.memory = None
        gc.callbacks.append(dog._gc)
        few = [[i] for i in range(1000)]
        dog._collector(0.0)
        self.assertGreaterEqual(len(gc.get_objects()), len(few))     # мало нового — сборщик живёт сам
        on = gc.isenabled()
        gc.disable()                                                  # как во время счёта (craftpath.quiet): сборок нет
        try:
            load = [[i] for i in range(lagwatch.PORTION + 1000)]
            dog._collector(0.0)
        finally:
            (gc.enable if on else gc.disable)()
        self.assertLess(len(gc.get_objects()), 100000)
        self.assertGreaterEqual(gc.get_freeze_count(), len(load))
        self.assertEqual((len(dog._gcs), lines), (0, []))

    def test_what_outlived_a_long_collection_is_not_walked_again(self):
        """Короткая сборка ничего не откладывает; после долгой порог сборщика — с начала: сборка по пустым спискам."""
        for took, frozen in ((lagwatch.KEEP - 0.01, 0), (lagwatch.KEEP + 0.9, 1)):
            dog, _lines = self.dog()
            dog.memory, did = None, []
            fake = mock.Mock(freeze=lambda: did.append('отложено'), collect=lambda *a: did.append(a), get_count=lambda: (10, 0, 0))
            with mock.patch.object(lagwatch, 'gc', fake), mock.patch.object(lagwatch.time, 'perf_counter', side_effect=[0.0, took]):
                dog._gc('start', {'generation': 2})
                dog._gc('stop', {'generation': 2})
                self.assertEqual(did, ['отложено'] * frozen, took)
                dog._collector(0.0)
                self.assertEqual(did, ['отложено', (0,), 'отложено', ()] if frozen else [], took)
                dog._collector(0.1)
                self.assertEqual(len(did), 4 * frozen, took)          # и только раз

    def walk(self, start=1000):
        """Сторож с подставными памятью, сборщиком и часами: (сторож, что делал сборщик, память, условия)."""
        dog, _lines = self.dog()
        did, mem, at = [], [start], {'idle': 0.0, 'free': lagwatch.ROOM, 'on': True, 'back': 0}

        def collect(*_a):
            did.append('сборка')
            mem[0] -= at['back']                    # столько памяти сборка вернула
        dog.memory, dog.idle, dog.free = (lambda: mem[0]), (lambda: at['idle']), (lambda: at['free'])
        fake = mock.Mock(callbacks=[], isenabled=lambda: at['on'], get_count=lambda: (10, 0, 0), unfreeze=lambda: did.append('всё'), collect=collect)
        patch = mock.patch.object(lagwatch, 'gc', fake)
        patch.start()
        self.addCleanup(patch.stop)
        dog._base = start
        return dog, did, mem, at

    def test_everything_is_walked_only_when_the_player_is_away(self):
        """Среди отложенного есть мусор, и убирает его одна сборка по всему. Она держит всю программу — у автора 31.12.2026, 14:10, девятнадцать
        секунд между двумя F2, — поэтому идёт только без игрока: сколько бы памяти ни набралось и как бы мало её ни осталось."""
        grown, much, away, room = lagwatch.GROWN, lagwatch.MUCH, lagwatch.AWAY_S + 1, lagwatch.ROOM
        for start, grew, idle, on, free, runs in (
                (100, much, away, True, room, 1), (100, much - 1, away, True, room, 0), (100, much, 1.0, True, room, 0), (100, much, None, True, room, 0),
                (100, much, away, False, room, 0), (100, grown, away, True, room, 0), (100, much, away, True, None, 1), (100, grown, away, True, None, 0),
                (100, grown, away, True, room - 1, 1), (100, grown - 1, away, True, room - 1, 0), (100, grown, 1.0, True, room - 1, 0),
                (100, much * 4, 1.0, True, 100, 0), (100, much * 4, None, True, 0, 0),
                (lagwatch.HEAVY, much, away, True, room, 0), (lagwatch.HEAVY, much, lagwatch.AWAY_S * 4, True, room, 1)):
            what = (start, grew, idle, on, free)
            dog, did, mem, at = self.walk(start)
            at.update(idle=idle, on=on, free=free, back=grew)
            mem[0] += grew
            dog._collector(100.0)
            self.assertEqual(did, ['всё', 'сборка'] * runs, what)
            dog._collector(100.0 + lagwatch.LOOK / 2)             # память смотрим не чаще, чем раз в LOOK
            self.assertEqual(len(did), 2 * runs, what)

    def test_a_walk_that_gave_little_back_is_not_repeated_soon(self):
        """31.12.2026, 14:10: сборка по всему шла 19 с и вернула 183 МБ из 4381 — росла сама программа. Следующая ждёт вдвое большего роста, а
        вернёт много — счёт с начала."""
        dog, did, mem, at = self.walk(100)
        at.update(idle=lagwatch.AWAY_S * 5, back=10)
        now, sizes = 0.0, []
        for _n in range(4):
            before = dog._base
            while len(did) == 2 * len(sizes):
                now += lagwatch.LOOK + 1
                mem[0] += 100
                dog._collector(now)
            sizes.append(mem[0] + 10 - before)
        self.assertEqual(sizes, [lagwatch.MUCH * k for k in (1, 2, 4, 8)])
        at['back'] = lagwatch.MUCH * 8
        mem[0] += lagwatch.MUCH * 8
        dog._collector(now + lagwatch.LOOK * 2)
        self.assertEqual((len(did), dog._times), (10, 1))

    def test_the_time_without_keys_and_mouse_is_known_on_windows(self):
        got = lagwatch.idle_s()
        if sys.platform == 'win32':
            self.assertGreaterEqual(got, 0)
        else:
            self.assertIsNone(got)

    def test_the_free_memory_of_the_computer_is_known_on_windows(self):
        got = lagwatch.free_mb()
        if sys.platform == 'win32':
            self.assertGreater(got, 0)
        else:
            self.assertIsNone(got)

    def test_a_look_at_the_threads_holds_nothing_of_theirs(self):
        """Сторож смотрит, где потоки, десять раз в секунду. Что функция держала в своих переменных, уходит вместе с нею, а не ждёт уборки: среди
        кадров есть и кадр самого сторожа, и словарь кадров в его переменной — кольцо (до 01.01.2027 так копилось по гигабайту за вечер)."""
        class Big(list):
            pass
        dog, _lines = self.dog()
        alive, go, step = [], [True], threading.Event()

        def count():
            big = Big([0] * 10)
            alive.append(weakref.ref(big))
            n = len(alive)
            while go[0] and not (step.is_set() and n == len(alive)):
                sum(range(200))
            step.clear()

        def counting():
            while go[0]:
                count()
        th = threading.Thread(target=counting, name='busy-two')
        on = gc.isenabled()
        gc.disable()
        try:
            th.start()
            for n in range(1, 21):
                deadline = time.monotonic() + 30
                while len(alive) < n or step.is_set():
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.001)
                dog.tick()              # поток — посреди функции
                step.set()              # и она кончается
        finally:
            go[0] = False
            step.set()
            th.join(30)
            dog._last = {}
            left = sum(r() is not None for r in alive)
            if on:
                gc.enable()
        self.assertGreaterEqual(len(alive), 20)
        self.assertEqual(left, 0)

    def test_health_line_counts_the_period_and_starts_a_new_one(self):
        dog, lines = self.dog(health=2.0)
        dog.tick(now=0.0)
        lagwatch._DOGS.append(dog)              # note() — запущенным сторожам
        lagwatch.note('input', 1.5)
        dog.tick(now=1.0)                       # остановка 0,9 с
        for i in range(1, 11):
            dog.tick(now=round(1.0 + 0.1 * i, 1))
        health = [x for x in lines if x.startswith('health: ')]
        self.assertEqual(health, ['health: up 0:00, memory 512 MB, full gc 0 (longest 0.00 s), stalls 1 (longest 0.90 s), '
                                  'slow input 1 (longest 1.5 s)'])
        self.assertEqual(dog.stats['stall'], [0, 0.0])          # новый период

    def test_the_dog_runs_in_its_own_thread_and_stops(self):
        dog, _lines = self.dog(period=0.02)
        dog.start()
        self.assertIn(dog._gc, gc.callbacks)
        time.sleep(0.2)
        dog.stop()
        dog.thread.join(2)
        self.assertFalse(dog.thread.is_alive())
        self.assertNotIn(dog._gc, gc.callbacks)
        self.assertNotIn(dog, lagwatch._DOGS)

    def test_memory_of_the_program_is_known_on_windows(self):
        mem = lagwatch.memory_mb()
        if sys.platform == 'win32':
            self.assertIsInstance(mem, int)
            self.assertGreater(mem, 0)
        else:
            self.assertIsNone(mem)

    def test_a_stall_right_after_a_full_collection_says_so(self):
        """Сторож взял интерпретатор, пока отметка конца сборки ещё шла (её поток — «full gc»): в строке — сборка. Её
        время — от начала отметки до строки: не меньше 0,4 с и не больше, чем прошло до конца шага (на занятой машине
        поток теста между этими строками стоит, и выходит не 0,4x, а 0,5x)."""
        dog, lines = self.dog()
        dog.tick(now=0.0)
        t0 = time.perf_counter() - 0.4
        dog._gc_t0 = t0
        dog.tick(now=0.6)
        spent = time.perf_counter() - t0
        got = re.match(r'stall: the interpreter was busy 0\.50 s \(full gc (\d+\.\d\d) s\); ran: ', lines[0])
        self.assertIsNotNone(got, lines[0])
        self.assertTrue(0.40 <= float(got.group(1)) <= spent + 0.01, (lines[0], spent))     # 0,01 — на округление

    def test_where_names_file_line_and_function_from_the_top(self):
        def inner():
            return lagwatch.where(sys._getframe(), depth=2)
        self.assertRegex(inner(), r'^test_lagwatch\.py:\d+ inner < test_lagwatch\.py:\d+ test_where_names')


if __name__ == '__main__':
    unittest.main()
