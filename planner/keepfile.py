# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Файлы со словами игрока — так, чтобы сказанное не пропало.

Отметки и надетое героя, его план, кем сейчас играют, погибшие, атлас, настройки программы: игра этого в лог не пишет, взять это больше негде.
Все такие файлы читаются и пишутся здесь, по трём правилам:

  непрочитанный файл не перезаписывается. Его держит другая программа (антивирус, копирование, облако) — слова берутся из копии, новое ложится
      рядом, а когда файл отпустят, прибавляется к тому, что в нём (join). Занято то, что лежит рядом, — тоже «не знаю», а не «нет»: непрочитанную
      копию и непрочитанное отложенное не стирает ничто;
      Файла не было, а теперь он есть (папка с данными вернулась) — он тоже не прочитан;
  испорченный файл не стирается. После отключения питания файл бывает из одних нулей — он отставляется, слова берутся из копии. Программа его
      уже читала — остаются те, что у неё в памяти: копия бывает старше;
  о пропавшем говорится: Kept.lost — с какого времени сказанного нет (App.lost: пока игрок не прочтёт).

Рядом с «имя.json» лежат:
  имя.json.copy        — слова игрока, записанные на диск до конца (fsync): отключение питания их не портит (Copies);
  имя.json.wait        — отложенное: сказанное, пока файл не давался, {was — слова, с которых программа начинала, now — они же с новым}. Не даётся
                         и оно — новое ложится в следующее, имя.json.wait-2, и так далее (parts);
  имя.json.bad-<время> — испорченный файл, каким он был.
На .json ни одно из этих имён не кончается: за файл героя их не примет ни эта программа, ни прежняя, ни «Разбор».

