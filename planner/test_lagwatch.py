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
