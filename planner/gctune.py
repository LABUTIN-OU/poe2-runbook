# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Предел памяти ответов одного состояния программы (задание 37: «подлагивания» окна).

Копия предмета состояния программы не меняет (App._bump(copy=True)): память ответов одного состояния — свои памяти Desk
окна (паспорта предметов, итоги героя на наборы паспортов), память его ядра (_grow_mem) и ядер (_parts), подписи
предметов (craftcore._SIG), решения шагов модуля пути (craftpath._STEP, когда он в работе) — растёт с каждой копией без
предела. Полная сборка мусора идёт по всем объектам под сборщиком: на 1000 копий подряд со счётом пути — 8 млн
объектов, сборка до 3 с, и приходит она сама — окно ждёт.

Одна правка, одна строка (вставляет сессия, что ведёт server.py): after_copy(app) — в конце App.take_copy. Растущих
записей состояния больше LIMIT — очистить их на месте: состояние программы, страница «Крафт» и её таблицы не трогаются,
окно просто считается заново (ответы те же — меняется только время). Памяти craftdesk._DEAR и _KEEP_FIRST (без своего
предела) — не больше SIDE записей, как _CHEAP. Порядок сборок сборщика мусора не меняется."""
import sys

import craftcore
import craftdesk

# растущих записей состояния: больше — очистка на месте (замер задания 37: раз в 55–65 копий). Было 30 тысяч: предметы, что ядро
# собрало, и виды предметов (Core._made, Desk._kin) — тоже записи, а объектов на запись вдвое меньше: строки у предметов общие
LIMIT = 40000
SIDE = 512              # craftdesk._DEAR и _KEEP_FIRST: больше — очистка, как у _CHEAP
DESK = ('_pp', '_bare', '_htot', '_six', '_mpp', '_hlast', '_kin')     # свои памяти Desk, что растут с каждым предметом
PATH = ('_STEP',)       # память модуля пути (craftpath), что растёт между предметами: решения ядра на шагах путей
# craftpath._PATH — готовые ответы пути, свой предел 256 записей (как у _CHEAP): её очистка заставила бы повторную копию
# того же предмета считать путь заново (до 5 с), а полную сборку не укоротила бы (меньше 3 тысяч объектов)


def _desks(app):
    """Desk окна каждого языка (App._desks: язык -> (состояние, Desk, …)) и их копии руки (Desk.for_gone) — без
    повторов."""
    out, seen = [], set()
    for got in list((getattr(app, '_desks', None) or {}).values()):
        desk = got[1] if isinstance(got, tuple) and len(got) > 1 else None
        for d in [desk] + list((getattr(desk, '_gone', None) or {}).values()):
            if d is not None and id(d) not in seen:
                seen.add(id(d))
                out.append(d)
    return out


def _cores(desks):
    """Ядра этих Desk: своё, копий руки и ядро мира после «Нужд» (Desk.after_core) — без повторов."""
    out, seen = [], set()
    for d in desks:
        for c in (getattr(d, 'core', None), getattr(d, '_core_after', None)):
            if c is not None and id(c) not in seen:
                seen.add(id(c))
                out.append(c)
    return out


def _caches(app):
    """Словари памяти ответов состояния (App._grow_mem: память ядра 'core' и памяти копий руки и мира после «Нужд» —
    у каждой свой 'core')."""
    memo = ((getattr(app, '_grow_mem', None) or (None, None))[1]) or {}
    subs = [memo] + [x for x in memo.values() if isinstance(x, dict) and isinstance(x.get('core'), dict)]
    out, seen = [], set()
    for m in subs:
        for c in ((m.get('core') or {}).values() if isinstance(m.get('core'), dict) else ()):
            if isinstance(c, dict) and id(c) not in seen:
                seen.add(id(c))
                out.append(c)
    return out


def _growing(app):
    """Все растущие словари состояния (без повторов: копия руки делит свои памяти с исходным Desk): свои памяти Desk
    окна, _parts ядер, память ответов, craftcore._SIG и решения шагов модуля пути (craftpath._STEP), если он
    загружен."""
    desks = _desks(app)
    found = [getattr(d, k, None) for d in desks for k in DESK]
    found += [getattr(c, '_parts', None) for c in _cores(desks)]
    found += _caches(app) + [craftcore._SIG]
    path = sys.modules.get('craftpath')
    found += [getattr(path, k, None) for k in PATH] if path is not None else []
    out, seen = [], set()
    for m in found:
        if isinstance(m, dict) and id(m) not in seen:
            seen.add(id(m))
            out.append(m)
    return out


def size(app):
    """Записей в растущих памятях состояния."""
    with app.cond:
        return sum(len(m) for m in _growing(app))


def trim(app):
    """Очистить на месте растущие памяти состояния: Desk окна и его ядра держат те же словари — считают заново."""
    with app.cond:
        for m in _growing(app):
            m.clear()


def after_copy(app, limit=None):
    """После копии (App.take_copy, под замком): craftdesk._DEAR и _KEEP_FIRST — не больше SIDE записей; растущих
    записей состояния больше limit (по умолчанию LIMIT) — очистка на месте (trim). True — очистила память состояния."""
    with app.cond:
        for name in ('_DEAR', '_KEEP_FIRST'):
            m = getattr(craftdesk, name, None)
            if isinstance(m, dict) and len(m) > SIDE:
                m.clear()
        if size(app) <= (LIMIT if limit is None else limit):
            return False
        trim(app)
        return True