Отложенное читается по порядку, более позднее поверх раннего, и по порядку же убирается, когда всё уже в файле. Поэтому пока рядом лежит хоть одно,
новое ложится сначала в последнее из них, а потом в файл: иначе при следующем запуске старое, которое не дали убрать, легло бы поверх нового."""
import contextlib
import json
import os
import re
import threading
import time
from pathlib import Path

import i18n

COPY, WAIT, BAD = '.copy', '.wait', '.bad-'
RE_WAIT = re.compile(re.escape(WAIT) + r'(?:-(\d+))?$')
SECOND_LOOK = 0.1       # с: файл прочёлся испорченным — через столько ещё раз: другая программа могла как раз его писать
SLACK = 2.0             # с: копия старше файла не больше чем на столько — сделана вместе с ним
PAUSES = (0.5, 30.0)    # с: не записалось — через сколько ещё раз: сначала так, потом вдвое реже, но не реже второго числа
_NONE = object()


def beside(path, end):
    return Path(path).with_name(Path(path).name + end)


def dump(data):
    return json.dumps(data, ensure_ascii=False, indent=1)


def read(path, kind):
    """Что в файле: словарь или список (kind). Файла нет — FileNotFoundError, не прочесть — OSError, в нём не то, что пишет программа (обрыв, одни
    нули), — ValueError."""
    try:
        data = json.loads(Path(path).read_bytes().decode('utf-8-sig'))
    except RecursionError:
        raise ValueError('nested too deep')
    if not isinstance(data, kind):
        raise ValueError('%s where %s belongs' % (type(data).__name__, kind.__name__))
    return data


def steady(path, kind):
    """read; испорченное — ещё раз, чуть погодя: другая программа могла как раз его писать."""
    try:
        return read(path, kind)
    except ValueError:
        time.sleep(SECOND_LOOK)
        return read(path, kind)


def put(path, text, sure=False):
    """Пишет файл целиком: сначала рядом, потом подменой. sure — дописать до самого диска, прежде чем подменить."""
    path = Path(path)
    tmp = beside(path, '.tmp')
    if not sure:                    # копия и отложенное ложатся рядом с файлом: его папка уже есть
        path.parent.mkdir(parents=True, exist_ok=True)
    with open(tmp, 'wb') as f:
        f.write(text.encode('utf-8'))
        if sure:
            f.flush()
            os.fsync(f.fileno())
    try:
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def _said_at(ts):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts or 0))


def _time(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def held(trouble):
    """Файл держит другая программа: он есть, но не читается."""
    return isinstance(trouble, OSError) and not isinstance(trouble, FileNotFoundError)


def look(path, kind, copy=True):
    """Слова файла и что с ним не так: (слова, None) — прочитан. Иначе слова — из копии (None — нет и её), а вторым — исключение: FileNotFoundError —
    файла нет, другое OSError — занят он или, если слов в нём нет, его копия; ValueError — испорчен. copy=False — без копии: только он сам."""
    try:
        return steady(path, kind), None
    except (OSError, ValueError) as e:
        trouble = e
    if not copy:
        return None, trouble
    try:
        return read(beside(path, COPY), kind), trouble
    except (FileNotFoundError, ValueError):
        return None, trouble
    except OSError as e:
        return None, trouble if held(trouble) else e


def _number(part):
    return int(RE_WAIT.search(part.name)[1] or 1)


def _news(part):
    try:
        got = steady(part, dict)
        return dump(got['was']), dump(got['now'])
    except FileNotFoundError:
        return None
    except OSError as e:
        return e
    except (ValueError, KeyError):
        return ()


def parts(path, known=None):
    """Отложенное рядом с файлом, по порядку: [(файл, что в нём)]. В нём — (было, стало) текстами; () — испорчено; OSError — его держит другая
    программа. known — что уже известно, {файл: что в нём}: этого не перечитывает."""
    path, known = Path(path), known or {}
    try:
        names = os.listdir(path.parent)
    except FileNotFoundError:
        return []
    except OSError as e:
        return [(beside(path, WAIT), e)]
    found = sorted((path.with_name(n) for n in names if n.startswith(path.name + WAIT) and RE_WAIT.search(n)), key=_number)
    return [(part, news) for part, news in ((p, known[p] if p in known else _news(p)) for p in found) if news is not None]


def join(was, now, theirs, deep=2):
    """Слова файла theirs и то, чем now отличается от was: чего игрок не трогал — как в файле, новое и снятое — как сказал он.
    Журнал (список) прирастает записями, словарь — ключами: до двух в глубину (deep), дальше запись — целое."""
    if now == was:
        return theirs
    if deep and isinstance(now, dict) and isinstance(theirs, dict):
        was = was if isinstance(was, dict) else {}
        out = {}
        for k in [*theirs, *(k for k in now if k not in theirs)]:
            if k in now and now[k] != was.get(k, _NONE):
                out[k] = join(was.get(k, _NONE), now[k], theirs[k], deep - 1) if k in theirs else now[k]
            elif k in theirs and not (k in was and k not in now):
                out[k] = theirs[k]
        return out
    if deep and isinstance(now, list) and isinstance(theirs, list):
        was = was if isinstance(was, list) else []
        return [x for x in theirs if x in now or x not in was] + [x for x in now if x not in was and x not in theirs]
    return now


def peek(path, kind):
    """Слова файла, который программа не ведёт (разбор другого героя): (слова или None, точно ли). Не точно — занято: спросить ещё раз."""
    words, trouble = look(path, kind)
    near = parts(path)
    for _, news in near:
        if isinstance(news, tuple) and news:
            was, now = map(json.loads, news)
            words = now if words is None else join(was, now, words)
    return words, not held(trouble) and not any(isinstance(news, OSError) for _, news in near)


class Copies:
    """Пишет копии слов игрока. Дописать файл до самого диска долго: замер 25.12.2026 на быстром SSD — обычно 3 мс, но бывало и 91, а на старом
    диске под загрузку игры — сотни. Слова же пишутся по нажатию, под замком программы. Поэтому у программы копии пишет свой поток (apart), а
    нажатие его не ждёт; без него (проверки) — сразу. Перед выходом программа ждёт их сама (flush): поток с ней и кончается."""

    def __init__(self):
        self.apart = False
        self._todo = {}         # копия -> её текст
        self._last = {}         # копия -> что в ней уже лежит
        self._cv = threading.Condition()
        self._thread = None
        self._told = set()      # о каких копиях журнал уже знает, что они не пишутся
        self._pause = PAUSES[0]

    def put(self, path, text):
        """-> записана ли (своим потоком — запишется)."""
        if not self.apart:
            return self._write(path, text)
        with self._cv:
            self._todo[path] = text
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name='copies', daemon=True)
                self._thread.start()
            self._cv.notify_all()
        return True

    def flush(self, timeout=10.0):
        """Ждёт, пока всё запишется. -> записалось ли."""
        with self._cv:
            return self._cv.wait_for(lambda: not self._todo, timeout)

    def _write(self, path, text):
        try:
            if self._last.get(path) != text or not self._mark(path):
                put(path, text, sure=True)
                self._last[path] = text
        except FileNotFoundError:
            pass                # папки забегов уже нет: копия не нужна
        except OSError as e:
            if path not in self._told:
                self._told.add(path)
                i18n.say('kept file %s: not written (%s: %s)' % (Path(path).name, type(e).__name__, e))
            return False
        self._told.discard(path)
        return True

    def _mark(self, path):
        """Слова прежние, но записаны снова: копия верна и на это время. -> на месте ли она."""
        try:
            with open(path, 'rb+') as f:
                os.utime(path)
                os.fsync(f.fileno())
            return True
        except FileNotFoundError:
            return False

    def _run(self):
        while True:
            with self._cv:
                self._cv.wait_for(lambda: self._todo)
                path, text = next(iter(self._todo.items()))
            done = self._write(path, text)
            with self._cv:
                if self._todo[path] is text:                # пока писалась, новых слов не прибавилось
                    del self._todo[path]
                    if not done:
                        self._todo[path] = text             # не далась — в конец очереди
                self._cv.notify_all()
            if done:
                self._pause = PAUSES[0]
            else:
                time.sleep(self._pause)
                self._pause = min(self._pause * 2, PAUSES[1])


copies = Copies()


class Kept:
    """Один файл со словами игрока, который программа ведёт. kind — что в нём: dict или list; take(слова) кладёт их в память, give() отдаёт то, что в
    памяти, — только сказанное: чего программа ещё не знает (лог не прочитан), того в нём быть не должно, иначе одно и то же слово до перезапуска и
    после — разное; more() — что ещё лежит в файле, но словами игрока не является (события лога, снимок плана: их программа соберёт и сама); late() —
    слова прочлись позже, чем понадобились: пересчитать, что на них стоит. Всё, кроме again, зовётся под замком программы."""

    def __init__(self, path, kind, take, give, more=None, late=None):
        self.path, self.kind, self.take, self.give, self.more, self.late = Path(path), kind, take, give, more, late
        self.safe = None        # слова (текстом), которые уже на диске, в файле или рядом
        self._owed = None       # новое, которое не записалось никуда: (было, стало) — см. _was
        self.busy = None        # файл или то, что рядом, не прочитаны: что ответила Windows
        self.stuck = None       # файл не записан: что ответила Windows
        self.failed = None      # новое не записалось и рядом: оно только в памяти
        self.blind = False      # файл не прочитан, и рядом ничего нет: сказанного раньше программа пока не знает
        self.lost = None        # сказанное пропало: с этого времени; 0 — всё, что было
        self._base = None       # слова (текстом), поверх которых в памяти лежит сказанное: из файла, а не прочитан он — из копии. None — не нашлось ничего
        self._sure = False      # они из самого файла: программа его прочла или записала
        self._absent = []       # файла не было, когда программа его искала: он и то из лежащего рядом, чего не было тоже
        self._parts = []        # отложенное рядом (parts)
        self._pause = PAUSES[0]
        self._next = 0.0

    def text(self):
        return dump(self.give())

    def hand(self, take, give, more):
        """Слова теперь держит другой объект программы (лог перечитан, герой собран заново): они переходят к нему такими, какими записаны, а чего на диске
        ещё нет — из памяти. А файл читается ещё раз."""
        words = self.safe if self._owed is None else self.text()
        self.take, self.give, self.more = take, give, more
        take(json.loads(words))
        self.load()

    def load(self, seen=None, near=None):
        """Читает файл и отложенное рядом, слова кладёт в память. Занятого не ждёт: прочтёт again. Зовут и второй раз, когда угодно: того, что есть только
        в памяти, он не теряет. seen и near — файл (look) и отложенное (_near) уже прочитаны."""
        words, trouble = seen or self._look()
        away = trouble is not None and not held(trouble)            # файла нет, или он испорчен
        known = self._base is not None                              # что было сказано до запуска, программа уже читала: память новее копии
        if away and known:
            with contextlib.suppress(OSError, ValueError):
                words = read(beside(self.path, COPY), self.kind)    # сколько из этого знает и следующий запуск
        if isinstance(trouble, ValueError):
            trouble = self._set_aside(trouble, words is not None)
        elif away:
            copy_at = _time(beside(self.path, COPY))
            if copy_at is not None:
                i18n.say('kept file %s: missing, %s' % (self.path.name, 'its words are in memory' if known else
                                                        'the copy is broken' if words is None else 'the copy is of %s' % _said_at(copy_at)))
                if not known and words is None:
                    self._lose(0)
            trouble = None
        if trouble is None and words is None:
            with contextlib.suppress(OSError):          # испорчена и копия: отставляется тоже, чтобы о пропаже говорилось один раз
                os.rename(beside(self.path, COPY), self._bad())
        near, solved = self._near() if near is None else near, trouble is None
        if solved:
            trouble = next((news for _, news in near if isinstance(news, OSError)), None)
        if trouble is not None and self.busy is None:
            i18n.say('kept file %s: busy, it will be read later (%s: %s)' % (self.path.name, type(trouble).__name__, trouble))
        self.busy = trouble
        if trouble is not None and self.safe is not None and (seen is None or self._sure):
            return              # что в файле, программа уже знает — с тем и остаётся
        now = None if self.safe is None else self.text()
        said = now and (self._was(now), now)                        # сказанное, которого на диске ещё нет
        if any(x == () and (part, x) not in self._parts for part, x in near):
            self._lose(_time(self.path) or _time(beside(self.path, COPY)) or 0)
            i18n.say('kept file %s: the news beside it is broken' % self.path.name)
        news = [x for _, x in near if isinstance(x, tuple) and x]
        disk = words if words is not None else json.loads(news[0][0]) if news else self.kind()
        base = json.loads(self._base) if away and known else disk
        self._parts = near
        if trouble is None:
            self.blind = False
            self._absent = [self.path, *(p for p in (beside(self.path, COPY), beside(self.path, WAIT)) if not os.path.exists(p))] if away else []
        elif self.safe is None:
            self.blind = words is None and not news
        self._lay(disk, news)
        self.safe, self._owed = self.text(), None                   # это прочтёт следующий запуск, если больше ничего не запишется
        text = self._lay(base, news)
        self._base = text if known or words is not None or news else None
        self._sure = self._sure or solved and not away
        if said:
            self.add(*said)
        if away:                # файл ещё может вернуться, и тогда в нём то, что было: новым считается и то, что от этого отличается
            now, safe = self.text(), self.safe
            self._owed = dump(join(json.loads(now), json.loads(said[0]), json.loads(safe))) if said else safe, now
        if trouble is None:
            if near or away and words is not None or self.text() != self.safe:
                self.save()
            else:
                self.stuck = self.failed = None         # всё сказанное в файле и так

    def _look(self):
        return look(self.path, self.kind, copy=self._base is None)

    def _lay(self, words, news):
        """Кладёт в память words, а поверх — отложенное. -> words, какими их держит программа (текстом)."""
        self.take(words)
        text = self.text()
        for x in news:
            self.add(*x)
        return text

    def _near(self, found=None):
        """Отложенное рядом: что нашлось на диске (found — уже искали), а в том, что программа читала или клала сама, — что она помнит."""
        known = {part: news for part, news in self._parts if isinstance(news, tuple)}
        found = parts(self.path, known) if found is None else found
        return sorted({**dict(found), **known}.items(), key=lambda x: _number(x[0]))

    def add(self, was, now):
        """Прибавляет к памяти то, чем now отличается от was (тексты)."""
        self.take(join(json.loads(was), json.loads(now), json.loads(self.text())))

    def _was(self, words):
        """Слова, от которых words отличаются всем, что игрок трогал и чего на диске ещё нет, — даже если последним словом он вернул прежнее: файл,
        который программа не прочла, может помнить другое."""
        if self._owed is None:
            return self.safe
        was, now = self._owed
        return dump(join(json.loads(words), json.loads(now), json.loads(was)))

    def _lose(self, since):
        self.lost = since if self.lost is None else min(since, self.lost)

    def _bad(self):
        """Имя, под которым отставляется испорченное."""
        name = BAD + time.strftime('%Y%m%d-%H%M%S')
        bad, n = beside(self.path, name), 1
        while bad.exists():
            n += 1
            bad = beside(self.path, '%s-%d' % (name, n))
        return bad

    def _set_aside(self, trouble, copied):
        """Испорченный файл — под другим именем, каким он был. Не дался — он занят: что ответила Windows."""
        at, bad = _time(self.path), self._bad()
        try:
            os.rename(self.path, bad)
        except OSError as e:
            return e
        copy_at = (_time(beside(self.path, COPY)) if copied else None) or 0
        if not self._sure and (not copied or (at and copy_at < at - SLACK)):
            self._lose(copy_at)
        i18n.say('kept file %s: broken (%s), set aside as %s; %s' % (
            self.path.name, trouble, bad.name, 'its words are in memory' if self._sure else
            'the copy is of %s' % _said_at(copy_at) if copied else 'no copy'))
        return None

    def save(self):
        """Пишет память в файл. Не прочитан он или не даётся — новое ложится рядом и переживёт перезапуск. -> записано ли."""
        words = self.text()
        if self._came():
            self._unread()
        if (self.busy is not None or self._parts) and not self._apart(words):
            if self.busy is None:
                self._stick(self.failed)    # рядом старое, а новое к нему не легло: в файл новому нельзя, старое легло бы поверх него
            return False
        if self.busy is not None:
            return True
        whole = words if self.more is None else words[:-1].rstrip() + ',' + dump(self.more())[1:]
        try:
            put(self.path, whole)
        except OSError as e:
            self._stick(e)
            return self._apart(words)
        if self.stuck is not None:
            i18n.say('kept file %s: written' % self.path.name)
        self.safe = self._base = words
        self._owed, self.stuck, self.failed, self._sure, self._absent = None, None, None, True, []
        self._sweep()
        copies.put(beside(self.path, COPY), words)
        return True

    def _came(self):
        """Файла не было, когда программа его искала, а теперь есть он, его копия или отложенное: вернулась папка с данными."""
        return self.busy is None and any(map(os.path.exists, self._absent))

    def _unread(self):
        self.busy = FileExistsError('it was not there before')
        i18n.say('kept file %s: it is back, it will be read' % self.path.name)

    def _stick(self, e):
        if self.stuck is None:
            i18n.say('kept file %s: not written (%s: %s)' % (self.path.name, type(e).__name__, e))
            self._later(PAUSES[0])
        self.stuck = e

    def _later(self, pause):
        self._pause = min(pause, PAUSES[1])
        self._next = time.monotonic() + self._pause

    def _apart(self, words):
        """Новое — рядом с файлом: в последнее отложенное, а не даётся оно — в следующее. -> всё ли сказанное на диске."""
        base = self._was(words)
        if words == base:
            self.failed = None
            return True
        at, news = len(self._parts), self._parts[-1][1] if self._parts else ()
        ways = [(at, self._next_part(), base)]
        if isinstance(news, tuple) and news:        # «было» — и для того, что легло сюда раньше, и для нового
            new, old, safe, was, now = map(json.loads, (words, base, self.safe, *news))
            ways.insert(0, (at - 1, self._parts[-1][0], dump(join(new, old, join(now, was, safe)))))
        for at, part, was in ways:
            try:
                put(part, '{"was": %s,\n"now": %s}' % (was, words), sure=True)
            except OSError as e:
                trouble = e
            else:
                self._parts[at:] = [(part, (was, words))]
                self.safe, self._owed, self.failed = words, None, None
                return True
        self._owed = base, words
        if self.failed is None:
            i18n.say('kept file %s: the news is not written either (%s: %s)' % (self.path.name, type(trouble).__name__, trouble))
            self._later(PAUSES[0])
        self.failed = trouble
        return False

    def _next_part(self):
        n = _number(self._parts[-1][0]) if self._parts else 0
        while True:
            n += 1
            part = beside(self.path, WAIT + ('-%d' % n if n > 1 else ''))
            if not part.exists():
                return part

    def _sweep(self):
        """Отложенное уже в файле — убирается по порядку. Не даётся — остаётся и всё, что после него: уберёт следующая запись."""
        while self._parts:
            part, news = self._parts[0]
            try:
                part.unlink(missing_ok=True) if news else os.rename(part, self._bad())
            except OSError:
                return
            del self._parts[0]

    def again(self, lock):
        """Ещё раз — файл, который не прочитан или не записан. Зовёт цикл программы БЕЗ её замка lock: занятый файл отвечает долго, а ввод игрока ждать не
        должен. -> узнала ли программа новое."""
        if self._came():
            with lock:
                if self._absent and self.busy is None:
                    self._unread()
        if self.busy is None:
            self._retry(lock)
            return False
        seen = self._look()
        near = [] if held(seen[1]) else parts(self.path, {p: news for p, news in list(self._parts) if isinstance(news, tuple)})
        if held(seen[1]) or any(isinstance(news, OSError) for _, news in near):
            self._retry(lock)
            return False
        with lock:
            if self.busy is None:
                return False
            before, blind = self.text(), self.blind
            self.load(seen, self._near(near))       # пока файлы читались, рядом могло лечь новое
            if self.busy is not None:
                return False
            i18n.say('kept file %s: read' % self.path.name)
            fresh = blind or self.text() != before
            if fresh and self.late:
                self.late()
            return fresh

    def _retry(self, lock):
        """Не записалось в файл или не записалось никуда — ещё раз, всё реже и реже."""
        if (self.stuck is None and self.failed is None) or time.monotonic() < self._next:
            return
        with lock:
            if self.stuck is not None or self.failed is not None:
                self.save()
            self._later(self._pause * 2)
