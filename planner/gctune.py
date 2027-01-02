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

after_copy(app) — в конце App.take_copy. Растущих записей состояния больше LIMIT — лишние убирает поток пути, частями, перед
своим заданием (shed; App._path_rest): состояние программы, страница «Крафт» и её таблицы не трогаются, окно просто считает их заново (ответы те же — меняется
только время). Памяти craftdesk._DEAR и _KEEP_FIRST (без своего предела) — не больше SIDE записей, как _CHEAP. Порядок сборок сборщика мусора не
меняется."""
import sys
import time

import craftcore
import craftdesk

# растущих записей состояния, вместе с копиями Desk: больше — лишнее уйдёт (shed). Запись весит в среднем 1,5 КБ: предел — это около 180 МБ. Чародею
# 82 уровня с открытым «Крафтом» нужно 45 тысяч ещё до первого вопроса, и каждый добавляет от одной до пяти тысяч (замер 1.1.2027)
LIMIT = 120000
PART, HASTE = 0.005, 0.01   # сколько секунд подряд убирать: у потока пути — между паузами, под нажатием — всего
LATE = 0.25             # какая доля оставленного — последние записи: о вещи, на которую смотрят сейчас
SIDE = 512              # craftdesk._DEAR и _KEEP_FIRST: больше — очистка, как у _CHEAP
DESK = ('_pp', '_bare', '_htot', '_six', '_mpp', '_hlast', '_kin', '_arm')     # свои памяти Desk, что растут с каждым предметом
SHARED = ('_costs',)    # …и та, что счёт пути делит с Desk, от которого взят (craftpath._Count): второму счёту той же вещи она готова
COPIES = ('_gone', '_gauges', '_seats', '_elder')       # копии Desk: против пары, с мерой окна, другой руки, другого уровня и зон впереди
PATH = ('_STEP',)       # память модуля пути (craftpath), что растёт между предметами: решения ядра на шагах путей
# craftpath._PATH — готовые ответы пути, свой предел 256 записей (как у _CHEAP): её очистка заставила бы повторную копию
# того же предмета считать путь заново (до 5 с), а полную сборку не укоротила бы (меньше 3 тысяч объектов)


def _once(found):
    """Без повторов — по самим объектам: копии Desk делят часть памятей с исходным."""
    out, seen = [], set()
    for x in found:
        if x is not None and id(x) not in seen:
            seen.add(id(x))
            out.append(x)
    return out


def _desks(app):
    """Desk окна каждого языка (App._desks: язык -> (состояние, Desk, …))."""
    return [got[1] for got in list((getattr(app, '_desks', None) or {}).values()) if isinstance(got, tuple) and len(got) > 1]


def family(desk):
    """Desk и все его копии (COPIES), и копии копий — без повторов. У каждой свои ядро и память: счёт зон впереди (Desk.for_zone) один
    больше самого Desk."""
    out = [desk] if desk is not None else []
    for d in out:
        known = {id(x) for x in out}
        out += [x for x in _once(x for name in COPIES for x in list((getattr(d, name, None) or {}).values())) if id(x) not in known]
    return out


def cores(desk):
    """Ядра Desk и его копий: своё, мира после «Нужд» (after_core), ответа надетому (worn_core) — и короткий счёт каждого (Core._twin)."""
    found = [c for d in family(desk) for c in (getattr(d, 'core', None), getattr(d, '_core_after', None),
                                               *list((getattr(d, '_core_kept', None) or {}).values()))]
    return _once(x for c in found if c is not None for x in (c, getattr(c, '_twin', None)))


def _answers(memo):
    """Словари ответов памяти memo (craftcore.Core: 'core') и памятей внутри неё — копий Desk, мира после «Нужд», короткого счёта."""
    for k, x in list((memo or {}).items()):
        if k == 'core':
            yield from (m for m in list(x.values()) if isinstance(m, dict))
        elif isinstance(x, dict):
            yield from _answers(x)


def _places(core):
    """Памяти мест у сравнений ядра (herostats.compare: prep slot) — паспорта и итоги каждого предмета, что сравнивали: стороны, вставки,
    живучесть — и, последними, сами места."""
    for prep in (getattr(core, 'prep', None), getattr(core, 'prep_seen', None)):
        places = (prep or {}).get('slot')
        for x in list((places or {}).values()):
            if isinstance(x, dict):
                yield from (*(x.get('sides') or {}).values(), x.get('firm'))
        yield places


def memories(desk):
    """Все растущие памяти Desk: его самого, копий и всех их ядер — словари без повторов. Это кэши: очищенный считается заново, ответы те же.
    Один список на предел (size, shed), на уборку счёта и мест прогрева и на разбор прошлых состояний (craftpath.release): новая память — сюда."""
    desks, kept = family(desk), cores(desk)
    found = [getattr(d, name, None) for d in desks for name in DESK + SHARED] + [m for c in kept for m in (getattr(c, '_parts', None), *_places(c))]
    found += [m for x in (*desks, *kept) for m in _answers(getattr(x, '_memo', None))]
    return _once(m for m in found if isinstance(m, dict))


def _growing(app):
    """Все растущие словари состояния: памяти Desk окон (memories), их общая память ответов, craftcore._SIG и решения шагов модуля пути
    (craftpath._STEP), если он загружен."""
    path = sys.modules.get('craftpath')
    found = [m for d in _desks(app) for m in memories(d)] + list(_answers((getattr(app, '_grow_mem', None) or (None, None))[1]))
    return _once(found + [craftcore._SIG] + [getattr(path, k, None) for k in PATH if path is not None])


def size(app):
    """Записей в растущих памятях состояния."""
    with app.cond:
        return sum(len(m) for m in _growing(app))


def shed(app, limit=None, seconds=None, pause=None):
    """Убрать из памятей состояния лишнее: из каждой — её середину, пока всех вместе не станет вдвое меньше limit. Первые записи — о надетом: они
    нужны каждой вещи; последние — о вещи, на которую смотрят сейчас; между ними — вещи, которые уже посмотрели. seconds — не дольше стольких
    секунд; pause — между частями по PART секунд (поток пути отпускает в ней замок). -> убрано ли всё лишнее. Это кэши: ответы те же."""
    with app.cond:
        memories, n = _growing(app), size(app)
        keep = (LIMIT if limit is None else limit) / 2.0 / max(n, 1)
        t0 = last = time.perf_counter()
        for m in memories if keep < 1 else ():
            most = int(len(m) * keep)
            late = int(most * LATE)
            extra = list(m)[most - late:len(m) - late]
            for i in range(0, len(extra), 64):
                for k in extra[i:i + 64]:
                    m.pop(k, None)
                now = time.perf_counter()
                if seconds is not None and now - t0 > seconds:
                    return False
                if pause is not None and now - last > PART:
                    pause()
                    last = time.perf_counter()
        return True


def after_copy(app, limit=None):
    """После копии (App.take_copy, под замком): craftdesk._DEAR и _KEEP_FIRST — не больше SIDE записей. -> стало ли растущих записей состояния больше
    limit (по умолчанию LIMIT): лишнее уберёт поток пути, перед следующим заданием (App.crowded, shed). Ему всё некогда, и их уже вдвое больше, —
    убирать начинает сама копия, не дольше HASTE секунд: ответа ждут."""
    with app.cond:
        for name in ('_DEAR', '_KEEP_FIRST'):
            m = getattr(craftdesk, name, None)
            if isinstance(m, dict) and len(m) > SIDE:
                m.clear()
        limit = LIMIT if limit is None else limit
        n = size(app)
        if n > 2 * limit:
            shed(app, limit, HASTE)
        if n > limit:
            app.crowded()
        return n > limit
