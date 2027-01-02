# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Сторож отзывчивости (разбор «F2 ждёт», шаг 2, 2026-12-10; их слова: «где видано чтобы между нажатием кнопки и
реакцией мы фризим поток?»). Ввод программа принимает сразу (окно «СЧИТАЮ», очередь команд — server.Commands); сторож
пишет в журнал программы, где после этого ждали, — чтобы долгое место в их игре было видно по журналу, а не угадывалось:

- stall — интерпретатор Python не давал работать другим потокам дольше STALL (пока один поток держит интерпретатор,
  остальные стоят): сколько, была ли среди этого полная сборка мусора, где были потоки — ran: те, что с прошлого шага
  сторожа сдвинулись (шли), верхние места в коде; still: те, что стоят на месте (спят или в долгом вызове), верхнее
  место;
- gc — полная сборка мусора дольше GC_NOTE: она останавливает все потоки программы; сколько шла и память программы;
- health — раз в HEALTH: сколько программа работает, её память, сколько было полных сборок и самая долгая, остановок и
  самая долгая, медленных команд ввода (их строки пишет server.Commands, сюда — note) и самая долгая.

Сторож и сам не даёт сборкам быть долгими. Слова автора 31.12.2026 о клавише «Закрыть»: «при закрытии очень странно ждать несколько
секунд» — у него память программы 1,4 ГБ, и сборки шли по 1–2,3 с, четырнадцать за час: каждая заново обходила те же миллионы объектов
(таблицы игры, ответы, предметы состояния). Теперь каждый объект обходят один раз и порцией: набралось PORTION новых или сборка вышла
дольше KEEP — пережившее её сборщик больше не обходит (gc.freeze). Мусор есть и среди отложенного, и его убирает одна сборка по
всему — только без игрока и никогда посреди игры: она держит всю программу, при четырёх гигабайтах — 19 секунд (у автора 31.12.2026,
14:10, между двумя F2: свободной памяти на минуту стало мало из-за чужих программ, и сборка не ждала). Условия: память выросла на MUCH МБ
(свободной у компьютера меньше ROOM — на GROWN) и AWAY_S секунд никто не трогал ни клавиш, ни мыши; памяти больше HEAVY МБ — вчетверо
дольше. Вернула сборка мало — растёт сама программа, а не мусор: следующая ждёт вдвое большего роста.

