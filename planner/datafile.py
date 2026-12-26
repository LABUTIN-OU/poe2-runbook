# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Файлы данных самой программы — каталог игры, деревья, справочники, рамки и петли, переводы: занятый файл — это не «данных нет».

Сразу после обновления файлы держит антивирус, при копировании и в облачной папке — другая программа: секунду они есть, но не читаются. Такой
миг запоминался как «данных нет» до перезапуска, и без слова пропадали удары боссов, урон героя, уровни и награды из журнала игры. Правило — то
же, что у файлов со словами игрока (keepfile):

  файла нет — нет и данных: так бывает в папке данных постарше, где этой части ещё не было;
  файл есть, но не читается (held) — «не знаю», а не «нет»: не запоминается ничего, работает прочитанное раньше, а файл прочтётся при следующем
      обращении;
  файл испорчен (BROKEN) — сам он не исправится: запоминается, пока файл не сменится.

Ответы страниц и окна F2 ждут один общий замок, поэтому занятый файл не читается на каждый запрос: сразу после первой неудачи — ещё раз, дальше —
не чаще раза в PAUSE, а между попытками отказ отвечается без диска. Цикл программы (App.data_again) пробует такие файлы сам и без замка (again);
что отпустили, лежит в freed: посчитанное без этого файла программа считает заново. Файл занят дольше LONG — о нём говорит страница."""
import collections
import contextlib
import gzip
import json
import os
import time
import zlib
from pathlib import Path

PAUSE = 0.4         # с: занятый файл читают не чаще
SLOW = 0.05         # с: отказ, которого ждали дольше (облачная папка), — следующая попытка не раньше, чем через десять таких ожиданий
LONG = 3.0          # с: столько занятого файла просто ждут; дольше — страница говорит о нём, а ответ, который его ждал, уходит без него
PATIENCE = 2.0      # с: столько всего ждут файлы, без которых не начать (Patient)
STEP = 0.1          # с: и пробуют их через столько
BROKEN = (gzip.BadGzipFile, zlib.error, EOFError, ValueError, KeyError, TypeError, IndexError, AttributeError)

Wait = collections.namedtuple('Wait', 'since after times trouble')      # с какого времени занят, раньше какого не пробовать, неудач подряд, отказ
_waits = {}         # путь -> Wait
freed = []          # пути, которые отпустили, по порядку: каждый App помнит, докуда этот список прочёл
clock, sleep = time.monotonic, time.sleep       # свои имена: проверки ставят сюда свои часы


def held(trouble):
    """Файл держит другая программа: он есть, но не читается. Испорченный архив для Python — тоже OSError, но он прочитан."""
    return isinstance(trouble, OSError) and not isinstance(trouble, (FileNotFoundError, gzip.BadGzipFile))


def missed(path, trouble, took=0.0, since=None):
    """Файл path не прочитан: занятый ждёт следующей попытки, пропавшего ждать нечего. took — сколько ждали отказа; since — с какого времени он не
    даётся, если пробовали уже не раз."""
    if not held(trouble):
        return done(path)
    now, was = clock(), _waits.get(str(path))
    times = was.times + 1 if was else 1
    pause = max(PAUSE if times > 1 else 0.0, 10 * took if took > SLOW else 0.0)
    _waits[str(path)] = Wait(was.since if was else now if since is None else since, now + pause, times,
                             (trouble.errno, trouble.strerror, str(path)))


def done(path):
    """Файл path прочитан, или его больше нет: ждать нечего."""
    if _waits.pop(str(path), None) is not None:
        freed.append(str(path))


def _take(path):
    began = clock()
    try:
        body = Path(path).read_bytes()
    except OSError as e:
        missed(path, e, clock() - began)
        raise
    done(path)
    return body


def raw(path):
    """Содержимое файла данных. Нет его — FileNotFoundError; есть, но не читается — другое OSError (held), и до следующей попытки оно же, без диска."""
    wait = _waits.get(str(path)) if _waits else None
    if wait is not None and clock() < wait.after:
        raise OSError(*wait.trouble)
    return _take(path)


def plain(body):
    return json.loads(body.decode('utf-8'))


def packed(body):
    return json.loads(gzip.decompress(body).decode('utf-8'))


def read(path, parse=plain):
    """Разобранный файл данных: (данные, True). Файла нет или он испорчен — (None, True); занят — (None, False): этого не запоминают."""
    try:
        return parse(raw(path)), True
    except BROKEN:
        return None, True
    except OSError as e:
        return None, not held(e)


def load(store, path, parse):
    """Разобранный файл данных из памяти store, а нет его там или он сменился (время, размер) — с диска. Файла нет или он испорчен — None; занят —
    прочитанное раньше."""
    key, hit = str(path), store.get(str(path))
    try:
        st = os.stat(path)
    except OSError as e:
        missed(path, e)
        return hit[1] if hit and held(e) else None
    stamp = (st.st_mtime_ns, st.st_size)        # до чтения: сменят файл после него — следующее обращение прочтёт новый
    if hit is None or hit[0] != stamp:
        data, sure = read(path, parse)
        if not sure:
            return hit[1] if hit else None
        hit = store[key] = (stamp, data)
    return hit[1]


class Patient:
    """Чтение того, без чего не начать (каталог при запуске, сама страница): занятый файл — ещё раз через STEP, но на все файлы вместе не дольше limit
    секунд. note — не вышло: файл встаёт в очередь (missed), и цикл программы дождётся его."""

    def __init__(self, limit=PATIENCE, note=False):
        self.left, self.note = limit, note

    def __call__(self, path):
        began = clock()
        while True:
            tried = clock()
            try:
                body = Path(path).read_bytes()
                break
            except OSError as e:
                if not held(e) or self.left <= 0:
                    if self.note:
                        missed(path, e, since=began)
                    raise
            sleep(STEP)
            self.left -= max(STEP, clock() - tried)         # и сам отказ бывает долгим (облачная папка)
        if self.note:
            done(path)
        return body


def _at(path):
    """Ожидания: файла path или файлов из папки path; None — все."""
    if not _waits:
        return []
    top = None if path is None else str(path)
    return [(p, w) for p, w in sorted(_waits.copy().items()) if top is None or p == top or p.startswith(top + os.sep)]


def busy(over=0.0):
    """Файлы, которые не читаются уже over секунд или дольше: [(путь, отказ)]."""
    now = clock()
    return [(p, OSError(*w.trouble)) for p, w in _at(None) if now - w.since >= over]


def waits(path):
    """Занят ли файл path (или какой-то файл из папки path)."""
    return bool(_at(path))


def paused(path):
    """Занят, и пробовать его ещё рано."""
    now = clock()
    return any(now < w.after for _, w in _at(path))


def soon(path=None, since=None):
    """Есть ли занятый файл (path — он или файл из этой папки), которого ещё ждут (LONG): ответ, посчитанный без него, страница спросит снова.
    since — сколько файлов уже отпустили (len(freed)), когда ответ начали считать: отпустили с тех пор ещё — ответ мог их не застать."""
    now = clock()
    return since not in (None, len(freed)) or any(now - w.since < LONG for _, w in _at(path))


def again():
    """Занятые файлы — ещё раз: зовёт цикл программы, без её замка."""
    for path, wait in _waits.copy().items():
        if clock() >= wait.after:
            with contextlib.suppress(OSError):
                _take(path)