Строки — по-английски (журнал программы), без имён, текстов и данных игрока: только места в коде (файл:строка функция)
и числа. Строк stall — не чаще раза в QUIET секунд, gc — в GC_QUIET, пропущенные — числом в следующей. Сам сторож дёшев: раз в
PERIOD — один снимок мест потоков (sys._current_frames), без вызовов системы; память программы — раз в HEALTH и у
строки gc."""
import gc
import os
import sys
import threading
import time
from collections import deque

PERIOD = 0.1        # шаг сторожа, с
STALL = 0.3         # сторож ждал интерпретатор сверх шага дольше — строка stall
GC_NOTE = 0.1       # полная сборка мусора дольше — строка gc
KEEP = 0.12         # полная сборка мусора дольше — пережившее её сборщик больше не обходит
PORTION = 100000    # столько новых объектов — порция: пока идёт счёт, сборок нет (craftpath.quiet), и в конце их были бы миллионы. Вдвое больше —
                    # и одна порция останавливала программу до 0,29 с, когда компьютер занят (замер 1.1.2027)
GROWN, MUCH = 400, 1200         # память выросла на столько МБ с прошлой сборки по всему — пора обойти и отложенное: GROWN — когда…
ROOM = 8000         # …свободной памяти у компьютера меньше стольких МБ
AWAY_S = 180.0      # …и только когда игрок столько секунд не трогал ни клавиш, ни мыши
HEAVY = 1500        # памяти больше стольких МБ — такая сборка идёт дольше 6 с: ждать вчетверо дольше
LOOK = 10.0         # память для этого смотрим раз в столько секунд
HEALTH = 600.0      # строка health — раз в 10 минут
QUIET = 5.0         # строк stall — не чаще раза в QUIET секунд
GC_QUIET = 30.0     # строк gc — не чаще раза в GC_QUIET секунд (при счёте «Крафта» долгие сборки идут раз в 1–2 с)
DEPTH = 4           # мест в коде на поток в строке stall
# верхняя функция потока, который ждёт (замок, событие, сокет, окно сервера): такие потоки в строке stall не пишутся
IDLE = frozenset({'wait', 'wait_for', '_wait_for_tstate_lock', 'acquire', 'select', '_select', 'serve_forever',
                  'readinto', 'readline', 'recv_into', 'accept', 'get_request'})
BOOT = frozenset({'run', '_bootstrap', '_bootstrap_inner'})     # кадры запуска потока (threading.py) — не пишутся
KINDS = ('gc', 'stall', 'input')

_DOGS = []          # запущенные сторожа: note() — каждому


def where(frame, depth=DEPTH):
    """Место потока в коде: «файл:строка функция» сверху вниз, не больше depth, через « < » (без кадров запуска потока)."""
    out = []
    while frame is not None and len(out) < depth:
        code = frame.f_code
        name = os.path.basename(code.co_filename)
        if code is Watchdog._gc.__code__:
            out.append('full gc')           # поток в отметке сборщика мусора: сборку запустил он
        elif not (name == 'threading.py' and code.co_name in BOOT):
            out.append('%s:%d %s' % (name, frame.f_lineno or 0, code.co_name))
        frame = frame.f_back
    return ' < '.join(out)


def memory_mb():
    """Память программы (личная, МБ) — None, если узнать нельзя (не Windows, отказ системы)."""
    if sys.platform != 'win32':
        return None
    try:
        import ctypes
        from ctypes import wintypes as w

        class Counters(ctypes.Structure):       # PROCESS_MEMORY_COUNTERS_EX
            _fields_ = [('cb', w.DWORD), ('PageFaultCount', w.DWORD), ('PeakWorkingSetSize', ctypes.c_size_t),
                        ('WorkingSetSize', ctypes.c_size_t), ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                        ('QuotaPagedPoolUsage', ctypes.c_size_t), ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                        ('QuotaNonPagedPoolUsage', ctypes.c_size_t), ('PagefileUsage', ctypes.c_size_t),
                        ('PeakPagefileUsage', ctypes.c_size_t), ('PrivateUsage', ctypes.c_size_t)]
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.GetCurrentProcess.restype = w.HANDLE
        k.K32GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(Counters), w.DWORD]
        k.K32GetProcessMemoryInfo.restype = w.BOOL
        got = Counters()
        got.cb = ctypes.sizeof(Counters)
        if not k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(got), got.cb):
            return None
        return int(round(got.PrivateUsage / 2 ** 20))
    except (OSError, AttributeError, ValueError):
        return None


def free_mb():
    """Свободная память компьютера, МБ, — None, если узнать нельзя (не Windows, отказ системы). Меньшее из двух: настоящей памяти и
    той, что Windows ещё готова обещать программам."""
    if sys.platform != 'win32':
        return None
    try:
        import ctypes
        from ctypes import wintypes as w

        class Status(ctypes.Structure):         # MEMORYSTATUSEX
            _fields_ = [('dwLength', w.DWORD), ('dwMemoryLoad', w.DWORD)] + [(n, ctypes.c_ulonglong) for n in (
                'ullTotalPhys', 'ullAvailPhys', 'ullTotalPageFile', 'ullAvailPageFile', 'ullTotalVirtual', 'ullAvailVirtual',
                'ullAvailExtendedVirtual')]
        got = Status()
        got.dwLength = ctypes.sizeof(Status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(got)):
            return None
        return int(min(got.ullAvailPhys, got.ullAvailPageFile) // 2 ** 20)
    except (OSError, AttributeError, ValueError):
        return None


def idle_s():
    """Сколько секунд игрок не трогает ни клавиш, ни мыши — None, если узнать нельзя (не Windows, отказ системы)."""
    if sys.platform != 'win32':
        return None
    try:
        import ctypes
        from ctypes import wintypes as w

        class LastInput(ctypes.Structure):      # LASTINPUTINFO
            _fields_ = [('cbSize', w.UINT), ('dwTime', w.DWORD)]
        got = LastInput(ctypes.sizeof(LastInput), 0)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(got)):
            return None
        return ((ctypes.windll.kernel32.GetTickCount() - got.dwTime) & 0xFFFFFFFF) / 1000.0
    except (OSError, AttributeError, ValueError):
        return None


def note(kind, seconds):
    """Чужое медленное место (сейчас — команда ввода, kind 'input') — в счёт строки health каждого сторожа."""
    for dog in list(_DOGS):
        dog.count(kind, seconds)


def _span(seconds):
    s = int(seconds)
    return '%d:%02d' % (s // 3600, s % 3600 // 60)


class Watchdog:
    """Сторож: start() — свой поток и отметка в сборщике мусора. say — куда писать строку (журнал программы); clock —
    часы (monotonic); memory — функция памяти программы, МБ. tick(now, frames) — один шаг (для проверок — со своими
    часами и местами потоков)."""

    def __init__(self, say=None, period=PERIOD, stall=STALL, gc_note=GC_NOTE, health=HEALTH, quiet=QUIET,
                 gc_quiet=GC_QUIET, clock=time.monotonic, memory=memory_mb, keep=KEEP, idle=idle_s, free=free_mb):
        self.say = say or (lambda text: print(text, flush=True))
        self.period, self.stall, self.gc_note, self.health = period, stall, gc_note, health
        self.quiet = {'stall': quiet, 'gc': gc_quiet}
        self.clock, self.memory = clock, memory
        self._gcs = deque(maxlen=256)   # (конец по clock, длительность) полных сборок мусора — их пишет сборщик
        self._gc_t0 = None
        self.keep, self.idle, self.free = keep, idle, free
        self._kept = self._own = False  # пережившее долгую сборку отложено — порог сборщику сбросит шаг; сборка своя — в счёт не идёт
        self._base, self._look_at = None, 0.0           # память после прошлой сборки по всему; когда смотреть снова
        self._times = 1                 # во сколько раз больше обычного ждать роста: прошлая сборка по всему вернула мало
        self._lock = threading.Lock()
        self.stats = {k: [0, 0.0] for k in KINDS}       # за период health: сколько, самое долгое
        self.gc_all = [0, 0.0]                           # все полные сборки за период: сколько, самая долгая
        self._said = {}                 # род строки -> (когда сказана, пропущено после неё)
        self._last = {}                 # места потоков на прошлом шаге: ident -> (id кадра, f_lasti, кадр)
        self._t = None
        self.born = None
        self._health_at = None
        self.thread = None
        self.me = None

    # --- запуск ---------------------------------------------------------------------------------------------------

    def start(self):
        if self.thread is not None:
            return self
        self.born = self._t = self.clock()
        self._health_at = self.born + self.health
        gc.callbacks.append(self._gc)
        _DOGS.append(self)
        self.thread = threading.Thread(target=self._run, name='lagwatch', daemon=True)
        self.thread.start()
        return self

    def stop(self):
        """Для проверок: снять отметку в сборщике мусора (поток уйдёт вместе с программой)."""
        if self._gc in gc.callbacks:
            gc.callbacks.remove(self._gc)
        if self in _DOGS:
            _DOGS.remove(self)

    def _run(self):
        self.me = threading.get_ident()
        while self in _DOGS:
            time.sleep(self.period)
            try:
                self.tick()
            except Exception as e:      # noqa: BLE001 — сторож не должен умирать из-за одной ошибки
                self.say('lagwatch: %s' % type(e).__name__)

    def _gc(self, phase, info):
        # Зовёт сам сборщик мусора — в любом потоке посреди любой работы: здесь ни замков, ни журнала (запись в журнал
        # берёт замок файла, который этот поток, может быть, уже держит), только время — в память.
        if info.get('generation') != 2 or self._own:
            return
        if phase == 'start':
            self._gc_t0 = time.perf_counter()
        elif self._gc_t0 is not None:
            took = time.perf_counter() - self._gc_t0
            self._gcs.append((self.clock(), took))
            self._gc_t0 = None
            if took > self.keep:
                gc.freeze()             # миг: списки сборщика только меняют хозяина
                self._kept = True

    # --- счёт ------------------------------------------------------------------------------------------------------

    def count(self, kind, seconds):
        with self._lock:
            got = self.stats.setdefault(kind, [0, 0.0])
            got[0] += 1
            got[1] = max(got[1], seconds)

    def _quietly(self, kind, now, line):
        """Строка рода kind — не чаще раза в свои quiet секунд; пропущенные — числом в следующей."""
        when, skipped = self._said.get(kind, (None, 0))
        if when is not None and now - when < self.quiet.get(kind, QUIET):
            self._said[kind] = (when, skipped + 1)
            return False
        self.say(line + (' (+%d more since the last line)' % skipped if skipped else ''))
        self._said[kind] = (now, 0)
        return True

    # --- шаг -------------------------------------------------------------------------------------------------------

    def tick(self, now=None, frames=None):
        """Один шаг: сколько этот поток сверх своего шага ждал интерпретатор (late > stall — строка stall), полные сборки
        мусора с прошлого шага (дольше gc_note — строка gc), строка health в свой срок."""
        now = self.clock() if now is None else now
        if self._t is None:
            self.born = self._t = now
            self._health_at = now + self.health
        late = now - self._t - self.period
        self._t = now
        fresh = []
        while self._gcs:
            fresh.append(self._gcs.popleft())
        snap = self._snap(frames)
        if late > self.stall:
            self._stalled(late, now, snap, fresh)
        self._last = snap
        for _t, took in fresh:
            self.gc_all[0] += 1
            self.gc_all[1] = max(self.gc_all[1], took)
            if took > self.gc_note:
                self.count('gc', took)
                mem = self.memory() if self.memory else None
                self._quietly('gc', now, 'gc: full collection %.2f s%s' % (
                    took, ', memory %d MB' % mem if mem is not None else ''))
        self._collector(now)
        if now >= self._health_at:
            self._healthy(now)

    def _aside(self):
        """Новые объекты обойти один раз и отложить. Последняя сборка — по пустым спискам, миг: без неё сборщик ждал бы, пока нового
        наберётся с четверть прежнего, а прежнее — миллионы, и следующая полная снова была бы долгой."""
        self._own = True
        try:
            gc.collect(0)
            gc.freeze()
            gc.collect()
        finally:
            self._own = False

    def _collector(self, now):
        """Порция новых объектов — и, когда память выросла, а игрок отошёл, сборка по всему."""
        if self._kept or gc.get_count()[0] > PORTION:
            self._kept = False
            self._aside()
        if self.memory is None or now < self._look_at or not gc.isenabled():
            return
        self._look_at = now + LOOK
        mem = self.memory()
        if mem is None:
            return
        if self._base is None:
            self._base = mem
        elif self._due(mem - self._base, mem):
            gc.unfreeze()
            gc.collect()                # долгая: пережившее отложит отметка сборщика (_gc)
            was, self._base = self._base, self.memory()
            self._times = 1 if (mem - self._base) * 3 >= mem - was else min(self._times * 2, 8)

    def _due(self, grew, mem):
        """Пора ли обойти и отложенное: память программы mem МБ, с прошлой сборки по всему она выросла на grew."""
        free = self.free()
        if grew < (GROWN if free is not None and free < ROOM else MUCH) * self._times:
            return False
        return (self.idle() or 0) >= AWAY_S * (4 if mem > HEAVY else 1)

    def _snap(self, frames=None):
        frames = sys._current_frames() if frames is None else frames
        me = threading.get_ident() if self.me is None else self.me
        snap = {tid: (id(f), f.f_lasti, f) for tid, f in frames.items() if tid != me and f is not None}
        del frames          # среди кадров есть и этот: словарь в его переменной — кольцо, и кадры всех потоков остались бы в памяти со всем, что считали
        return snap

    def _stalled(self, late, now, snap, fresh):
        names = {t.ident: t.name for t in threading.enumerate()}
        ran, still = [], []
        for tid, (fid, lasti, frame) in sorted(snap.items(), key=lambda kv: names.get(kv[0], '')):
            if frame.f_code.co_name in IDLE:
                continue
            was = self._last.get(tid)
            name = names.get(tid, 'thread %d' % tid)
            if was is None or was[0] != fid or was[1] != lasti:
                ran.append('%s %s' % (name, where(frame)))
            else:
                still.append('%s %s' % (name, where(frame, 1)))
        took = [d for _t, d in fresh]
        t0 = self._gc_t0
        if t0 is not None:      # сборка уже прошла, а её отметка конца ещё идёт: сторож взял интерпретатор посреди неё
            took.append(time.perf_counter() - t0)
        self.count('stall', late)
        self._quietly('stall', now, 'stall: the interpreter was busy %.2f s%s; ran: %s; still: %s' % (
            late, ' (full gc %.2f s)' % sum(took) if took else '', '; '.join(ran) or '-', '; '.join(still) or '-'))

    def _healthy(self, now):
        with self._lock:
            stats = {k: list(v) for k, v in self.stats.items()}
            self.stats = {k: [0, 0.0] for k in KINDS}
        gcs, self.gc_all = self.gc_all, [0, 0.0]
        mem = self.memory() if self.memory else None
        self.say('health: up %s, memory %s, full gc %d (longest %.2f s), stalls %d (longest %.2f s), '
                 'slow input %d (longest %.1f s)' % (
                     _span(now - (self.born or now)), '%d MB' % mem if mem is not None else '-',
                     gcs[0], gcs[1], stats['stall'][0], stats['stall'][1], stats['input'][0], stats['input'][1]))
        self._health_at = now + self.health
